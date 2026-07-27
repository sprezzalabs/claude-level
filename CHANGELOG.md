# Changelog

## Reference curve

### v2026.10
- Added the `agent.activation` anchor (ratio, x50 0.50), the P2 counterpart to `skill.activation`.
  Anchors otherwise unchanged and still estimated (Tier C).

### v2026.09
- Added the `skill.activation` anchor (ratio, x50 0.50). Supports the v1.3.0 usage-rebalance
  (see plugin notes). Anchors otherwise unchanged and still estimated (Tier C).

### v2026.08
- **Percentile now caps at the 99th (`globalDefaults.percentileCeiling`).** A 100th percentile
  is not a meaningful claim (you cannot rank above a population that includes yourself) and the
  score curve is asymptotic, so scores beyond the `p99` anchor plateau at "top ~1%" instead of
  interpolating toward a false 100. Mirrors consumer credit-score practice. Anchors are otherwise
  unchanged and remain estimated (Tier C) pending a real research pass.

### v2026.07 (initial)
- First provisional curve. Metric `x50` anchors and percentile bands are expert estimates
  (Tier C), disciplined where possible by GitHub public-repo prevalence (Tier B) and
  developer-survey daily-AI-use base rates (Tier A). Sources in `reference-curve.json`
  carry placeholders pending the first full build-time research pass (see
  `skills/claude-level/references/methodology.md`).

## Plugin

### 1.4.0
- **Extended usage-evidence to agents.** New metric **`agent.activation`** (P2, ratio,
  sub-weight 0.23) = authored agent names ∩ dispatched `subagent_type` values ÷ authored. The
  scanner now reads the `Agent` tool's `subagent_type` input from transcripts (metadata only) to
  see which authored agents actually run. Authoring an agent no longer lifts P2 unless it gets
  dispatched. P2 sub-weights rebalanced to sum 1.0. Ratio only; no agent names emitted.
- **Hook activation deliberately NOT added.** Evaluated and rejected: the footprint has no
  reliable per-hook firing signal (transcript "hook" mentions are system-reminder text and tool
  descriptions, not attributable execution events). Scoring it would be false precision — same
  discipline as leaving context-exhaustion observed-but-unscored. Documented in methodology.md.
  Curve bumped to v2026.10; `--self-test` passes.

### 1.3.0
- **Rebalanced toward usage-evidence over presence-counting (harder to game).**
  - New metric **`skill.activation`** (P3, ratio, sub-weight 0.22) = `min(1, distinct skills
    invoked ÷ authored)`. Authoring skills no longer lifts the score unless they are actually
    used, so padding the skills directory stops working. P3 sub-weights rebalanced to sum 1.0.
  - **Pillar weights shifted ~4 points toward usage-based pillars** and away from presence-based
    ones: P1 16→17, P9 12→14, P7 9→10 (usage); P2 13→12, P4 10→9, P5 11→10, P8 7→6 (presence).
    Usage pillars (P1/P7/P9) now total 41 of 100.
  - Rationale: config that merely exists (agents, hooks, memory files, specs) is cheap to
    fabricate; behaviour observed in transcripts is not. This makes the score track demonstrated
    use more than surface area. Curve bumped to v2026.09; `--self-test` passes.

### 1.2.1
- Capped the displayed percentile at the 99th (`MAX_DISPLAY_PCT`) so the card never implies a
  nonsensical 100th percentile; the extreme tail plateaus at "top ~1%". Curve bumped to v2026.08.
  Purely a percentile-honesty fix: absolute scores and pillar/metric math are unchanged.

### 1.2.0
- **P6 now credits CLI-based integration, not just MCP.** Replaced `mcp.serversConfigured`
  with `integration.configuredSurface`: distinct MCP servers **plus** distinct known CLIs the
  user has deliberately allow-listed in their Bash permission rules (matched against the new
  `references/cli-catalog.json`). CLIs *substitute* for MCP servers in this measure rather than
  forming a separate axis, so a deliberate CLI-first workflow (e.g. `sf`, `gh`, `rclone`) is no
  longer invisible and is never penalised for skipping MCP. The other three P6 sub-metrics keep
  their weights; MCP still dominates P6 overall (connectors + inline-invocation + plugin MCP),
  because MCP is the Claude-native, inline-callable surface. Added a `clis` headline stat.
  - Privacy-preserving by design: reads only declared allow-rule *prefixes* (never command
    history), keeps only the leading binary token, and only if it is in the curated catalog,
    then emits a count, never the rule text. A CLI used without an allow-rule reads as
    not-present, so this only ever helps, never hurts.
- Redesigned the scorecard hero to a **ClearScore-style dial**: a single 270° white→navy
  gradient arc (gap at the bottom), navy background, white donut marker, and a **hover tooltip**
  that names the level band (and its score range) for the region under the cursor. Level bands
  come from the new `total.levelBands` (scanner inverts the percentile→score anchors so the
  hovered region always agrees with the centered level label).

### 1.1.0
- Added **P9 Runtime Craft** pillar (weight 12), scored from transcript metadata: model
  routing fit, reasoning-effort tiering, permission-mode fluency, prompt-cache efficiency,
  and session substance. Re-weighted the eight existing pillars to keep the total at 100.
- Added **`eco.featureAdoption`** (P7), grounded in the bundled `references/feature-catalog.json`.
- Redesigned the HTML scorecard hero around a ClearScore-style semicircular score gauge
  (tier-colored arc, centered numeral, band chip, change-since-last-scan delta) plus a
  runtime stat strip and a 9-axis radar.
- Honesty guardrails: model routing is scored as sophistication, not correctness; context
  exhaustion is observed (compaction markers on the card) but deliberately not scored.
- Extended fixtures + `make_fixtures.py` to exercise the new runtime signals; self-test
  invariants (monotonicity, determinism, privacy, traceability) still pass.

### 1.0.0
- Initial release: Python stdlib scanner, eight-pillar scoring, estimated percentile bands,
  Explorer→Principal Architect tiers, deterministic leverage-ranked coaching, self-contained
  HTML scorecard, allowlist privacy guarantee, and a self-test over four fixtures.
