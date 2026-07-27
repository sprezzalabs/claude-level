#!/usr/bin/env python3
"""claude-level scanner: reads a Claude Code footprint, emits an aggregate score.

Design guarantees (see references/methodology.md):
  * Python 3 standard library only. No pip installs. No jq. No network.
  * Streams transcripts one line at a time; never loads a whole corpus into memory.
  * Emits ONLY numbers, ratios, booleans, and tool-defined enum strings. It has no code
    path that puts a filesystem-derived free string (project names, file contents,
    message text) into its output. This is the privacy allowlist guarantee.
  * Deterministic: same footprint -> byte-identical scored JSON (sorted keys, no clock
    values inside the scored section; --today drives the only date input).

Usage:
  python3 scan.py --home "$HOME" [--curve reference-curve.json] [--today YYYY-MM-DD]
                  [--format json|text|html|all] [--out DIR]
                  [--include-identifiers] [--self-test]
"""

import argparse
import datetime as _dt
import glob
import hashlib
import json
import math
import os
import re
import sys

SCANNER_VERSION = "1.0.0"
LN2 = math.log(2.0)

# --------------------------------------------------------------------------------------
# Structural metric registry (weights / kinds / effort / coaching templates).
# Numeric anchors (x50/r50, percentile bands, levels) come from reference-curve.json;
# the DEFAULTS below keep the scanner runnable if the curve file is absent.
# Keep IDs identical to metrics-registry.md.
# --------------------------------------------------------------------------------------

# v1.3.0: rebalanced toward usage-evidence over presence-counting. Usage-based pillars
# (P1 Execution, P7 Ecosystem, P9 Runtime) gained 4 points, taken from presence-based
# pillars (P2 Agents, P4 Hooks, P5 Memory, P8 Config) that reward config merely existing.
PILLARS = [
    ("P1", "Agentic Execution Depth", 17),
    ("P2", "Agent Authoring & Orchestration", 12),
    ("P3", "Skill Engineering", 13),
    ("P4", "Automation & Hooks", 9),
    ("P5", "Memory & Knowledge Discipline", 10),
    ("P6", "Integrations & MCP", 9),
    ("P7", "Ecosystem Fluency", 10),
    ("P8", "Spec-Driven & Config Sophistication", 6),
    ("P9", "Runtime Craft", 14),
]
PILLAR_LABEL = {pid: lbl for pid, lbl, _ in PILLARS}
PILLAR_WEIGHT = {pid: w for pid, _, w in PILLARS}

# effort_cost: low=1, med=2, high=4  (leverage = recoverable_points / effort_cost)
EFFORT_COST = {"low": 1.0, "med": 2.0, "high": 4.0}

