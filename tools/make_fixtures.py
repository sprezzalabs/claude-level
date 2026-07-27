#!/usr/bin/env python3
"""Generate deterministic test-home fixtures for claude-level.

Produces four synthetic ~/.claude footprints of increasing richness under
fixtures/{empty,beginner,intermediate,advanced}. The `advanced` fixture mirrors a
power-user *shape* using entirely fake names, so CI never ships real client data.

Re-run any time: it wipes and rebuilds the fixtures directory.
"""
import json
import os
import shutil

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixtures"))

FM = "---\nname: {name}\ndescription: Use when {desc}. Triggers on demo tasks.\n---\n"


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def wj(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2)


def transcript(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for ln in lines:
            fh.write(json.dumps(ln) + "\n")


def asst(model, blocks, ts, effort=None, mode=None, sid=None, usage=None):
    rec = {"type": "assistant", "timestamp": ts,
           "message": {"model": model, "content": blocks}}
    if effort:
        rec["effort"] = effort
    if mode:
        rec["permissionMode"] = mode
    if sid:
        rec["sessionId"] = sid
    if usage is not None:
        rec["message"]["usage"] = usage
    return rec


def usage(inp, cache_read, cache_creation=0):
    return {"input_tokens": inp, "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": cache_creation, "output_tokens": 500}


def blk(t, name=None):
    b = {"type": t}
    if name:
        b["name"] = name
    return b


def skill(home, name, desc, lines, rich=False):
    body = FM.format(name=name, desc=desc) + ("\nDetail line.\n" * lines)
    w(os.path.join(home, "skills", name, "SKILL.md"), body)
    if rich:
        w(os.path.join(home, "skills", name, "references", "ref.md"), "reference\n")


def agent(home, name, lines, orchestrator=False, tools="Read, Edit, Bash"):
    at = tools + (", Agent" if orchestrator else "")
    body = "---\nname: {n}\ndescription: demo agent\nallowed-tools: {t}\n---\n".format(n=name, t=at)
    body += "Role detail.\n" * lines
    w(os.path.join(home, "agents", name + ".md"), body)


# ---------------------------------------------------------------- empty
def build_empty(home):
    wj(os.path.join(home, "settings.json"), {})


# ---------------------------------------------------------------- beginner
def build_beginner(home):
    wj(os.path.join(home, "settings.json"), {})
    w(os.path.join(home, "CLAUDE.md"), "# My setup\n" + ("A convention.\n" * 30))
    skill(home, "note-taker", "you take notes", 40)
    wj(os.path.join(home, ".claude.json"), {
        "claudeCodeFirstTokenDate": "2026-05-01T10:00:00Z",
        "skillUsage": {"note-taker": {"count": 3}, "other": {"count": 1}},
        "pluginUsage": {"p1": 1},
    })
    transcript(os.path.join(home, "projects", "proj-01", "s1.jsonl"), [
        asst("claude-sonnet-5", [blk("text"), blk("tool_use", "Read")], "2026-07-10T09:00:00Z"),
        asst("claude-sonnet-5", [blk("text"), blk("tool_use", "Edit")], "2026-07-11T09:00:00Z"),
    ])


# ---------------------------------------------------------------- intermediate
def build_intermediate(home):
    wj(os.path.join(home, "settings.json"), {
        "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "bash scripts/guard.sh"}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "python3 scripts/save.py"}]}],
        }
    })
    w(os.path.join(home, "scripts", "guard.sh"), "#!/bin/sh\necho guard\n" * 20)
    w(os.path.join(home, "scripts", "save.py"), "print('save')\n" * 20)
    w(os.path.join(home, "CLAUDE.md"), "# Setup\n" + ("Convention.\n" * 120))
    for i, r in ((1, True), (2, True), (3, False), (4, False)):
        skill(home, "skill-%d" % i, "task %d" % i, 60, rich=r)
    agent(home, "worker", 80)
    agent(home, "orchestrator", 100, orchestrator=True, tools="Read, Edit, Bash, Grep, Glob")
    for i in range(3):
        w(os.path.join(home, "memory", "global-patterns", "pat-%d.md" % i), "pattern\n")
    wj(os.path.join(home, "memory", "global-patterns", "index.json"), {"patterns": 3})
    wj(os.path.join(home, "plugins", "installed_plugins.json"), {"plugins": {"a": {}, "b": {}}})
    cj = {
        "claudeCodeFirstTokenDate": "2026-03-20T10:00:00Z",
        "claudeAiMcpEverConnected": ["drive", "gmail"],
        "skillUsage": {("s%d" % i): {"count": (i % 5) + 1} for i in range(12)},
        "pluginUsage": {("pl%d" % i): 1 for i in range(4)},
        "mcpServers": {"srv1": {}},
        "projects": {"/x": {"mcpServers": {"srv2": {}}}},
    }
    wj(os.path.join(home, ".claude.json"), cj)
    w(os.path.join(home, "plans", "plan-1.md"), "plan\n")
    w(os.path.join(home, "plans", "plan-2.md"), "plan\n")
    # projects with memory + richer transcripts (incl one subagent)
    # moderate runtime sophistication: 2 effort tiers, 2 modes (incl plan), some cache reuse,
    # a cheap subagent turn on a cheap model (partial model-routing fit)
    for pi in range(2):
        pdir = os.path.join(home, "projects", "proj-%02d" % pi)
        w(os.path.join(pdir, "memory", "notes.md"), "note\n")
        dates = ["2026-07-%02d" % (5 + pi * 3 + d) for d in range(4)]
        sid = "sess-int-%02d" % pi
        lines = []
        for di, dt in enumerate(dates):
            # hard turns: opus on high effort; light turns: sonnet on medium effort
            model = "claude-opus-4-8" if di % 2 else "claude-sonnet-5"
            eff = "high" if di % 2 else "medium"
            mode = "plan" if di == 0 else "default"
            lines.append(asst(model, [blk("thinking"), blk("text"),
                         blk("tool_use", "Read"), blk("tool_use", "Grep"),
                         blk("tool_use", "mcp__drive__search")], dt + "T09:00:00Z",
                         effort=eff, mode=mode, sid=sid,
                         usage=usage(1000, 2500, 500)))
        transcript(os.path.join(pdir, "main.jsonl"), lines)
        transcript(os.path.join(pdir, "subagents", "agent-1.jsonl"),
                   [asst("claude-haiku-4-5", [blk("text"), blk("tool_use", "Bash")],
                    dates[0] + "T09:05:00Z", effort="low", sid=sid,
                    usage=usage(400, 1200))])


