CHANGES NEEDED

Reviewed commit: cae9f593bcb769911582e46a10a425a3fc6de905

## Findings

**1. `AGENTS.md:76`: the Normal tier names Gemini 4 Neon as reviewer when the author is Antigravity.**

- Failing case: Antigravity with Gemini 4 Neon writes a normal feature. The table assigns Gemini 4 Neon to review it, so the reviewer is the author's own model.
- Why it is a real problem: the next paragraph says the reviewer is never the author.