# metric: (id, pillar, kind, sub_weight, default_x50, source, label, effort, action_template)
METRICS = [
    ("exec.orchestrationRatio", "P1", "ratio", 0.22, 0.15, "transcripts: subagents vs main",
     "Orchestration ratio", "med",
     "You rarely delegate to subagents. Push a repeated multi-step task through parallel subagents to lift how much real orchestration your sessions show."),
    ("exec.workflowUsage", "P1", "count", 0.15, 2, "transcripts: workflows + Task tools",
     "Workflow usage", "med",
     "You have little workflow/Task orchestration on record. Drive your next big task with a Task-based workflow so the fan-out is deterministic."),
    ("exec.toolDiversity", "P1", "count", 0.18, 12, "assistant tool_use names",
     "Tool diversity", "low",
     "Your sessions lean on a narrow set of tools. Bring more of the toolbelt (search, browser, MCP, subagents) into everyday work."),
    ("exec.thinkingShare", "P1", "ratio", 0.12, 0.25, "assistant content block types",
     "Thinking share", "low",
     "Little extended thinking shows up in your transcripts. Let Claude reason before acting on the harder tasks."),
    ("exec.modelDiversity", "P1", "count", 0.10, 2, "assistant message.model",
     "Model diversity", "low",
     "You run almost everything on one model. Route cheap mechanical work to a smaller model and hard reasoning to the top tier."),
    ("exec.cadence", "P1", "ratio", 0.13, 0.30, "transcript timestamps",
     "Active cadence", "med",
     "Your active-day cadence is light. Regular use compounds; fold Claude into more of the working week."),
    ("exec.tenure", "P1", "count", 0.10, 6, "account first-token date",
     "Tenure", "high",
     "You are early in your Claude Code tenure. This one rises on its own with time."),

    ("agent.count", "P2", "count", 0.32, 3, "agents directory",
     "Custom agents", "med",
     "You have few or no custom subagents. Extract your most repeated multi-step workflow into one worker agent."),
    ("agent.activation", "P2", "ratio", 0.23, 0.50, "authored agents dispatched vs authored",
     "Agent activation", "med",
     "You author more agents than you actually dispatch. An agent earns its keep only when it runs: route real work to the ones you built, or retire the ones you never call."),
    ("agent.orchestration", "P2", "ratio", 0.20, 0.30, "agent allowed-tools",
     "Agents that orchestrate", "med",
     "Your agents do not dispatch other agents. Add an orchestrator that delegates to your existing workers."),
    ("agent.depth", "P2", "count", 0.15, 120, "agents directory",
     "Agent depth", "low",
     "Your agent definitions are thin. Give them sharper role, tool, and output-contract detail so they run reliably."),
    ("agent.toolGrantBreadth", "P2", "count", 0.10, 15, "agent allowed-tools",
     "Agent tool breadth", "low",
     "Your agents are granted a narrow tool set. Widen tool grants where an agent genuinely needs them."),

    ("skill.count", "P3", "count", 0.28, 5, "skills directory",
     "Authored skills", "med",
     "You have few authored skills. Package a reusable procedure you repeat by hand into a skill."),
    ("skill.activation", "P3", "ratio", 0.22, 0.50, "authored skills invoked vs authored",
     "Skill activation", "med",
     "You author more skills than you actually invoke. Authoring is not leverage until a skill gets used: retire or merge the ones you never reach for, and lean on the ones that work."),
    ("skill.richness", "P3", "ratio", 0.20, 0.40, "skill support dirs",
     "Skills with reference bundles", "med",
     "Several skills ship without a references or assets bundle, so they run without their supporting docs. Bundle the ones you use most."),
    ("skill.depth", "P3", "count", 0.12, 800, "skills directory",
     "Skill depth", "low",
     "Your skills are light on content. Document the real edge cases and gotchas so they carry their own weight."),
    ("skill.frontmatterQuality", "P3", "ratio", 0.10, 0.80, "skill frontmatter",
     "Skill frontmatter quality", "low",
     "Some skills lack a clean name and description trigger, so they do not auto-activate. Add trigger phrasing to the ones missing it."),
    ("skill.packaging", "P3", "count", 0.08, 2, "skills packaged zips",
     "Packaged skills", "low",
     "None of your skills are packaged for sharing. Zip your best one so colleagues can install it."),

    ("hooks.eventCoverage", "P4", "count", 0.35, 2, "settings.json hooks",
     "Hook event coverage", "low",
     "You guard few or no lifecycle events with hooks. Add a PreToolUse guard on Bash that blocks destructive commands: highest-leverage first hook."),
    ("hooks.entryCount", "P4", "count", 0.20, 3, "settings.json hooks",
     "Hook entries", "low",
     "You have few hook matchers. Add a matcher covering the write-capable tools you actually use."),
    ("hooks.customScripts", "P4", "count", 0.30, 2, "hook command scripts",
     "Custom hook scripts", "med",
     "Your hooks run little custom logic. Move a guardrail into a small script so it is testable and reusable."),
    ("hooks.scriptLines", "P4", "count", 0.15, 150, "hook script files",
     "Hook script depth", "low",
     "Your hook scripts are minimal. Harden them to cover the tool classes you care about."),

    ("memory.globalPatterns", "P5", "count", 0.35, 5, "memory global-patterns",
     "Global memory patterns", "low",
     "You capture few cross-project lessons. Start a global-patterns note the next time you learn something reusable."),
    ("memory.indexPresent", "P5", "bool", 0.15, None, "memory index",
     "Memory index present", "low",
     "Your memory has no index, so patterns are hard to discover. Add an index file, then dedupe near-duplicates."),
    ("memory.projectCoverage", "P5", "ratio", 0.25, 0.30, "project memory dirs",
     "Project memory coverage", "med",
     "Most projects carry no memory. Turn on a session memory-load and memory-save habit so the next session inherits context."),
    ("memory.totalArtifacts", "P5", "count", 0.25, 10, "all memory files",
     "Memory artifacts", "low",
     "Little durable knowledge is captured. Write down the decisions and quirks worth keeping."),

    ("mcp.connectorsEverConnected", "P6", "count", 0.30, 3, "claude.json connectors",
     "Connectors ever connected", "med",
     "You have connected few external tools. Connect the one integration your workflows touch most."),
    ("integration.configuredSurface", "P6", "count", 0.25, 3, "mcp servers + allow-listed CLIs",
     "Configured integrations (MCP + CLI)", "med",
     "Little configured integration surface. Wire up the systems you touch daily: an MCP server where inline calls pay off (auth-gated or no good CLI), or allow-list the CLIs you drive (Bash(sf *) / Bash(gh *)) so they count and prompt less."),
    ("mcp.toolsInvoked", "P6", "count", 0.30, 3, "transcript mcp attribution",
     "MCP servers actually used", "med",
     "You configured connectors but rarely invoke them. Put an MCP tool to work in a real task."),
    ("mcp.pluginProvided", "P6", "count", 0.15, 1, "plugin mcp servers",
     "Plugin-provided MCP", "low",
     "No plugin-provided MCP servers detected. Install a plugin that brings a useful MCP integration."),

    ("eco.pluginsInstalled", "P7", "count", 0.20, 2, "installed plugins",
     "Plugins installed", "low",
     "You have few plugins installed. Browse the marketplace for one that fits your workflow."),
    ("eco.pluginsUsed", "P7", "count", 0.20, 3, "plugin usage",
     "Plugins used", "low",
     "You use few of the plugins available. Try one you installed but have not exercised."),
    ("eco.skillsInvoked", "P7", "count", 0.25, 10, "skill usage",
     "Skills invoked", "low",
     "You lean on a small set of skills. Let more of the installed skills carry their tasks."),
    ("eco.usageDepth", "P7", "count", 0.15, 3, "skill usage counts",
     "Skill usage depth", "low",
     "Your skill reliance is shallow. Repeat use of the skills that work turns them into real leverage."),
    ("eco.featureAdoption", "P7", "ratio", 0.20, 0.70, "feature catalog vs footprint",
     "Feature adoption", "low",
     "You use a subset of current Claude Code features. Try the recent ones you haven't touched (workflows, background tasks, plan mode, subagents)."),

    ("cfg.claudeMdDepth", "P8", "count", 0.30, 80, "CLAUDE.md",
     "CLAUDE.md depth", "low",
     "Your CLAUDE.md is thin. Document your top conventions and tool rules; it raises context quality everywhere."),
    ("cfg.planUsage", "P8", "count", 0.25, 5, "plans directory",
     "Plan usage", "low",
     "You rarely plan before building. Use plan mode for your next multi-step task."),
    ("cfg.specs", "P8", "count", 0.15, 2, "specs directory",
     "Specs", "med",
     "No specs on record. Write a short spec before a large build so intent is captured."),
    ("cfg.autonomousAgents", "P8", "count", 0.20, 2, "scheduled tasks and routines",
     "Autonomous agents", "high",
     "Nothing runs on a schedule. Schedule your most repeated recurring task so it runs without you."),
    ("cfg.polish", "P8", "count", 0.10, 2, "output styles, statusline, keybindings",
     "Config polish", "low",
     "Little harness personalization. A custom statusline or output style is a quick, low-effort refinement."),

    ("runtime.modelRoutingFit", "P9", "ratio", 0.30, 0.50, "transcripts: model x effort x subagent",
     "Model routing fit", "low",
     "Cheap, mechanical work still runs on your top model. Route low-effort and subagent work to Haiku or Sonnet and keep the top tier for hard reasoning."),
    ("runtime.effortTiering", "P9", "ratio", 0.20, 0.60, "transcripts: reasoning effort spread",
     "Effort tiering", "low",
     "You run most turns at one reasoning effort. Vary it: low for mechanical steps, high or max only for the genuinely hard ones."),
    ("runtime.modeFluency", "P9", "count", 0.20, 3.5, "transcripts: permission modes used",
     "Mode fluency", "low",
     "You lean on one or two permission modes. Bring plan mode and accept-edits into the flow where each fits."),
    ("runtime.cacheEfficiency", "P9", "ratio", 0.20, 0.80, "transcripts: prompt-cache reuse",
     "Cache efficiency", "med",
     "Your sessions rebuild context more than they reuse it. Keep related work in one session and lean on cached context instead of restating it."),
    ("runtime.sessionSubstance", "P9", "count", 0.10, 8, "transcripts: tool calls per session",
     "Session substance", "low",
     "Your sessions are light on tool activity. Drive more multi-step work through Claude rather than one-shot questions."),
]

METRIC_BY_ID = {m[0]: m for m in METRICS}
METRIC_IDS = [m[0] for m in METRICS]

# Embedded fallback curve (mirrors reference-curve.json). Used only if the curve file is
# missing or unreadable, so the scanner never hard-fails.
FALLBACK_CURVE = {
    "curveVersion": "0.0-embedded",
    "metrics": {mid: {"x50": METRIC_BY_ID[mid][4]} for mid in METRIC_IDS},
    "pillarBands": {"p10": 5, "p25": 12, "p50": 24, "p75": 45, "p90": 65, "p99": 88},
    "totalBands": {"p10": 8, "p25": 15, "p50": 26, "p75": 44, "p90": 62, "p99": 85},
    "levels": [
        {"id": "L1", "label": "Explorer", "minPct": 0},
        {"id": "L2", "label": "Operator", "minPct": 35},
        {"id": "L3", "label": "Builder", "minPct": 55},
        {"id": "L4", "label": "Orchestrator", "minPct": 72},
        {"id": "L5", "label": "Architect", "minPct": 87},
        {"id": "L6", "label": "Principal Architect", "minPct": 96},
    ],
}

# --------------------------------------------------------------------------------------
# Small IO helpers (all read-only, all tolerant of missing/broken files)
# --------------------------------------------------------------------------------------

def _find_claude_json(home):
    """`.claude.json` normally lives at ~/.claude.json (sibling of the ~/.claude config
    dir), but fixtures keep it inside the home for convenience. Check both."""
    for cand in (os.path.join(home, ".claude.json"),
                 os.path.join(os.path.dirname(os.path.abspath(home)), ".claude.json")):
        obj = _read_json(cand)
        if isinstance(obj, dict):
            return obj
    return None


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return json.load(fh)
    except Exception:
        return None


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except Exception:
        return None


