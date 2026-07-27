---
description: Benchmark your agentic capability from your Claude Code setup and usage
---

Invoke the `claude-level` skill. Follow its steps exactly: run the local scanner over the
user's `~/.claude` footprint, parse the single JSON object it emits, then present the inline
scorecard and point the user to the self-contained HTML card. Do not open transcripts,
memory, or CLAUDE.md yourself; every number comes from the scanner JSON. Keep the percentile
framing honest (estimated bands, named curve version and peer group).