# ---------------------------------------------------------------- advanced
def build_advanced(home):
    hooks = {}
    events = ["PreToolUse", "PostToolUse", "SessionStart", "Stop", "UserPromptSubmit"]
    for i, ev in enumerate(events):
        hooks[ev] = [{"matcher": "*", "hooks": [{"type": "command",
                     "command": "bash scripts/hook%d.sh" % i}]}]
    hooks["PreToolUse"].append({"matcher": "Bash",
                                "hooks": [{"type": "command", "command": "python3 scripts/guard.py"}]})
    wj(os.path.join(home, "settings.json"), {"hooks": hooks, "statusLine": {"type": "command", "command": "x"}})
    for i in range(len(events)):
        w(os.path.join(home, "scripts", "hook%d.sh" % i), "#!/bin/sh\necho h\n" * 40)
    w(os.path.join(home, "scripts", "guard.py"), "print('g')\n" * 60)
    w(os.path.join(home, "CLAUDE.md"), "# Big setup\n" + ("Detailed convention line.\n" * 400))
    for i in range(20):
        skill(home, "skill-%02d" % i, "advanced task %d" % i, 120, rich=(i < 12))
    w(os.path.join(home, "skills", "packaged-a.zip"), "PK\n")
    w(os.path.join(home, "skills", "packaged-b.zip"), "PK\n")
    for i in range(9):
        agent(home, "agent-%02d" % i, 200, orchestrator=(i < 4),
              tools="Read, Edit, Bash, Grep, Glob, WebFetch, WebSearch, Task")
    for i in range(12):
        w(os.path.join(home, "memory", "global-patterns", "pat-%02d.md" % i), "pattern\n")
    wj(os.path.join(home, "memory", "global-patterns", "index.json"), {"patterns": 12})
    wj(os.path.join(home, "plugins", "installed_plugins.json"),
       {"plugins": {"a": {}, "b": {}, "c": {}}})
    wj(os.path.join(home, "plugins", "some-plugin", ".mcp.json"), {"mcpServers": {"pm1": {}}})
    for i in range(20):
        w(os.path.join(home, "plans", "plan-%02d.md" % i), "plan\n")
    w(os.path.join(home, "specs", "spec-1.md"), "spec\n")
    w(os.path.join(home, "specs", "spec-2.md"), "spec\n")
    for i in range(4):
        w(os.path.join(home, "scheduled-tasks", "task-%d.json" % i), "{}\n")
    w(os.path.join(home, "routines", "routine-1.json"), "{}\n")
    w(os.path.join(home, "output-styles", "style.md"), "style\n")
    wj(os.path.join(home, "keybindings.json"), {"bind": "x"})
    cj = {
        "claudeCodeFirstTokenDate": "2026-01-10T10:00:00Z",
        "claudeAiMcpEverConnected": ["drive", "gmail", "cal", "slack", "tldraw"],
        "skillUsage": {("s%02d" % i): {"count": (i % 8) + 2} for i in range(50)},
        "pluginUsage": {("pl%d" % i): 1 for i in range(9)},
        "mcpServers": {"srv1": {}, "srv2": {}},
        "projects": {"/a": {"mcpServers": {"srv3": {}}}, "/b": {"enabledMcpjsonServers": ["srv4"]}},
    }
    wj(os.path.join(home, ".claude.json"), cj)
    tools_pool = ["Read", "Edit", "Bash", "Grep", "Glob", "Write", "WebFetch", "WebSearch",
                  "mcp__drive__search", "mcp__gmail__get_message", "mcp__slack__send",
                  "Agent", "Skill", "TaskCreate"]
    # full runtime craft: all 5 effort tiers, 4 modes (incl plan), high cache reuse,
    # cheap/mechanical work routed to cheaper models, dense multi-tool sessions
    effort_cycle = ["low", "medium", "high", "xhigh", "max"]
    mode_cycle = ["plan", "acceptEdits", "auto", "default"]
    for pi in range(12):
        pdir = os.path.join(home, "projects", "proj-%02d" % pi)
        w(os.path.join(pdir, "memory", "notes.md"), "note\n")
        sid = "sess-adv-%02d" % pi
        lines = []
        for d in range(4):
            dt = "2026-06-%02d" % (10 + pi + d)
            eff = effort_cycle[(pi + d) % 5]
            # route low/medium effort to a cheap model; hard effort to opus
            if eff in ("low", "medium"):
                model = "claude-haiku-4-5" if eff == "low" else "claude-sonnet-5"
            else:
                model = "claude-opus-4-8"
            mode = mode_cycle[(pi + d) % 4]
            blocks = [blk("thinking"), blk("thinking"), blk("text")]
            for tn in tools_pool[(pi + d) % 6: (pi + d) % 6 + 6]:
                blocks.append(blk("tool_use", tn))
            lines.append(asst(model, blocks, dt + "T09:00:00Z",
                         effort=eff, mode=mode, sid=sid,
                         usage=usage(800, 9000, 400)))
        transcript(os.path.join(pdir, "main.jsonl"), lines)
        transcript(os.path.join(pdir, "subagents", "agent-1.jsonl"),
                   [asst("claude-haiku-4-5", [blk("text"), blk("tool_use", "Bash")],
                    "2026-06-15T10:00:00Z", effort="low", sid=sid, usage=usage(300, 4000))])
        transcript(os.path.join(pdir, "subagents", "agent-2.jsonl"),
                   [asst("claude-sonnet-5", [blk("text"), blk("tool_use", "Grep")],
                    "2026-06-16T10:00:00Z", effort="medium", sid=sid, usage=usage(300, 4000))])
    transcript(os.path.join(home, "projects", "proj-00", "workflows", "wf1", "journal.jsonl"),
               [{"type": "system", "timestamp": "2026-06-20T10:00:00Z"}])


def main():
    if os.path.isdir(ROOT):
        shutil.rmtree(ROOT)
    build_empty(os.path.join(ROOT, "empty"))
    build_beginner(os.path.join(ROOT, "beginner"))
    build_intermediate(os.path.join(ROOT, "intermediate"))
    build_advanced(os.path.join(ROOT, "advanced"))
    print("fixtures written to", ROOT)


if __name__ == "__main__":
    main()