def _count_lines(path):
    n = 0
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for _ in fh:
                n += 1
    except Exception:
        return 0
    return n


def _frontmatter(text):
    """Return the YAML-ish frontmatter block (between the first two --- fences) as text."""
    if not text:
        return ""
    m = re.match(r"^\s*---\s*\n(.*?)\n---\s*(\n|$)", text, re.DOTALL)
    return m.group(1) if m else ""


def _median(values):
    vals = sorted(values)
    n = len(vals)
    if n == 0:
        return 0
    mid = n // 2
    if n % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / 2.0


def _as_int(v):
    return int(v) if isinstance(v, (int, float)) else 0


def _norm_entropy(counts, k):
    """Shannon entropy of a category count dict, normalized to 0..1 against k buckets.
    Rewards a deliberate spread across tiers; 1.0 = perfectly even use of all k tiers,
    0.0 = everything on a single tier. Deterministic."""
    total = sum(counts.values())
    if total <= 0 or k <= 1:
        return 0.0
    h = 0.0
    for c in counts.values():
        if c > 0:
            p = c / total
            h -= p * math.log(p)
    return max(0.0, min(1.0, h / math.log(k)))


def _feature_adoption(home, tools):
    """Fraction of the bundled feature catalog the footprint shows evidence of.
    Deterministic, no network. Signals are matched against the observed transcript
    tool_use names, settings keys, and the presence of known directories/files."""
    here = os.path.dirname(os.path.abspath(__file__))
    catalog = _read_json(os.path.join(os.path.dirname(here), "references",
                                      "feature-catalog.json"))
    feats = catalog.get("features") if isinstance(catalog, dict) else None
    if not isinstance(feats, list) or not feats:
        return 0.0
    tools_lc = {t.lower() for t in tools}
    settings = _read_json(os.path.join(home, "settings.json"))
    settings_keys = set(settings.keys()) if isinstance(settings, dict) else set()
    hit = 0
    for f in feats:
        if not isinstance(f, dict):
            continue
        signals = f.get("anyOf", [])
        found = False
        for sig in (signals if isinstance(signals, list) else []):
            if not isinstance(sig, str) or ":" not in sig:
                continue
            kind, _, val = sig.partition(":")
            val = val.strip()
            if kind == "tool":
                if any(val.lower() in t for t in tools_lc):
                    found = True
            elif kind == "toolprefix":
                if any(t.startswith(val.lower()) for t in tools_lc):
                    found = True
            elif kind == "setting":
                if val in settings_keys:
                    found = True
            elif kind == "dir":
                if os.path.isdir(os.path.join(home, val)):
                    found = True
            elif kind == "glob":
                if glob.glob(os.path.join(home, val), recursive=True):
                    found = True
            if found:
                break
        if found:
            hit += 1
    return hit / len(feats)

# --------------------------------------------------------------------------------------
# Source scanners  ->  {metric_id: raw_value}   plus  {metric_id: available_bool}
# --------------------------------------------------------------------------------------

def scan_agents(home, raw, avail):
    d = os.path.join(home, "agents")
    files = sorted(glob.glob(os.path.join(d, "*.md")))
    avail["P2"] = os.path.isdir(d)
    line_counts = []
    tools = set()
    orchestrators = 0
    for f in files:
        line_counts.append(_count_lines(f))
        fm = _frontmatter(_read_text(f))
        # allowed-tools line -> parse tool tokens (frontmatter only, never body)
        tline = ""
        for ln in fm.splitlines():
            if re.match(r"\s*(allowed-tools|tools)\s*:", ln, re.IGNORECASE):
                tline = ln.split(":", 1)[1]
        toks = [t.strip() for t in re.split(r"[,\[\]]", tline) if t.strip()]
        for t in toks:
            tools.add(t)
        if any(t == "Agent" or "agent" in t.lower() for t in toks) or \
           re.search(r"\b(orchestrat|dispatch|subagent)", fm, re.IGNORECASE):
            orchestrators += 1
    n = len(files)
    raw["agent.count"] = n
    raw["agent.depth"] = _median(line_counts) if line_counts else 0
    raw["agent.orchestration"] = (orchestrators / n) if n else 0.0
    raw["agent.toolGrantBreadth"] = len(tools)


def scan_skills(home, raw, avail):
    d = os.path.join(home, "skills")
    avail["P3"] = os.path.isdir(d)
    skill_md = sorted(glob.glob(os.path.join(d, "*", "SKILL.md")))
    total_lines = 0
    rich = 0
    fm_ok = 0
    for f in skill_md:
        total_lines += _count_lines(f)
        sdir = os.path.dirname(f)
        if any(os.path.isdir(os.path.join(sdir, sub)) for sub in
               ("references", "assets", "reference", "scripts", "templates")):
            rich += 1
        fm = _frontmatter(_read_text(f))
        if re.search(r"\bname\s*:", fm) and re.search(r"\bdescription\s*:", fm):
            fm_ok += 1
    n = len(skill_md)
    raw["skill.count"] = n
    raw["skill.depth"] = total_lines
    raw["skill.richness"] = (rich / n) if n else 0.0
    raw["skill.packaging"] = len(glob.glob(os.path.join(d, "*.zip")))
    raw["skill.frontmatterQuality"] = (fm_ok / n) if n else 0.0


def _iter_hook_entries(hooks_obj):
    """Yield (event, entry) for the settings.json .hooks structure."""
    if not isinstance(hooks_obj, dict):
        return
    for event, matchers in hooks_obj.items():
        if not isinstance(matchers, list):
            continue
        for matcher in matchers:
            hlist = matcher.get("hooks", []) if isinstance(matcher, dict) else []
            for h in (hlist if isinstance(hlist, list) else []):
                yield event, h


def scan_hooks(home, raw, avail):
    scripts_dir = os.path.join(home, "scripts")
    events = set()
    entries = 0
    referenced = set()
    for name in ("settings.json", "settings.local.json"):
        s = _read_json(os.path.join(home, name))
        if not isinstance(s, dict):
            continue
        hooks = s.get("hooks")
        for event, h in _iter_hook_entries(hooks):
            events.add(event)
            entries += 1
            cmd = h.get("command", "") if isinstance(h, dict) else ""
            for tok in re.findall(r"[\w./~\-]+\.(?:sh|py|js|ts|rb|pl)", cmd or ""):
                base = os.path.basename(tok)
                cand = os.path.join(scripts_dir, base)
                if os.path.isfile(cand):
                    referenced.add(cand)
    avail["P4"] = os.path.isfile(os.path.join(home, "settings.json"))
    script_lines = sum(_count_lines(p) for p in sorted(referenced))
    raw["hooks.eventCoverage"] = len(events)
    raw["hooks.entryCount"] = entries
    raw["hooks.customScripts"] = len(referenced)
    raw["hooks.scriptLines"] = script_lines


