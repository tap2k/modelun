"""One chat-completion call to an OpenAI-compatible host, with the retry policy every runner shares.

``harness/run.py`` and the suggestibility probes send their requests through ``complete()``, so a fix to how a call
is retried, timed out or billed lands once.

Errors are sorted by what retrying can do:
- 401 or 402 (bad key, credits exhausted) stops the process (SystemExit). Retrying cannot help, and every later call
  would otherwise be stored as a failed cell.
- 408, 429, 5xx and network errors back off and retry, honouring ``Retry-After``.
- Any other 4xx (a parameter the route rejects, an unknown model) raises ``Fatal`` at once.
- A reply with no content is retried up to ``empty_tries`` times in all, then raises ``EmptyReply``. The count is the
  runner's, unchanged from before this module (run.py 2, the probes 4), because a cell's value is the first non-empty
  reply in that many draws and changing the count would change what the instrument measures.

Every call has a wall-clock limit (``hard`` seconds). The body is streamed: OpenRouter sends keep-alive bytes while a
model works, which defeats a read timeout, and one call hung for five hours on 2026-10-20.
"""

import os
import random
import sys
import time
import json

import requests

API = "https://openrouter.ai/api/v1/chat/completions"
# OpenAI-compatible hosts for a model the router does not carry: (url, env var names for the key, first set wins)
HOSTS = {
    "openrouter": (API, ("OPENROUTER_API_KEY",)),
    "fireworks": ("https://api.fireworks.ai/inference/v1/chat/completions", ("FIREWORKS_API_KEY",)),
    "deepinfra": ("https://api.deepinfra.com/v1/openai/chat/completions", ("DEEPINFRA_API_KEY", "DEEP_INFRA_API_TOKEN")),
}
REASONING_MODES = ("off", "low", "medium", "high")
BACKOFF = (2, 4, 8, 16, 32, 60, 60, 60)     # seconds before each retry of a transient error (~4 min in all)
TRANSIENT = {408, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}


class Fatal(Exception):
    """A request the host will refuse however often it is sent."""


class EmptyReply(ValueError):
    """The route answered but returned no content, typically a reasoning model that spent its budget thinking
    (finish_reason "length"). Carries what the last response reported."""

    def __init__(self, trace=None, usage=None, finish_reason=None):
        super().__init__("empty/null content in response")
        self.trace, self.usage, self.finish_reason, self.turn = trace, usage, finish_reason, None


def key_for(host: str) -> str | None:
    return next((os.environ[n] for n in HOSTS[host][1] if os.environ.get(n)), None)


def reasoning_body(mode):
    """OpenRouter's per-request thinking control: "off" disables thinking on a hybrid; an effort level caps it."""
    return {"reasoning": {"enabled": False} if mode == "off" else {"effort": mode}}


def post(url: str, key: str, body: dict, hard: float) -> dict:
    """-> the response JSON. Raises requests.HTTPError on a status, TimeoutError past ``hard`` seconds."""
    t0 = time.time()
    with requests.post(url, json=body, timeout=60, stream=True, headers={"Authorization": f"Bearer {key}"}) as r:
        if r.status_code in (401, 402):
            sys.exit(f"{r.status_code} from {url.split('/')[2]}: "
                     + ("credits exhausted" if r.status_code == 402 else "key rejected") + "; stopping")
        r.raise_for_status()
        chunks = []
        for chunk in r.iter_content(8192):
            chunks.append(chunk)
            if time.time() - t0 > hard:
                raise TimeoutError(f"over {hard}s")
    return json.loads(b"".join(chunks))


def wait_for(err: Exception, attempt: int) -> float | None:
    """Seconds to wait before retrying ``err``, or None when retrying cannot help."""
    if isinstance(err, requests.HTTPError) and err.response is not None:
        status = err.response.status_code
        if status not in TRANSIENT:
            return None
        after = err.response.headers.get("Retry-After")
        if after and after.isdigit():
            return min(float(after), 120)
    if attempt >= len(BACKOFF):
        return None
    return BACKOFF[attempt] * (0.75 + random.random() / 2)


def complete(model, messages, *, max_tokens, temperature=1.0, host="openrouter", provider=None, reasoning=None,
             hard=600, empty_tries=2, extra=None):
    """One reply -> {"content", "reasoning", "usage", "finish_reason", "provider", "billed"}.

    ``billed`` lists the usage block of every answered attempt, empty ones included, since each is paid for.
    Raises EmptyReply (carrying ``billed`` too), Fatal, or the last transient error once the backoff runs out.
    """
    url = HOSTS[host][0]
    key = key_for(host)
    if not key:
        sys.exit(f"no key for {host}: set {' or '.join(HOSTS[host][1])} (in .env)")
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if provider and host == "openrouter":
        body["provider"] = {"order": [provider], "allow_fallbacks": False}
    if reasoning:
        body.update(reasoning_body(reasoning))
    body.update(extra or {})
    billed, empties, errors = [], 0, 0
    while True:
        try:
            j = post(url, key, body, hard)
        except (requests.RequestException, TimeoutError, ValueError) as e:
            delay = wait_for(e, errors)
            if delay is None:
                if isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code not in TRANSIENT:
                    raise Fatal(f"{e.response.status_code}: {e.response.text[:300]}") from e
                raise
            errors += 1
            time.sleep(delay)
            continue
        if j.get("error") and not j.get("choices"):  # an upstream error relayed with status 200
            delay = wait_for(RuntimeError(), errors)
            if delay is None:
                raise RuntimeError(f"host error: {str(j['error'])[:300]}")
            errors += 1
            time.sleep(delay)
            continue
        if j.get("usage"):
            billed.append(j["usage"])
        choice = (j.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        if msg.get("content"):
            return {"content": msg["content"], "reasoning": msg.get("reasoning"), "usage": j.get("usage"),
                    "finish_reason": choice.get("finish_reason"), "provider": j.get("provider"), "billed": billed}
        empties += 1
        if empties >= empty_tries:
            e = EmptyReply(msg.get("reasoning"), j.get("usage"), choice.get("finish_reason"))
            e.billed = billed
            raise e
        time.sleep(1)
