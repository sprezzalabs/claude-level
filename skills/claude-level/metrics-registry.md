# Metrics Registry — the scanner ⇄ curve contract

This is the **single source of truth** for metric IDs and units. `scan.py` and
`reference-curve.json` must agree on every ID here. Change an ID in one place only by
changing it here first.

Conventions:
- **kind** `count` — a non-negative integer/size. Scored with a diminishing-returns curve:
  `subScore = 100·(1 − exp(−raw·ln2 / x50))`, so `raw == x50 → 50`.
- **kind** `ratio` — a value in `[0,1]`. Scored `subScore = 100·min(1, raw / r50 · 0.5)`,
  so `raw == r50 → 50`.
- **kind** `bool` — `subScore = 100` if present else `0`.
- `x50` / `r50` live in `reference-curve.json .metrics[id]`. If the curve is missing a value
  the scanner falls back to the embedded default (kept identical to this doc).
- Sub-weights within a pillar sum to `1.0`. Pillar weights sum to `100`.
- `source` strings are **fixed, tool-defined enums** (never filesystem-derived), safe to emit.

---

## P1 — Agentic Execution Depth · weight 17

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `exec.orchestrationRatio` | ratio | 0.15 | 0.22 | transcripts: subagents/ vs main | subagent files ÷ main-session files |
| `exec.workflowUsage` | count | 2 | 0.15 | transcripts: workflows/ + Task tools | distinct workflow journals + sessions using TaskCreate/Update |
| `exec.toolDiversity` | count | 12 | 0.18 | assistant tool_use.name | distinct tool names invoked |
| `exec.thinkingShare` | ratio | 0.25 | 0.12 | assistant content block types | thinking ÷ (thinking + text) |
| `exec.modelDiversity` | count | 2 | 0.10 | assistant message.model | distinct models (excl. `<synthetic>`) |
| `exec.cadence` | ratio | 0.30 | 0.13 | line timestamps | active days ÷ retained-window days |
| `exec.tenure` | count (months) | 6 | 0.10 | `.claudeCodeFirstTokenDate` | months to today |

## P2 — Agent Authoring & Orchestration · weight 12

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `agent.count` | count | 3 | 0.32 | `agents/*.md` | file count |
| `agent.activation` | ratio | 0.50 | 0.23 | authored agents dispatched vs authored | authored agent names ∩ `Agent` tool `subagent_type` values ÷ authored; usage signal so padding unused agents does not lift P2. Ratio only, never names |
| `agent.orchestration` | ratio | 0.30 | 0.20 | agent frontmatter `allowed-tools` | fraction granting `Agent`/dispatch |
| `agent.depth` | count (lines) | 120 | 0.15 | `agents/*.md` | median line count |
| `agent.toolGrantBreadth` | count | 15 | 0.10 | agent frontmatter `allowed-tools` | distinct tools across all agents |