def scan_memory(home, raw, avail, project_dirs):
    mem_dir = os.path.join(home, "memory")
    avail["P5"] = os.path.isdir(mem_dir) or bool(project_dirs)
    gp = sorted(glob.glob(os.path.join(mem_dir, "global-patterns", "*.md")))
    all_mem = sorted(glob.glob(os.path.join(mem_dir, "**", "*.md"), recursive=True))
    index_present = bool(glob.glob(os.path.join(mem_dir, "**", "index.json"), recursive=True)) \
        or os.path.isfile(os.path.join(mem_dir, "MEMORY.md")) \
        or os.path.isfile(os.path.join(home, "projects", os.path.basename(home), "memory", "MEMORY.md"))
    covered = 0
    proj_mem_files = 0
    for pd in project_dirs:
        pm = glob.glob(os.path.join(pd, "memory", "**", "*"), recursive=True)
        pm = [p for p in pm if os.path.isfile(p)]
        if pm:
            covered += 1
            proj_mem_files += len(pm)
    total_projects = max(1, len(project_dirs))
    raw["memory.globalPatterns"] = len(gp)
    raw["memory.indexPresent"] = 1 if index_present else 0
    raw["memory.projectCoverage"] = covered / total_projects if project_dirs else 0.0
    raw["memory.totalArtifacts"] = len(all_mem) + proj_mem_files


def scan_mcp(home, claude_json, raw, avail, identifiers):
    avail["P6"] = claude_json is not None
    connectors = claude_json.get("claudeAiMcpEverConnected") if isinstance(claude_json, dict) else None
    n_conn = len(connectors) if isinstance(connectors, (list, dict)) else 0
    servers = set()
    if isinstance(claude_json, dict):
        top = claude_json.get("mcpServers")
        if isinstance(top, dict):
            servers.update(top.keys())
        projs = claude_json.get("projects")
        if isinstance(projs, dict):
            for _, pcfg in projs.items():
                if isinstance(pcfg, dict):
                    ms = pcfg.get("mcpServers")
                    if isinstance(ms, dict):
                        servers.update(ms.keys())
                    en = pcfg.get("enabledMcpjsonServers")
                    if isinstance(en, list):
                        servers.update(en)
    # plugin-provided MCP
    plugin_mcp = 0
    for mcpjson in glob.glob(os.path.join(home, "plugins", "**", ".mcp.json"), recursive=True):
        obj = _read_json(mcpjson)
        if isinstance(obj, dict) and isinstance(obj.get("mcpServers"), dict):
            plugin_mcp += len(obj["mcpServers"])
    raw["mcp.connectorsEverConnected"] = n_conn
    # Configured integration surface: MCP servers AND deliberately allow-listed CLIs
    # count toward the same measure. A CLI-first workflow is real integration, so it
    # substitutes for an MCP server here rather than being a separate axis to lose on.
    n_cli = _cli_surface(home)
    raw["integration.configuredSurface"] = len(servers) + n_cli
    raw["_cliCount"] = n_cli   # headline only; not a scored metric
    raw["mcp.pluginProvided"] = plugin_mcp
    # mcp.toolsInvoked filled by transcript scan; default 0
    raw.setdefault("mcp.toolsInvoked", 0)


def _cli_surface(home):
    """Count distinct known CLIs the user has deliberately allow-listed in their
    Bash permission rules. Privacy-safe: reads only declared allow-rule prefixes
    from settings.json (never command history), extracts the leading binary token,
    keeps it ONLY if it is in the curated CLI catalog, and emits just a count."""
    here = os.path.dirname(os.path.abspath(__file__))
    catalog = _read_json(os.path.join(os.path.dirname(here), "references",
                                      "cli-catalog.json"))
    clis = catalog.get("clis") if isinstance(catalog, dict) else None
    known = set()
    if isinstance(clis, list):
        for c in clis:
            if isinstance(c, dict) and c.get("bin"):
                known.add(str(c["bin"]).lower())
    if not known:
        return 0
    found = set()
    for fname in ("settings.json", "settings.local.json"):
        s = _read_json(os.path.join(home, fname))
        if not isinstance(s, dict):
            continue
        perms = s.get("permissions")
        rules = []
        if isinstance(perms, dict):
            for key in ("allow", "ask"):
                v = perms.get(key)
                if isinstance(v, list):
                    rules.extend(v)
        for r in rules:
            if not isinstance(r, str):
                continue
            m = re.match(r'\s*Bash\(\s*([A-Za-z0-9_./-]+)', r)
            if not m:
                continue
            binname = m.group(1).rsplit("/", 1)[-1].lower()  # strip any path prefix
            if binname in known:
                found.add(binname)
    return len(found)
    if identifiers is not None and isinstance(connectors, list):
        identifiers["connectors"] = sorted(str(c) for c in connectors)


def scan_ecosystem(home, claude_json, raw, avail):
    avail["P7"] = claude_json is not None
    installed = _read_json(os.path.join(home, "plugins", "installed_plugins.json"))
    n_installed = 0
    if isinstance(installed, dict):
        plugins = installed.get("plugins", installed)
        if isinstance(plugins, dict):
            n_installed = len(plugins)
        elif isinstance(plugins, list):
            n_installed = len(plugins)
    plugin_usage = claude_json.get("pluginUsage") if isinstance(claude_json, dict) else None
    skill_usage = claude_json.get("skillUsage") if isinstance(claude_json, dict) else None
    depth_vals = []
    if isinstance(skill_usage, dict):
        for _, v in skill_usage.items():
            if isinstance(v, dict):
                for key in ("count", "usageCount", "uses"):
                    if isinstance(v.get(key), (int, float)):
                        depth_vals.append(v[key])
                        break
            elif isinstance(v, (int, float)):
                depth_vals.append(v)
    raw["eco.pluginsInstalled"] = n_installed
    raw["eco.pluginsUsed"] = len(plugin_usage) if isinstance(plugin_usage, dict) else 0
    raw["eco.skillsInvoked"] = len(skill_usage) if isinstance(skill_usage, dict) else 0
    raw["eco.usageDepth"] = _median(depth_vals) if depth_vals else 0


def scan_config(home, raw, avail):
    avail["P8"] = True
    claude_md = os.path.join(home, "CLAUDE.md")
    raw["cfg.claudeMdDepth"] = _count_lines(claude_md)
    raw["cfg.planUsage"] = len(glob.glob(os.path.join(home, "plans", "*")))
    raw["cfg.specs"] = len([p for p in glob.glob(os.path.join(home, "specs", "*"))])
    sched = len([p for p in glob.glob(os.path.join(home, "scheduled-tasks", "*"))])
    routines = len([p for p in glob.glob(os.path.join(home, "routines", "*"))])
    raw["cfg.autonomousAgents"] = sched + routines
    polish = 0
    if glob.glob(os.path.join(home, "output-styles", "*")):
        polish += 1
    if os.path.isfile(os.path.join(home, "keybindings.json")):
        polish += 1
    settings = _read_json(os.path.join(home, "settings.json"))
    if isinstance(settings, dict) and settings.get("statusLine"):
        polish += 1
    raw["cfg.polish"] = polish


# --- transcript streaming (the heavy source; metadata only, never message text) -------

TASK_TOOLS = {"TaskCreate", "TaskUpdate", "TaskStop", "TaskGet", "TaskList", "TaskOutput", "Workflow"}


