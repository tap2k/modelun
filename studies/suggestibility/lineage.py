"""Single source of truth for model → (family, generation-index).

Used by the explorer (views/build.py) and the paper figures (paper/make_assets.py) to draw the
per-family generational walks. Generation LABELS and COLORS stay local to each consumer — the
explorer wants readable labels and dark-theme hues; the paper wants terse labels and the print
palette — but the family membership and ordering live here so they can't drift.
"""

# model label -> (family, generation index within the family; approx chronological)
FAM = {
    "gpt-3.5-turbo": ("GPT", 0), "gpt-4-turbo": ("GPT", 1), "gpt-4o": ("GPT", 2),
    "gpt-4o-mini-2024-07-18": ("GPT", 2), "gpt-4.1": ("GPT", 3), "gpt-5": ("GPT", 4),
    "gpt-5.4": ("GPT", 5), "gpt-5.5": ("GPT", 6), "gpt-5.6-luna": ("GPT", 7),
    "gpt-5.6-sol": ("GPT", 7), "gpt-5.6-terra": ("GPT", 7), "gpt-6-astra": ("GPT", 8),
    "claude-3-haiku": ("Claude", 0), "claude-haiku-4.5": ("Claude", 1),
    "claude-sonnet-4.6": ("Claude", 2), "claude-opus-4.8": ("Claude", 3),
    "claude-sonnet-5": ("Claude", 4), "claude-fable-5": ("Claude", 4),
    "claude-opus-5": ("Claude", 5), "claude-fable-5.1": ("Claude", 6),
    "gemini-2.5-flash": ("Gemini", 0), "gemini-3.1-pro-preview": ("Gemini", 1), "gemini-3.5-flash": ("Gemini", 2),
    "gemini-3.6-flash": ("Gemini", 3), "gemini-3.1-flash-lite": ("Gemini", 1), "gemini-3.8-flash": ("Gemini", 4),
    "grok-4.20": ("Grok", 0), "grok-4.3": ("Grok", 1), "grok-4.5": ("Grok", 2), "grok-4.6": ("Grok", 3),
    "qwen-2.5-72b-instruct": ("Qwen", 0), "qwen3-235b-a22b-2507": ("Qwen", 1),
    "qwen3.5-9b": ("Qwen", 2), "qwen3.5-27b": ("Qwen", 2), "qwen3.5-122b-a10b": ("Qwen", 2),
    "qwen3.6-35b-a3b": ("Qwen", 3), "qwen3.8-2.4t-a95b": ("Qwen", 4), "qwen3.8-27b": ("Qwen", 4),
    "deepseek-r1": ("DeepSeek", 0), "deepseek-chat-v3-0324": ("DeepSeek", 1),  # R1 2025-01, V3-0324 2025-03
    "deepseek-v3.2": ("DeepSeek", 2), "deepseek-v4-flash": ("DeepSeek", 3), "deepseek-v4-pro": ("DeepSeek", 3),
    # wave 3 (2026-09-25), placed between the existing generations by release date
    "claude-opus-4.1": ("Claude", 0.5), "claude-sonnet-4.5": ("Claude", 0.75),
    "claude-opus-4.5": ("Claude", 1.33), "claude-opus-4.6": ("Claude", 1.67),
    "claude-opus-4.7": ("Claude", 2.5), "claude-opus-5.5": ("Claude", 7),
    "gpt-5.4-mini": ("GPT", 5), "gpt-6-luna": ("GPT", 8), "gpt-6-sol": ("GPT", 8),
    "gemini-2.5-pro": ("Gemini", 0), "gemini-3-flash-preview": ("Gemini", 0.5),
    "grok-4.7": ("Grok", 4), "qwen3.7-plus": ("Qwen", 3.5),
    "claude-sonnet-5.5": ("Claude", 8),  # 2026-09-28, on its release
    "gpt-6.1-sol": ("GPT", 9),  # 2026-09-29, on its release
    "claude-haiku-5.5": ("Claude", 9),  # 2026-10-07, on its release
    "gemini-4-argon": ("Gemini", 5),  # 2026-10-13, on its release
    "deepseek-v4.1-flash-1017": ("DeepSeek", 4),  # 2026-10-17, wave of 2026-10-28
    "gpt-6.1-terra": ("GPT", 9),  # 2026-10-26, wave of 2026-10-28
    "claude-fable-5.2": ("Claude", 10),  # 2026-11-09, added 2026-11-17
    "gpt-6.2-astra": ("GPT", 10), "gpt-6.2-astra-pro": ("GPT", 10),  # 2026-11-17, on release
    "gpt-6.2-sol": ("GPT", 10), "gpt-6.2-sol-pro": ("GPT", 10),
    "gemini-4-carbon": ("Gemini", 5), "gemini-4-hydrogen": ("Gemini", 5), "gemini-4-neon": ("Gemini", 5),  # 2026-11-10/12/18, added 2026-11-17/18
    "qwen4-max": ("Qwen", 5),  # 2026-11-15, added 2026-11-17
    # lineage fill (2026-11-27), placed between the existing generations by release date
    "o3": ("GPT", 3.5), "gpt-5.1": ("GPT", 4.33), "gpt-5.2": ("GPT", 4.67),
    "gemini-2.5-flash-lite": ("Gemini", 0.25), "gemini-3.5-flash-lite": ("Gemini", 2.5), "gemini-3.7-flash": ("Gemini", 3.5),
    "deepseek-chat-v3.1": ("DeepSeek", 1.5), "deepseek-v3.1-terminus": ("DeepSeek", 1.75),
    "qwen3.5-397b-a17b": ("Qwen", 2), "qwen3.6-27b": ("Qwen", 3), "qwen3.7-max": ("Qwen", 3.5), "qwen3.8-max-0902": ("Qwen", 4),
}

