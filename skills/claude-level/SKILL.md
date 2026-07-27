---
name: claude-level
description: Use when someone wants to benchmark their agentic capability with Claude Code, score their ~/.claude setup, or see where they rank ("how advanced is my Claude setup", "am I a power user", "score my setup", "claude level", "agentic expertise level", "top 10%"). Runs a local scanner over the footprint and renders a scorecard plus a level-up path.
---

# Claude Agentic Capability Benchmark

Benchmarks a person's agentic capability from their Claude Code footprint. Everything runs
**locally**. A deterministic Python scanner reads the setup and usage metadata and emits one
compact JSON object; you only ever read that JSON. You never open a transcript, memory file,
or `CLAUDE.md` yourself.

## Hard rules

1. **Every number comes from the scanner JSON.** Never re-count, estimate, or "eyeball" the
   footprint. If a number is not in the JSON, it is not in your output.
2. **Never open raw transcripts, memory files, project folders, or CLAUDE.md.** The scanner
   already reduced them to counts. Reading them yourself would pull conversation content and
   client names into context, which this tool exists to avoid.
3. **Percentiles are estimated, never measured.** Always say "estimated," always name the
   reference curve version and the peer group, always use bands ("top ~5%"), never a bare
   single number presented as fact.
4. **Nothing leaves the machine.** No network calls, no uploads. Say so.

## Steps

1. Resolve paths. The plugin root is `${CLAUDE_PLUGIN_ROOT}`. The scanner is at
   `${CLAUDE_PLUGIN_ROOT}/skills/claude-level/scripts/scan.py`. The scan target is the
   user's config dir: `$CLAUDE_CONFIG_DIR` if set, else `$HOME/.claude`.

2. Get today's date (it drives tenure and cadence framing only). Use the current date from
   your environment; pass it as `--today YYYY-MM-DD`.

3. Run the scanner, writing the HTML card next to a scan JSON in a scratch/output dir the
   user can find (e.g. `~/.claude/claude-level/`):

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/claude-level/scripts/scan.py" \
     --home "${CLAUDE_CONFIG_DIR:-$HOME/.claude}" \
     --today <TODAY> \
     --out "$HOME/.claude/claude-level" \
     --format json
   ```

   If `python3` is missing, tell the user this plugin needs Python 3.8+ (it ships with macOS
   and virtually all Linux) and stop. Do not attempt to score by hand.

4. Parse the single JSON object from stdout (or read `$HOME/.claude/claude-level/scan.json`).
   This aggregate is the **only** data you use.

5. Present an inline summary in the terminal:
   - Overall score `X / 100`, the tier label, and the estimated percentile **band** with the
     curve version and peer group.
   - A per-pillar line (label, score, a small bar) for all nine pillars.
   - The headline stat strip (skills, agents, hook entries, memory notes, connectors,
     scheduled agents, skills invoked, active days), plus the runtime strip (cache reuse %,
     models used, modes used) from the `runtime` block.
   - The top 3 level-up moves from `coaching`, each with its `+lift` and effort.
   Keep the framing honest and warm. Do not inflate the ranking.

6. Always open the HTML card at `$HOME/.claude/claude-level/scorecard.html` in the browser
   for the user (do not just link it) — the scanner writes it on every run. It is a
   self-contained, screenshot-worthy page they can share. It contains only counts and
   scores, no names or paths, so it is safe to screenshot into any channel. Also tell them
   the on-disk path so they can find it again.

7. Coaching: read the ranked `coaching` list from the JSON (it is already leverage-ranked and
   deterministic). Relay it in the user's voice. You may rephrase for warmth, but do not
   change which items are recommended or invent new numbers.

## Optional flags

- `--include-identifiers` exposes connector names for richer coaching (default off; names
  can be client-identifying, so only use it if the user asks).
- `--self-test` scores the bundled fixtures and asserts the invariants (monotonicity,
  determinism, privacy, traceability). Run it if the user suspects a scoring problem.

## What the score means

Nine weighted pillars (Agentic Execution Depth, Agent Authoring, Skill Engineering,
Automation & Hooks, Memory Discipline, Integrations & MCP, Ecosystem Fluency, Spec-Driven
Config, and Runtime Craft) roll into a 0–100 score, mapped to an estimated percentile band
and a tier from Explorer to Principal Architect. Runtime Craft reads how the person actually
drives Claude at runtime (model routing, reasoning-effort spread, permission-mode fluency,
prompt-cache reuse, session substance) from transcript metadata only. Full rubric in
`references/rubric.md`; scoring math, percentile honesty, and privacy guarantees in
`references/methodology.md`.