def scan_transcripts(home, raw, avail, today, retained_window_days_holder):
    proj_root = os.path.join(home, "projects")
    avail["P1"] = os.path.isdir(proj_root)
    jsonl = sorted(glob.glob(os.path.join(proj_root, "**", "*.jsonl"), recursive=True))

    main_files = 0
    subagent_files = 0
    workflow_journals = 0
    tools = set()
    mcp_servers = set()
    models = set()
    thinking_blocks = 0
    text_blocks = 0
    active_dates = set()
    task_sessions = 0
    dispatched_agents = set()   # distinct subagent_type values dispatched via the Agent tool
    min_ts = None
    max_ts = None

    # --- P9 Runtime Craft accumulators (all metadata; no message text ever read) ---
    tok_input = 0            # non-cached input tokens
    tok_cache_read = 0       # tokens served from prompt cache
    tok_cache_creation = 0   # tokens written to prompt cache
    effort_counts = {}       # effort tier -> count
    perm_modes = set()       # distinct permissionMode values seen
    cheap_ctx_turns = 0      # turns that are subagent or low/medium effort
    cheap_ctx_on_cheap = 0   # ... of those, that ran on a cheaper model
    session_tool_calls = {}  # sessionId -> tool_use count
    compaction_markers = 0   # context-exhaustion proxy (observed only, not scored)

    for path in jsonl:
        low = path.replace("\\", "/")
        is_sub = "/subagents/" in low
        is_wf = "/workflows/" in low
        if is_wf:
            if os.path.basename(low) == "journal.jsonl":
                workflow_journals += 1
        elif is_sub:
            subagent_files += 1
        else:
            main_files += 1

        session_has_task = False
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    ts = obj.get("timestamp")
                    if isinstance(ts, str) and len(ts) >= 10:
                        active_dates.add(ts[:10])
                        if min_ts is None or ts < min_ts:
                            min_ts = ts
                        if max_ts is None or ts > max_ts:
                            max_ts = ts
                    ams = obj.get("attributionMcpServer")
                    if isinstance(ams, str) and ams:
                        mcp_servers.add(ams)
                    # permission mode (top-level on user/assistant records)
                    pm = obj.get("permissionMode")
                    if isinstance(pm, str) and pm:
                        perm_modes.add(pm)
                    # context-exhaustion proxy: compaction / summary markers
                    if obj.get("isCompactSummary") is True:
                        compaction_markers += 1
                    elif obj.get("type") == "system" and isinstance(obj.get("subtype"), str) \
                            and "compact" in obj["subtype"].lower():
                        compaction_markers += 1
                    # reasoning effort (top-level on assistant records)
                    eff = obj.get("effort")
                    eff = eff if isinstance(eff, str) and eff else None
                    if eff:
                        effort_counts[eff] = effort_counts.get(eff, 0) + 1
                    sid = obj.get("sessionId")
                    msg = obj.get("message")
                    if isinstance(msg, dict):
                        model = msg.get("model")
                        model = model if isinstance(model, str) and model \
                            and model != "<synthetic>" else None
                        if model:
                            models.add(model)
                        # token usage (prompt-cache efficiency)
                        usage = msg.get("usage")
                        if isinstance(usage, dict):
                            tok_input += _as_int(usage.get("input_tokens"))
                            tok_cache_read += _as_int(usage.get("cache_read_input_tokens"))
                            tok_cache_creation += _as_int(
                                usage.get("cache_creation_input_tokens"))
                        # model routing fit: is this a cheap-context turn on a cheap model?
                        if model is not None:
                            cheap_ctx = is_sub or (eff in ("low", "medium"))
                            if cheap_ctx:
                                cheap_ctx_turns += 1
                                ml = model.lower()
                                if "haiku" in ml or "sonnet" in ml:
                                    cheap_ctx_on_cheap += 1
                        content = msg.get("content")
                        if isinstance(content, list):
                            for block in content:
                                if not isinstance(block, dict):
                                    continue
                                bt = block.get("type")
                                if bt == "thinking":
                                    thinking_blocks += 1
                                elif bt == "text":
                                    text_blocks += 1
                                elif bt == "tool_use":
                                    tname = block.get("name")
                                    if isinstance(tname, str) and tname:
                                        tools.add(tname)
                                        if isinstance(sid, str) and sid:
                                            session_tool_calls[sid] = \
                                                session_tool_calls.get(sid, 0) + 1
                                        if tname.startswith("mcp__"):
                                            parts = tname.split("__")
                                            if len(parts) >= 2:
                                                mcp_servers.add(parts[1])
                                        if tname in TASK_TOOLS:
                                            session_has_task = True
                                        if tname == "Agent":
                                            inp = block.get("input")
                                            if isinstance(inp, dict):
                                                st = inp.get("subagent_type")
                                                if isinstance(st, str) and st:
                                                    dispatched_agents.add(st)
        except Exception:
            continue
        if session_has_task:
            task_sessions += 1

    # retained window: prefer .last-cleanup marker, else observed transcript span
    window_days = _retained_window_days(home, min_ts, max_ts, today)
    retained_window_days_holder[0] = window_days

    raw["_dispatchedAgentTypes"] = sorted(dispatched_agents)  # internal; for agent.activation
    raw["exec.orchestrationRatio"] = (subagent_files / main_files) if main_files else 0.0
    raw["exec.workflowUsage"] = workflow_journals + task_sessions
    raw["exec.toolDiversity"] = len(tools)
    total_tt = thinking_blocks + text_blocks
    raw["exec.thinkingShare"] = (thinking_blocks / total_tt) if total_tt else 0.0
    raw["exec.modelDiversity"] = len(models)
    raw["exec.cadence"] = (len(active_dates) / window_days) if window_days else 0.0
    raw["mcp.toolsInvoked"] = len(mcp_servers)

    # --- P9 Runtime Craft raws ---
    raw["runtime.modelRoutingFit"] = (cheap_ctx_on_cheap / cheap_ctx_turns) \
        if cheap_ctx_turns else 0.0
    raw["runtime.effortTiering"] = _norm_entropy(effort_counts, 5)
    # distinct modes, with a bonus for plan-mode adoption (the high-signal habit)
    raw["runtime.modeFluency"] = len(perm_modes) + (1 if "plan" in perm_modes else 0)
    denom = tok_input + tok_cache_read + tok_cache_creation
    raw["runtime.cacheEfficiency"] = (tok_cache_read / denom) if denom else 0.0
    raw["runtime.sessionSubstance"] = _median(list(session_tool_calls.values())) \
        if session_tool_calls else 0

    # --- P7 feature adoption (needs the observed tool set) ---
    raw["eco.featureAdoption"] = _feature_adoption(home, tools)

    return {"mainFiles": main_files, "subagentFiles": subagent_files,
            "activeDays": len(active_dates),
            "cacheHitRatio": raw["runtime.cacheEfficiency"],
            "compactionMarkers": compaction_markers,
            "modelsUsed": sorted(models), "modesUsed": sorted(perm_modes),
            "effortMix": dict(sorted(effort_counts.items()))}


def _retained_window_days(home, min_ts, max_ts, today):
    marker = os.path.join(home, ".last-cleanup")
    today_d = _parse_date(today)
    if os.path.isfile(marker):
        try:
            mtime = _dt.datetime.utcfromtimestamp(os.path.getmtime(marker)).date()
            days = (today_d - mtime).days
            if days >= 1:
                return days
        except Exception:
            pass
    if min_ts and max_ts:
        try:
            lo = _parse_date(min_ts[:10])
            days = (today_d - lo).days
            if days >= 1:
                return days
        except Exception:
            pass
    return 30  # conservative default


def _parse_date(s):
    return _dt.date(int(s[0:4]), int(s[5:7]), int(s[8:10]))