## P3 — Skill Engineering · weight 13

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `skill.count` | count | 5 | 0.28 | `skills/*/SKILL.md` | dir count with a SKILL.md |
| `skill.activation` | ratio | 0.50 | 0.22 | authored skills invoked vs authored | authored dir-names ∩ `skillUsage` keys ÷ authored (plugin skills are prefixed, so this isolates the user's own skills); usage signal so padding unused skills does not lift P3. Emits a ratio only, never skill names |
| `skill.richness` | ratio | 0.40 | 0.20 | sibling `references/`,`assets/` | fraction bundling support dirs |
| `skill.depth` | count (lines) | 800 | 0.12 | `skills/*/SKILL.md` | total line count |
| `skill.frontmatterQuality` | ratio | 0.80 | 0.10 | SKILL.md frontmatter | fraction with name+description |
| `skill.packaging` | count | 2 | 0.08 | `skills/*.zip` | packaged skill count |

## P4 — Automation & Hooks · weight 9

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `hooks.eventCoverage` | count | 2 | 0.35 | `settings.json .hooks` keys | distinct hook events |
| `hooks.entryCount` | count | 3 | 0.20 | `.hooks[event][].hooks[]` | total hook entries |
| `hooks.customScripts` | count | 2 | 0.30 | `.command` resolved vs `scripts/` | referenced scripts present on disk |
| `hooks.scriptLines` | count | 150 | 0.15 | referenced script files | total lines across scripts |

## P5 — Memory & Knowledge Discipline · weight 10

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `memory.globalPatterns` | count | 5 | 0.35 | `memory/global-patterns/*.md` | file count |
| `memory.indexPresent` | bool | — | 0.15 | `memory/**/index.json` or `MEMORY.md` | exists + parses |
| `memory.projectCoverage` | ratio | 0.30 | 0.25 | `projects/*/memory/*` | fraction of projects with memory |
| `memory.totalArtifacts` | count | 10 | 0.25 | all memory files | total count |

## P6 — Integrations & MCP · weight 9

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `mcp.connectorsEverConnected` | count | 3 | 0.30 | `.claudeAiMcpEverConnected` | length |
| `integration.configuredSurface` | count | 3 | 0.25 | `.mcpServers` + project servers **plus** allow-listed CLIs (`permissions.allow`/`ask` vs `references/cli-catalog.json`) | distinct MCP servers + distinct known CLIs; CLIs substitute for MCP servers so a CLI-first workflow is not penalised. Privacy: leading Bash binary token only, count never rule text |
| `mcp.toolsInvoked` | count | 3 | 0.30 | transcript `attributionMcpServer` | distinct MCP servers used |
| `mcp.pluginProvided` | count | 1 | 0.15 | installed plugins with MCP | count plugin-supplied MCP servers |

## P7 — Ecosystem Fluency · weight 10

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `eco.pluginsInstalled` | count | 2 | 0.20 | `installed_plugins.json` | length |
| `eco.pluginsUsed` | count | 3 | 0.20 | `.pluginUsage` | key count |
| `eco.skillsInvoked` | count | 10 | 0.25 | `.skillUsage` | key count |
| `eco.usageDepth` | count | 3 | 0.15 | `.skillUsage[*].count` | median invocation count |
| `eco.featureAdoption` | ratio | 0.55 | 0.20 | `references/feature-catalog.json` vs footprint | fraction of catalog features with local evidence (tool_use names, settings keys, dirs) |

## P8 — Spec-Driven & Config Sophistication · weight 6

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `cfg.claudeMdDepth` | count (lines) | 80 | 0.30 | `CLAUDE.md` | line count (soft-capped) |
| `cfg.planUsage` | count | 5 | 0.25 | `plans/*` | file count |
| `cfg.specs` | count | 2 | 0.15 | `specs/*` | file count |
| `cfg.autonomousAgents` | count | 2 | 0.20 | `scheduled-tasks/` + `routines/` | entry count |
| `cfg.polish` | count | 2 | 0.10 | output-styles, statusline, keybindings | presence flags |

## P9 — Runtime Craft · weight 14

How well the person *drives* Claude at runtime, read from transcript metadata (never message text). All signals are aggregate numbers.

| Metric ID | kind | x50/r50 | sub-wt | source | extraction |
|---|---|---|---|---|---|
| `runtime.modelRoutingFit` | ratio | 0.50 | 0.30 | transcripts: model × effort × subagent | of cheap-context turns (subagent, or low/medium effort), fraction run on a cheaper model (Haiku/Sonnet). See honesty note. |
| `runtime.effortTiering` | ratio | 0.60 | 0.20 | transcripts: `effort` field | normalized Shannon entropy across the 5 effort tiers (spread, not volume) |
| `runtime.modeFluency` | count | 3.5 | 0.20 | transcripts: `permissionMode` | distinct modes used, +1 when `plan` appears |
| `runtime.cacheEfficiency` | ratio | 0.80 | 0.20 | transcripts: `message.usage` | cache_read ÷ (input + cache_read + cache_creation) tokens |
| `runtime.sessionSubstance` | count | 8 | 0.10 | transcripts: `sessionId` | median tool_use calls per session |

**Honesty notes (P9):**
- `runtime.modelRoutingFit` scores *routing sophistication, not correctness*. The scanner cannot know a task's true difficulty, so it cannot judge whether a model choice was "right" — it only rewards the healthy pattern of pushing cheap/mechanical work down-tier. Read it as a nudge, not a verdict.
- **Context exhaustion is observed but not scored.** The scanner counts compaction/summary markers (`runtime.compactionMarkers`, shown on the card) but does not turn it into a metric: too few such markers exist in real transcripts to measure reliably. Scoring it would be false precision.

---

Pillar weights (v1.3.0, usage-rebalanced): **P1 17 · P2 12 · P3 13 · P4 9 · P5 10 · P6 9 · P7 10 · P8 6 · P9 14 = 100.**
Usage-based pillars (P1 Execution, P7 Ecosystem, P9 Runtime) total 41; presence-based pillars
(P2 Agents, P4 Hooks, P5 Memory, P8 Config) were trimmed to weight config-existence less than
demonstrated use.
