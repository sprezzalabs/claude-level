# Claude Agentic Capability Benchmark

**Benchmark your agentic capability from your Claude Code setup and usage.**

Installs as the `claude-level` plugin; run with `/claude-level`.

`claude-level` reads your `~/.claude` footprint — the skills, agents, hooks, and memory
you've built, plus how you actually use Claude Code — and gives you an honest, estimated
sense of where you rank, along with a prioritized level-up path. It runs **entirely on your
machine**. Nothing is uploaded.

## What you get

- A **score out of 100** across eight weighted pillars (execution depth, agent authoring,
  skill engineering, automation & hooks, memory discipline, integrations, ecosystem fluency,
  spec-driven config).
- An **estimated percentile band** and a **tier** from Explorer to Principal Architect.
- A **self-contained HTML scorecard** (radar chart, tier badge) that's safe to screenshot
  and share — it contains only counts and scores, never file names, paths, project names, or
  conversation text.
- A **leverage-ranked set of level-up moves** tailored to your gaps.

## Install

```
/plugin marketplace add sprezzalabs/claude-level
/plugin install claude-level@claude-level
/claude-level
```

Requires **Python 3.8+** (ships with macOS and virtually all Linux). No `pip` installs, no
`node`, no `jq`, no network access.

## How it works

A deterministic Python scanner (`skills/claude-level/scripts/scan.py`) streams your footprint
and emits one compact JSON object of counts and scores. The skill renders the scorecard from
that JSON. Claude never opens your transcripts, memory, or `CLAUDE.md` — it only ever sees
the aggregate numbers.

Run it directly if you like:

```bash
python3 skills/claude-level/scripts/scan.py --home "$HOME/.claude" \
  --today $(date +%F) --out "$HOME/.claude/claude-level" --format text
```

## Honesty about the percentile

A true global percentile is not measurable from public data — no per-user distribution of
these metrics is published, the population is self-selected, and the features are new. So the
percentile is an **estimate** against a versioned, evidence-tiered reference curve, shown as
a band ("top ~5%"), never as false precision. The level-up path is the point; the rank
supports it. See [`skills/claude-level/references/methodology.md`](skills/claude-level/references/methodology.md).

## Contribute your scan

The percentile is estimated, not measured. `--share` prints your scan payload so you can
contribute it to the reference curve:

```bash
python3 skills/claude-level/scripts/scan.py --share 2>/dev/null | pbcopy
```

It prints to stdout and sends nothing anywhere. You paste it into
[Discussions](https://github.com/sprezzalabs/claude-level/discussions) yourself, so
"nothing is uploaded" stays literally true. The payload is counts, scores, and fixed
labels only, and `--share` forces `--include-identifiers` off regardless of how you call it.

## Privacy

The scanner emits only numbers, booleans, and its own fixed labels — it has no code path that
writes a file name, path, project/client name, or conversation text into its output. Connector
names are reduced to a count by default. `python3 skills/claude-level/scripts/scan.py
--self-test` asserts these invariants (plus monotonicity, determinism, and traceability) on
bundled fixtures.

## Development

- `tools/make_fixtures.py` regenerates the four synthetic test homes under `fixtures/`.
- `python3 skills/claude-level/scripts/scan.py --self-test` runs the invariant checks.
- Regenerate the reference curve via the runbook in `references/methodology.md`; bump
  `curveVersion` and append to `CHANGELOG.md`.

## License

MIT. See [LICENSE](LICENSE).