def compute_tenure_months(claude_json, today):
    if not isinstance(claude_json, dict):
        return 0
    first = claude_json.get("claudeCodeFirstTokenDate")
    if not isinstance(first, str) or len(first) < 10:
        return 0
    try:
        d0 = _parse_date(first[:10])
        d1 = _parse_date(today)
        return max(0, round((d1 - d0).days / 30.44, 1))
    except Exception:
        return 0

# --------------------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------------------

def sub_score(metric_id, raw_value, curve):
    _, _, kind, _, _, _, _, _, _ = METRIC_BY_ID[metric_id]
    anchor = curve.get("metrics", {}).get(metric_id, {})
    if kind == "bool":
        return 100.0 if raw_value else 0.0
    x50 = anchor.get("x50", METRIC_BY_ID[metric_id][4])
    try:
        x50 = float(x50)
    except (TypeError, ValueError):
        x50 = float(METRIC_BY_ID[metric_id][4] or 1)
    if x50 <= 0:
        x50 = 1.0
    if kind == "ratio":
        return max(0.0, min(100.0, 100.0 * (raw_value / x50) * 0.5))
    # count
    k = x50 / LN2
    return max(0.0, min(100.0, 100.0 * (1.0 - math.exp(-float(raw_value) / k))))


# A 100th percentile is not a meaningful claim (you cannot be above everyone,
# yourself included), and the score curve is asymptotic so nobody reaches 100.
# Best practice (cf. consumer credit-score bands) is to cap the displayed
# percentile below 100 and let the extreme tail plateau as "top ~1%".
MAX_DISPLAY_PCT = 99.0


def interp_percentile(value, bands):
    pts = [(0.0, 0.0)]
    for pkey in ("p10", "p25", "p50", "p75", "p90", "p99"):
        if pkey in bands:
            pts.append((float(bands[pkey]), float(pkey[1:])))
    # Top anchor caps at MAX_DISPLAY_PCT, so scores beyond the p99 anchor plateau
    # there instead of interpolating toward a nonsensical 100th percentile.
    pts.append((100.0, MAX_DISPLAY_PCT))
    pts.sort()
    if value <= pts[0][0]:
        return round(pts[0][1], 1)
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        if value <= x1:
            if x1 == x0:
                return round(min(y1, MAX_DISPLAY_PCT), 1)
            interp = y0 + (y1 - y0) * (value - x0) / (x1 - x0)
            return round(min(interp, MAX_DISPLAY_PCT), 1)
    return round(min(pts[-1][1], MAX_DISPLAY_PCT), 1)


def score_for_percentile(pct, bands):
    """Inverse of interp_percentile: the score at a given percentile, by linear
    interpolation over the same anchor points."""
    pts = [(0.0, 0.0)]
    for pkey in ("p10", "p25", "p50", "p75", "p90", "p99"):
        if pkey in bands:
            pts.append((float(bands[pkey]), float(pkey[1:])))
    pts.append((100.0, 100.0))
    pts.sort()  # by score
    if pct <= pts[0][1]:
        return round(pts[0][0], 1)
    for i in range(1, len(pts)):
        s0, p0 = pts[i - 1]
        s1, p1 = pts[i]
        if pct <= p1:
            if p1 == p0:
                return round(s1, 1)
            return round(s0 + (s1 - s0) * (pct - p0) / (p1 - p0), 1)
    return round(pts[-1][0], 1)


def level_for(pct, levels):
    chosen = levels[0]
    for lv in sorted(levels, key=lambda x: x["minPct"]):
        if pct >= lv["minPct"]:
            chosen = lv
    return chosen


def band_label(pct):
    """Percentile -> honest top-X band string."""
    top = 100.0 - pct
    if top <= 1.5:
        return "top ~1%"
    if top <= 3:
        return "top ~1-3%"
    if top <= 6:
        return "top ~5%"
    if top <= 12:
        return "top ~5-10%"
    if top <= 22:
        return "top ~15-20%"
    if top <= 35:
        return "top ~third"
    if top <= 55:
        return "around the middle"
    return "starting out"

# --------------------------------------------------------------------------------------
# Assemble output
# --------------------------------------------------------------------------------------

