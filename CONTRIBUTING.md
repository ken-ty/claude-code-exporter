# Contributing

## Reporting a problem

Include:

```bash
python3 claude_code_exporter.py --once
python3 --version
```

**If a count looks wrong, the registry is the place to look.** One entry, with the
paths removed:

```bash
cat ~/.claude/sessions/<pid>.json | python3 -m json.tool
```

**Redact `cwd`, `name` and `sessionId` before pasting.** Only `pid`, `entrypoint`,
`status`, `version` and `tmux` matter here.

## Platform support

**Verified on macOS.** Linux and Windows reports are welcome — especially Windows,
where the `ps -Ao pid,rss,pcpu` call has no equivalent and memory and CPU will read as
zero until someone implements it.

If you add a platform, keep the collector split from the parser so the aggregation
stays testable everywhere.

## Changes

- **Standard library only.** A single dependency-free file is the point.
- **New metrics need a test.** Add a fixture to `testdata/registry_sample.json` and
  assert against it.
- **Never expose session content.** No `cwd`, no names, no ids — as labels or
  anywhere else. It is a privacy problem and a cardinality problem at once.
- **Label values must come from a fixed set.** An unrecognised `entrypoint` belongs in
  `other`; a new value appearing on its own would create a series nobody expected.
- **Empty buckets emit `0`.** A vanishing series breaks `rate()` and alerting.
- **Base units.** Bytes and seconds, with matching suffixes.

```bash
make test
make lint
```

## Running the linter locally

`ruff` is not a dependency of the tool, so it is not installed with it. **Install it
outside the project** — a stray `pip install` into the system Python fails on modern
macOS (PEP 668) and is not something a single-file tool should require.

```bash
uvx ruff check .
```

```bash
pipx install ruff && ruff check .
```

```bash
python3 -m venv /tmp/ruff && /tmp/ruff/bin/pip install ruff && /tmp/ruff/bin/ruff check .
```

**Run it before pushing.** CI runs the same command, and lint is the one job that
fails on things the tests cannot catch.

## Commit messages

Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`). Put the reasoning
in the body; the diff shows what changed.
