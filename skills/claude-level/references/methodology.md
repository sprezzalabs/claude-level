# Methodology — scoring, percentiles, and privacy

## What this measures

`claude-level` scores an agentic-capability footprint: the config a person has built
(skills, agents, hooks, memory), how they actually use Claude Code (transcript metadata),
and the ecosystem they've plugged into. It does **not** read message text, prompt content,
or file bodies.

## Scoring math (three stages, every point traceable)

**Stage 1 — raw → sub-score.** Each metric is normalized to 0–100 with a median-anchored
diminishing-returns curve so that a raw value equal to the population median scores 50:

- `count`: `subScore = 100·(1 − exp(−raw·ln2 / x50))`
- `ratio`: `subScore = 100·min(1, raw / r50 · 0.5)`
- `bool`: `100` if present else `0`

`x50` / `r50` come from `reference-curve.json`. The curve saturates, so 40 skills is not
4× the value of 10 skills — the ceiling stays meaningful and power users are not infinitely
rewarded. A metric whose source directory is absent scores 0 but is flagged
`available:false` with a note, so a low score is never silently blamed on missing skill.

**Stage 2 — sub-scores → pillar → total.** Sub-weights within a pillar sum to 1.0; the
pillar score is their weighted sum (0–100). The total is the pillar scores weighted by the
pillar weights (which sum to 100).

**Stage 3 — total → percentile band.** The scanner interpolates the absolute score against
the `totalBands` anchors in `reference-curve.json` (piecewise-linear), then maps to an
honest band string. The overall percentile is read from the total band directly, not
re-derived from pillar percentiles (avoids double-normalization).

The percentile is **capped at the 99th** (`globalDefaults.percentileCeiling`, and
`MAX_DISPLAY_PCT` in the scanner). A 100th percentile is not a meaningful claim — you cannot
rank above a population that includes yourself — and the score curve is asymptotic, so no
footprint reaches 100. Scores beyond the top (`p99`) anchor therefore **plateau at "top ~1%"**
rather than interpolating toward a false 100th percentile. This mirrors consumer credit-score
practice, where the dial never reports a perfect rank. Resolving finer than "top ~1%" in the
extreme tail would be false precision on an estimated curve, so the tool deliberately does not.

**Pruning-robustness.** Volume metrics (cadence) are normalized against the *retained*
transcript window (`~/.claude/.last-cleanup`, or the observed transcript span), never
lifetime, so a user whose old transcripts were cleaned up is not penalized. Intensity ratios
(orchestration, thinking share, tool diversity) are inherently prune-safe.

**Usage over presence (activation metrics).** Config that merely exists is cheap to fabricate;
demonstrated use is not. Two pillars pair a presence count with a usage ratio so padding does
not lift the score: `skill.activation` (authored skills that get invoked, via `skillUsage`
keys) and `agent.activation` (authored agents that get dispatched, via `Agent` tool
`subagent_type` values). Both intersect against the user's *own* authored names and emit only a
ratio, never names. **Hook activation was evaluated and deliberately not added:** the footprint
carries no reliable per-hook firing record (mentions of "hook" in transcripts are system-reminder
text and tool descriptions, not attributable execution events), so scoring it would be false
precision — the same reason context-exhaustion is observed but not scored.

## Percentiles are estimated, not measured

A true global percentile is **not measurable** from public data, and the tool says so:

1. No public per-user distribution of these metrics exists.
2. The denominator (installs vs active vs licensed users) is intrinsically fuzzy.
3. People who run a "how advanced am I" tool are self-selected, not a random sample.
4. The features are new; any curve is a dated snapshot.

So the curve is **versioned and evidence-tiered**. Every threshold carries a tier:

- **Tier A (data-backed):** cited published figure (e.g. developer-survey daily-AI-use base
  rates).
- **Tier B (modeled-from-adjacent):** a real but biased signal — chiefly GitHub public
  code-search prevalence of `CLAUDE.md`, `.claude/agents/`, `.claude/skills/`, hooks blocks,
  `.mcp.json` — rescaled by a documented public-repo bias correction.
- **Tier C (expert-estimate):** structural funnel reasoning where no datapoint exists
  (skills authored, coordinated multi-agent, scheduled agents).

What the tool can defend: **ordinal** correctness (a footprint with many skills + hooks +
custom agents + scheduled agents is genuinely far rarer than one with only a CLAUDE.md) and
**order-of-magnitude bands** ("top ~5%"). What it cannot defend: calibrated precision ("top
4.2%"). The level-up path is the value; the rank supports it.

## Build-time research runbook (regenerating the curve)

To produce a new curve version:

1. **Population anchors (Tier A/B):** search for total Claude Code user scale (Anthropic
   primary posts), and developer-survey AI-tool daily-use / AI-agent-use rates (Stack
   Overflow, DORA, JetBrains, DX). Record publisher, date, URL, accessed date, the extracted
   figure, and a verbatim excerpt in `reference-curve.json .sources[]`.
2. **On-metric prevalence (Tier B):** GitHub code search for `CLAUDE.md`, path
   `.claude/agents`, path `.claude/skills`, hooks in `.claude/settings.json`, filename
   `.mcp.json`; MCP registry size; awesome-claude-code list sizes. Record hit counts with the
   query date. Apply `globalDefaults.publicRepoBiasCorrection` before use.
3. **Everything else (Tier C):** place the metric on the capability funnel and interpolate
   between anchored neighbors; keep it monotonic.
4. **Confirmed-enough rule:** Tier A requires an Anthropic-primary figure or two independent
   reputable sources. Reject undated stat-aggregator spam and AI-generated "statistics".
5. Bump `curveVersion` to `YYYY.MM`, append the source diff to `CHANGELOG.md`, re-verify
   every source URL, and re-run the validator.

Reports embed the `curveVersion` used, so old scorecards stay interpretable after the curve
changes.

## Privacy — the allowlist guarantee

The guarantee is **structural**: the scanner emits only integers, ratios, 0–100 scores,
booleans, and its own fixed enum strings (pillar / metric / rule / tier IDs and constant
`source` labels). There is no code path that puts a filesystem-derived free string into the
output.

- Project / client folder names are **never emitted** (they contribute counts only).
- File contents are **never read into output** — hook scripts are checked for existence and
  line count; CLAUDE.md and memory contribute size/count buckets; transcripts contribute
  metadata (tool names, model IDs, timestamps, block types, token counts, reasoning-effort
  tier, permission-mode name), never `message.content`.
- The `runtime` block (added with the Runtime Craft pillar) emits only aggregate token
  ratios/counts and the **fixed enum strings** Claude Code itself defines — model IDs
  (`claude-opus-4-8`, …), permission-mode names (`plan`, `auto`, …), and effort tiers
  (`low`…`max`). These are product constants, not user-authored text, so they stay inside
  the allowlist. `sessionId` values are used only as in-memory grouping keys and are never
  emitted.
- Connector names are reduced to a count by default (`--include-identifiers` to opt in).
- No networking libraries are imported; `meta.privacy.networkCalls` is asserted 0.
- `scan.py --self-test` asserts the emitted JSON and rendered HTML contain no home path and
  no username path, across every fixture including `advanced`.