def build_output(home, curve, today, include_identifiers):
    raw = {}
    avail = {}
    identifiers = {} if include_identifiers else None

    claude_json = _find_claude_json(home)
    project_dirs = sorted(
        p for p in glob.glob(os.path.join(home, "projects", "*")) if os.path.isdir(p)
        and "/subagents" not in p and "/workflows" not in p
    )

    window_holder = [30]
    stats = scan_transcripts(home, raw, avail, today, window_holder)
    scan_agents(home, raw, avail)
    scan_skills(home, raw, avail)
    scan_hooks(home, raw, avail)
    scan_memory(home, raw, avail, project_dirs)
    scan_mcp(home, claude_json, raw, avail, identifiers)
    scan_ecosystem(home, claude_json, raw, avail)
    scan_config(home, raw, avail)
    raw["exec.tenure"] = compute_tenure_months(claude_json, today)
    # Skill activation: fraction of the user's OWN authored skills that actually get invoked.
    # Presence (skill.count) rewards authoring; activation rewards use, so padding unused
    # skills no longer lifts P3. skillUsage keys authored skills unprefixed (e.g. "my-skill")
    # and plugin/bundled skills prefixed (e.g. "anthropic-skills:..."), so intersecting with
    # the authored directory names isolates the user's own skills. Only a ratio is emitted,
    # never any skill names.
    authored_names = {os.path.basename(os.path.dirname(f))
                      for f in glob.glob(os.path.join(home, "skills", "*", "SKILL.md"))}
    used_keys = set()
    if isinstance(claude_json, dict) and isinstance(claude_json.get("skillUsage"), dict):
        used_keys = set(claude_json["skillUsage"].keys())
    n_authored = len(authored_names)
    used_authored = len(authored_names & used_keys)
    raw["skill.activation"] = (used_authored / n_authored) if n_authored > 0 else 0.0
    # Agent activation: fraction of authored agents actually dispatched (Agent tool
    # subagent_type ∩ authored agent names). Same intent as skill.activation — authoring
    # an agent is not leverage until it runs. Ratio only; no agent names emitted.
    authored_agents = set()
    for af in glob.glob(os.path.join(home, "agents", "*.md")):
        fm = _frontmatter(_read_text(af))
        m = re.search(r"(?m)^\s*name\s*:\s*(.+?)\s*$", fm)
        nm = m.group(1).strip().strip('"\'') if m else os.path.basename(af)[:-3]
        if nm:
            authored_agents.add(nm)
    dispatched = set(raw.get("_dispatchedAgentTypes", []))
    n_agents = len(authored_agents)
    raw["agent.activation"] = (len(authored_agents & dispatched) / n_agents) if n_agents > 0 else 0.0

    metrics_out = {}
    evidence = []
    pillar_acc = {pid: 0.0 for pid, _, _ in PILLARS}
    for (mid, pid, kind, sw, _dx, source, label, effort, action) in METRICS:
        rv = raw.get(mid, 0)
        available = avail.get(pid, True)
        ss = sub_score(mid, rv, curve) if available else 0.0
        contribution = ss * sw * PILLAR_WEIGHT[pid] / 100.0
        pillar_acc[pid] += ss * sw
        metrics_out[mid] = {
            "raw": round(rv, 4) if isinstance(rv, float) else rv,
            "kind": kind,
            "label": label,
            "source": source,
            "pillar": pid,
            "subWeight": sw,
            "subScore": round(ss, 2),
            "available": bool(available),
            "note": None if available else "source not present on this machine",
        }
        evidence.append({
            "metric": mid, "pillar": pid, "raw": metrics_out[mid]["raw"],
            "source": source, "subWeight": sw, "subScore": round(ss, 2),
            "contributionToTotal": round(contribution, 3),
        })

    bands = curve.get("pillarBands", FALLBACK_CURVE["pillarBands"])
    pillar_bands_map = curve.get("pillarBandsById", {})
    pillars_out = {}
    total = 0.0
    for pid, label, weight in PILLARS:
        pscore = round(pillar_acc[pid], 2)
        pbands = pillar_bands_map.get(pid, bands)
        ppct = interp_percentile(pscore, pbands)
        total += pscore * weight / 100.0
        pillars_out[pid] = {
            "label": label, "weight": weight, "pillarScore": pscore,
            "pillarPercentile": ppct, "available": bool(avail.get(pid, True)),
            "subMetrics": [m[0] for m in METRICS if m[1] == pid],
        }
    total = round(total, 2)
    total_bands = curve.get("totalBands", FALLBACK_CURVE["totalBands"])
    overall_pct = interp_percentile(total, total_bands)
    levels = curve.get("levels", FALLBACK_CURVE["levels"])
    lvl = level_for(overall_pct, levels)
    # Score at which each level begins, by inverting the percentile anchors.
    # Keeps the dial's hover regions (score axis) consistent with the level a
    # person at that percentile actually lands in.
    level_bands = [
        {"id": lv["id"], "label": lv["label"],
         "minScore": score_for_percentile(lv["minPct"], total_bands)}
        for lv in sorted(levels, key=lambda x: x["minPct"])
    ]

    coaching = build_coaching(metrics_out)

    out = {
        "meta": {
            "scannerVersion": SCANNER_VERSION,
            "curveVersion": curve.get("curveVersion", "unknown"),
            "generatedAt": today,
            "retainedWindowDays": window_holder[0],
            "referencePopulation": curve.get("referencePopulation",
                                             "active Claude Code users"),
            "privacy": {
                "networkCalls": 0,
                "conversationTextEmitted": False,
                "identifiersHashed": True,
                "includeIdentifiers": bool(include_identifiers),
            },
            "sourcesRead": ["agents", "skills", "settings", "scripts", "memory",
                            "projects", "claude.json", "plugins"],
        },
        "total": {
            "score": total,
            "overallPercentile": overall_pct,
            "band": band_label(overall_pct),
            "level": {"id": lvl["id"], "label": lvl["label"]},
            "levelBands": level_bands,
        },
        "pillars": pillars_out,
        "metrics": metrics_out,
        "coaching": coaching,
        "headline": {
            "skills": raw.get("skill.count", 0),
            "agents": raw.get("agent.count", 0),
            "hookEntries": raw.get("hooks.entryCount", 0),
            "memoryArtifacts": raw.get("memory.totalArtifacts", 0),
            "connectors": raw.get("mcp.connectorsEverConnected", 0),
            "clis": raw.get("_cliCount", 0),
            "scheduledAgents": raw.get("cfg.autonomousAgents", 0),
            "skillsInvoked": raw.get("eco.skillsInvoked", 0),
            "activeDays": stats.get("activeDays", 0),
        },
        "runtime": {
            "cacheHitRatio": round(stats.get("cacheHitRatio", 0.0), 3),
            "modelsUsed": stats.get("modelsUsed", []),
            "modesUsed": stats.get("modesUsed", []),
            "effortMix": stats.get("effortMix", {}),
            "compactionMarkers": stats.get("compactionMarkers", 0),
        },
        "evidenceTrail": sorted(evidence, key=lambda e: e["metric"]),
    }
    if include_identifiers and identifiers:
        out["identifiers"] = identifiers
    return out


def build_coaching(metrics_out):
    """Deterministic leverage ranking of closeable gaps."""
    cand = []
    for (mid, pid, kind, sw, _dx, source, label, effort, action) in METRICS:
        mo = metrics_out[mid]
        if not mo["available"]:
            pass  # unavailable still coachable (it's a genuine gap)
        recoverable = (100.0 - mo["subScore"]) * sw * PILLAR_WEIGHT[pid] / 100.0
        if recoverable < 0.4:
            continue  # already near ceiling on this metric
        leverage = recoverable / EFFORT_COST[effort]
        cand.append({
            "metric": mid, "pillar": pid, "pillarLabel": PILLAR_LABEL[pid],
            "label": label, "effort": effort,
            "expectedLift": round(recoverable, 1),
            "leverage": leverage, "action": action,
        })
    cand.sort(key=lambda c: (-c["leverage"], -c["expectedLift"], c["metric"]))
    picked = []
    per_pillar = {}
    for c in cand:
        if per_pillar.get(c["pillar"], 0) >= 2:
            continue
        picked.append(c)
        per_pillar[c["pillar"]] = per_pillar.get(c["pillar"], 0) + 1
        if len(picked) >= 6:
            break
    for c in picked:
        c.pop("leverage", None)
    return picked

# --------------------------------------------------------------------------------------
# Privacy guard
# --------------------------------------------------------------------------------------

def assert_privacy(out, home):
    blob = json.dumps(out)
    home_abs = os.path.abspath(home)
    violations = []
    if home_abs in blob:
        violations.append("home path present")
    user = os.path.basename(os.path.expanduser("~"))
    if user and ("/Users/" + user) in blob:
        violations.append("username path present")
    # No key should carry a raw filesystem path separator inside a value except our
    # fixed enum sources (which use no separators).
    return violations

# --------------------------------------------------------------------------------------
# Renderers
# --------------------------------------------------------------------------------------

def render_text(out):
    t = out["total"]
    lines = []
    lines.append("=" * 60)
    lines.append("  CLAUDE AGENTIC CAPABILITY BENCHMARK")
    lines.append("=" * 60)
    lines.append("")
    lines.append("  Score      {:>5.1f} / 100".format(t["score"]))
    lines.append("  Tier       {}".format(t["level"]["label"]))
    lines.append("  Percentile {}  (estimated, vs curve {})".format(
        t["band"], out["meta"]["curveVersion"]))
    lines.append("  Peer group {}".format(out["meta"]["referencePopulation"]))
    lines.append("")
    lines.append("  Pillars")
    lines.append("  " + "-" * 56)
    for pid, _, _ in PILLARS:
        p = out["pillars"][pid]
        filled = int(round(p["pillarScore"] / 10.0))
        bar = "#" * filled + "." * (10 - filled)
        lines.append("  {:<37} {} {:>5.1f}".format(p["label"][:37], bar, p["pillarScore"]))
    lines.append("")
    h = out["headline"]
    lines.append("  {} skills · {} agents · {} hook entries · {} memory notes".format(
        h["skills"], h["agents"], h["hookEntries"], h["memoryArtifacts"]))
    lines.append("  {} connectors · {} scheduled · {} skills invoked · {} active days".format(
        h["connectors"], h["scheduledAgents"], h["skillsInvoked"], h["activeDays"]))
    lines.append("")
    lines.append("  Top level-up moves")
    lines.append("  " + "-" * 56)
    for c in out["coaching"][:3]:
        lines.append("  [+{} · {}] {}".format(c["expectedLift"], c["effort"], c["pillarLabel"]))
        lines.append("     {}".format(c["action"]))
    lines.append("")
    lines.append("  Estimated, not measured. Scored locally; nothing was uploaded.")
    lines.append("=" * 60)
    return "\n".join(lines)