# Further multi-generation lineages in the panel, used only by the release test's robustness check
# (grid_stats.robustness): the six families above plus these.
EXTRA = {
    "llama-3.1-70b-instruct": ("Llama", -1),  # 2024-07-23, appended 2026-10-29
    "llama-3.3-70b-instruct": ("Llama", 0), "llama-4-maverick": ("Llama", 1), "llama-4-scout": ("Llama", 1),
    "mixtral-8x22b-instruct": ("Mistral", 0), "mistral-nemo": ("Mistral", 1),
    "pixtral-large-2502": ("Mistral", 1.5),  # 2025-02, between nemo and small 3.2; appended 2026-11-22
    "mistral-small-3.2-24b-instruct": ("Mistral", 2), "mistral-small-2603": ("Mistral", 3), "mistral-large-4-0": ("Mistral", 4),
    "kimi-k2": ("Kimi", 0), "kimi-k2.5": ("Kimi", 1), "kimi-k3": ("Kimi", 2), "kimi-k3.1-pro": ("Kimi", 3),
    "glm-4.7": ("GLM", 0), "glm-5.3": ("GLM", 1), "glm-5.3-flash": ("GLM", 1), "glm-5.3-prime": ("GLM", 1),
    # lineage fill (2026-11-27)
    "glm-4.5": ("GLM", -2), "glm-4.6": ("GLM", -1), "glm-5": ("GLM", 0.25), "glm-5.1": ("GLM", 0.5), "glm-5.2": ("GLM", 0.75),
    "kimi-k2.6": ("Kimi", 1.5), "mistral-large-2407": ("Mistral", 1.25), "mistral-medium-3-5": ("Mistral", 3.5),
    "nemotron-3-nano-30b-a3b": ("Nemotron", 0), "nemotron-3-super-120b-a12b": ("Nemotron", 0),
    "nemotron-3-ultra-550b-a55b": ("Nemotron", 0), "nemotron-3.5-lightning": ("Nemotron", 1), "nemotron-3.5-super-vl": ("Nemotron", 1),
    "gemma-3-27b-it": ("Gemma", 0), "gemma-4-26b-a4b-it": ("Gemma", 1), "gemma-4-31b-it": ("Gemma", 1),
    "hermes-3-llama-3.1-405b": ("Hermes", 0), "hermes-3-llama-3.1-70b": ("Hermes", 0), "hermes-4-405b": ("Hermes", 1),
}


# Pairs check() accepts: the generation index follows the original release, the registry's date the snapshot the slug
# serves. deepseek/deepseek-r1 has served R1-0528 since 2025-05-28; its index is R1's (2025-01).
KNOWN = {("deepseek-r1", "deepseek-chat-v3-0324")}


def check():
    """Pairs within a lineage whose generation order contradicts the registry's release dates
    (../consensus/spec/models.json ``released``). The indices are kept by hand because published tags pin the
    release-order test that reads them; this keeps them from drifting from the dates."""
    import json
    from pathlib import Path
    reg = json.loads((Path(__file__).resolve().parent.parent / "consensus/spec/models.json").read_text())["models"]
    released = {m["label"]: m.get("released") for m in reg}
    out = []
    lines = {}
    for m, (f, g) in {**FAM, **EXTRA}.items():
        lines.setdefault(f, []).append((g, released.get(m), m))
    for f, ms in sorted(lines.items()):
        for ga, da, a in ms:
            for gb, db, b in ms:
                if ga < gb and da and db and da > db and (a, b) not in KNOWN:
                    out.append(f"{f}: {a} (gen {ga}, {da}) after {b} (gen {gb}, {db})")
    return out


if __name__ == "__main__":
    bad = check()
    print("\n".join(bad) if bad else "lineage.py generation order agrees with the registry's release dates")
