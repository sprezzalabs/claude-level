# Rubric — pillars, metrics, tiers

The authoritative metric definitions (IDs, kinds, sub-weights, sources) live in
[`../metrics-registry.md`](../metrics-registry.md). This file is the human-readable summary
of what each pillar rewards and how tiers are assigned.

## Pillars and weights

| # | Pillar | Weight | Rewards |
|---|--------|--------|---------|
| P1 | Agentic Execution Depth | 16 | Actually running parallel/orchestrated agentic work (subagents, workflows, tool + model diversity, thinking, cadence, tenure) rather than plain chat. The strongest behavioral signal. |
| P2 | Agent Authoring & Orchestration | 13 | A real custom subagent library, with agents that coordinate other agents. |
| P3 | Skill Engineering | 13 | Authored, production-quality skills with reference bundles and clean frontmatter. |
| P4 | Automation & Hooks | 10 | Event-driven guardrails wired into the harness with real custom scripts. |
| P5 | Memory & Knowledge Discipline | 11 | Durable cross-session knowledge: indexed global patterns and per-project memory. |
| P6 | Integrations & MCP | 9 | External-system reach: MCP connectors configured and invoked, plus allow-listed CLI integration surface. MCP is weighted heavier (it is the inline-callable, Claude-native surface); `integration.cliSurface` credits deliberate CLI-first wiring so it is not invisible. CLI detection is allowlist-only for privacy (see methodology), so its absence is never a penalty. |
| P7 | Ecosystem Fluency | 9 | Breadth and depth of plugin and skill adoption, and adoption of current Claude Code features. |
| P8 | Spec-Driven & Config Sophistication | 7 | Planning rigor, specs, scheduled autonomy, and harness personalization. |
| P9 | Runtime Craft | 12 | How well the person *drives* Claude at runtime: routing cheap work to cheap models, varying reasoning effort, mode fluency (incl. plan mode), prompt-cache reuse, and substantive multi-step sessions. Read from transcript metadata only. |

Weights sum to 100. Sub-weights within each pillar sum to 1.0.

**Two honesty caveats on P9.** `runtime.modelRoutingFit` measures routing *sophistication, not correctness* — the scanner cannot know a task's true difficulty, so it only rewards the healthy pattern of sending cheap/mechanical work down-tier. And **context exhaustion is observed but not scored**: compaction markers are counted and shown on the card (`runtime.compactionMarkers`) but never turned into a metric, because too few appear in real transcripts to measure without false precision.

`eco.featureAdoption` (P7) is grounded in the bundled `references/feature-catalog.json`, versioned alongside the reference curve. Bump both when Claude Code ships new features. Detection is evidence-based, so a feature used without leaving a local trace reads as not-adopted, which is why the metric is weighted modestly.

## Scoring curve

Each metric maps raw → 0–100 with a median-anchored diminishing-returns curve (raw = median
→ 50). See [`methodology.md`](methodology.md) for the exact math and the pruning-robustness
rules.

## Tier ladder

The tier is derived purely from the overall estimated percentile, so it is fully
explainable:

| Tier | Percentile | What earns it |
|------|-----------|---------------|
| **Explorer** | 0–34 | Default install; little custom config. |
| **Operator** | 35–54 | Deliberate use: populated CLAUDE.md, some skills, maybe one connector. |
| **Builder** | 55–71 | Building reusable assets: several skills, first hooks, memory started. |
| **Orchestrator** | 72–86 | Multi-agent and guarded: subagents, lifecycle hooks, a real memory store. |
| **Architect** | 87–95 | A designed system: broad skill library, orchestrator+worker agents, full hook lifecycle, scheduled autonomy. |
| **Principal Architect** | 96–100 | Self-maintaining and defensible: guarded risky tools, curated indexed memory, agents that run unattended. |

Thresholds live in `reference-curve.json .levels` and are tunable in one place.

## Coaching

Coaching is deterministic: each metric's closeable gap has an expected point lift
(`recoverable = (100 − subScore) · subWeight · pillarWeight / 100`) and a fixed effort cost
(low 1 / med 2 / high 4). Tips are ranked by `leverage = recoverable / effort_cost`, capped
at 2 per pillar so the list does not tunnel on one weakness, and the top 3–6 are shown.
Near-ceiling footprints surface refinement tips rather than beginner advice.