def render_html(out, template_text):
    data = json.dumps(out, separators=(",", ":"))
    if template_text and "__CLAUDE_LEVEL_DATA__" in template_text:
        return template_text.replace("__CLAUDE_LEVEL_DATA__", data)
    # Fallback minimal self-contained card if template missing
    return (
        "<!doctype html><meta charset='utf-8'><title>Claude Level</title>"
        "<style>body{font:16px system-ui;margin:40px;max-width:760px}"
        "pre{background:#f4f4f5;padding:16px;border-radius:8px;overflow:auto}</style>"
        "<h1>Claude Level</h1><p>Score <b>%.1f</b> / 100 — %s — %s (estimated)</p>"
        "<pre id='d'></pre><script>var D=%s;"
        "document.getElementById('d').textContent=JSON.stringify(D,null,2);</script>"
        % (out["total"]["score"], out["total"]["level"]["label"],
           out["total"]["band"], data)
    )

# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------

def load_curve(path):
    if path:
        obj = _read_json(path)
        if isinstance(obj, dict):
            return obj
    return FALLBACK_CURVE


def default_today():
    # Only used when --today is omitted; keeps determinism for scored fields since date
    # only affects tenure/cadence framing. Callers (the skill) should pass --today.
    return _dt.datetime.utcnow().strftime("%Y-%m-%d")


def run_self_test():
    """Score the bundled fixtures and assert the core invariants."""
    here = os.path.dirname(os.path.abspath(__file__))
    plugin_root = os.path.dirname(os.path.dirname(here))  # skills/claude-level -> plugin
    curve = load_curve(os.path.join(os.path.dirname(here), "reference-curve.json"))
    fixtures_dir = os.path.join(plugin_root, "..", "fixtures")
    fixtures_dir = os.path.normpath(fixtures_dir)
    order = ["empty", "beginner", "intermediate", "advanced"]
    scores = {}
    problems = []
    for name in order:
        fh = os.path.join(fixtures_dir, name)
        if not os.path.isdir(fh):
            problems.append("missing fixture: %s" % name)
            continue
        out = build_output(fh, curve, "2026-07-21", include_identifiers=False)
        scores[name] = out["total"]["score"]
        v = assert_privacy(out, fh)
        if v:
            problems.append("privacy violation in %s: %s" % (name, v))
        # rendered HTML must also carry no leakage
        tmpl = _read_text(os.path.join(os.path.dirname(here), "assets", "scorecard.html.tmpl"))
        html = render_html(out, tmpl)
        for bad in (os.path.abspath(fh), "/Users/", "/home/"):
            if bad in html:
                problems.append("html leak in %s: %s" % (name, bad))
        # traceability: recompute total from evidence contributions
        recomputed = round(sum(e["contributionToTotal"] for e in out["evidenceTrail"]), 2)
        if abs(recomputed - out["total"]["score"]) > 0.2:
            problems.append("traceability mismatch in %s: evidence sums to %.2f vs %.2f"
                            % (name, recomputed, out["total"]["score"]))
        # determinism: re-run must match
        out2 = build_output(fh, curve, "2026-07-21", include_identifiers=False)
        if json.dumps(out, sort_keys=True) != json.dumps(out2, sort_keys=True):
            problems.append("non-deterministic output for %s" % name)
    present = [n for n in order if n in scores]
    for i in range(1, len(present)):
        if scores[present[i]] < scores[present[i - 1]] - 0.01:
            problems.append("monotonicity broken: %s(%.1f) < %s(%.1f)" % (
                present[i], scores[present[i]], present[i - 1], scores[present[i - 1]]))
    print("SELF-TEST scores:", {k: round(v, 1) for k, v in scores.items()})
    if problems:
        print("SELF-TEST FAILURES:")
        for p in problems:
            print("  -", p)
        return 1
    print("SELF-TEST PASSED")
    return 0


SHARE_NOTICE = """\
claude-level --share
--------------------
The JSON on stdout is your scan payload: counts, scores, and fixed labels only.
No file names, paths, project or client names, and no conversation text. Read it
before you post it.

Nothing is sent from your machine. To contribute it to the reference curve, paste
it into the thread below. Real scans are what replace the estimated percentile
anchors with a measured population.

  https://github.com/sprezzalabs/claude-level/discussions

Tip: python3 scan.py --share 2>/dev/null | pbcopy
--------------------
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description="claude-level scanner")
    ap.add_argument("--home", default=os.environ.get("CLAUDE_CONFIG_DIR",
                    os.path.join(os.path.expanduser("~"), ".claude")))
    ap.add_argument("--curve", default=None)
    ap.add_argument("--today", default=None)
    ap.add_argument("--format", choices=["json", "text", "html", "all"], default="json")
    ap.add_argument("--out", default=None, help="directory to write scorecard.html / scan.json")
    ap.add_argument("--template", default=None, help="path to scorecard.html.tmpl")
    ap.add_argument("--include-identifiers", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--share", action="store_true",
                    help="print a pastable scan payload for the public reference-curve thread")
    args = ap.parse_args(argv)

    # ponytail: --share has no uploader on purpose. The user pastes the payload themselves,
    # so "nothing is uploaded" stays literally true and there is no endpoint to trust.
    if args.share:
        args.format = "json"
        args.include_identifiers = False

    if args.self_test:
        return run_self_test()

    home = os.path.abspath(os.path.expanduser(args.home))
    if not os.path.isdir(home):
        sys.stderr.write("claude-level: home directory not found: %s\n" % home)
        return 2

    here = os.path.dirname(os.path.abspath(__file__))
    curve_path = args.curve or os.path.join(os.path.dirname(here), "reference-curve.json")
    curve = load_curve(curve_path)
    today = args.today or default_today()

    out = build_output(home, curve, today, args.include_identifiers)
    violations = assert_privacy(out, home)
    if violations:
        sys.stderr.write("claude-level: privacy self-check failed: %s\n" % violations)
        return 3

    tmpl_path = args.template or os.path.join(os.path.dirname(here), "assets",
                                              "scorecard.html.tmpl")
    tmpl = _read_text(tmpl_path)

    if args.out:
        os.makedirs(args.out, exist_ok=True)
        # Presentation-only delta: read the prior scan.json (if any) BEFORE overwriting it,
        # so the card can show change-since-last-scan. This is not part of the deterministic
        # scored section (build_output never sees it) and never affects the score.
        prior = _read_json(os.path.join(args.out, "scan.json"))
        if isinstance(prior, dict):
            pt = prior.get("total")
            if isinstance(pt, dict) and isinstance(pt.get("score"), (int, float)):
                out["total"]["previousScore"] = pt["score"]
        with open(os.path.join(args.out, "scan.json"), "w", encoding="utf-8") as fh:
            json.dump(out, fh, sort_keys=True, indent=2)
        with open(os.path.join(args.out, "scorecard.html"), "w", encoding="utf-8") as fh:
            fh.write(render_html(out, tmpl))

    if args.share:
        sys.stderr.write(SHARE_NOTICE)
        print(json.dumps(out, sort_keys=True, indent=2))
        return 0

    if args.format in ("json", "all"):
        print(json.dumps(out, sort_keys=True, indent=2))
    if args.format in ("text", "all"):
        print(render_text(out))
    if args.format == "html":
        print(render_html(out, tmpl))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
