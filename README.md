# claude-code-exporter

[![CI](https://github.com/ken-ty/claude-code-exporter/actions/workflows/ci.yml/badge.svg)](https://github.com/ken-ty/claude-code-exporter/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

A Prometheus exporter for [Claude Code](https://claude.com/claude-code) sessions:
**how many are running, how they were started, and what they are costing you in
memory and CPU.**

Standard library only. Single file. No `sudo`.

[日本語 README](README.ja.md)

## Why a registry and not a process list

**You cannot count Claude Code sessions by process name.** Claude Code, Claude Desktop
and the VS Code extension all execute the same binary, so `comm` ends in `claude` for
every one of them. Counting processes gives a number that looks right and is wrong.

The registry at `~/.claude/sessions/<pid>.json` records `entrypoint` for each session,
which is what actually distinguishes them.

**It also keeps files behind when a session crashes.** Those are reported as
`claude_code_stale_registry_entries` rather than counted as sessions — otherwise the
session count would inflate at exactly the moment something went wrong.

## Running it

```bash
python3 claude_code_exporter.py --port 9102
```

```bash
curl localhost:9102/metrics
```

Metrics are collected when scraped. A scrape reads the registry and runs `ps` once,
which takes a few tens of milliseconds, so there is no background loop and no state.

```bash
python3 claude_code_exporter.py --once   # print and exit
```

### As a background service

macOS, under `launchd`:

```xml
<!-- ~/Library/LaunchAgents/com.example.claude-code-exporter.plist -->
<dict>
  <key>Label</key><string>com.example.claude-code-exporter</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>/path/to/claude_code_exporter.py</string>
    <string>--port</string><string>9102</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict>
```

Linux, under systemd, or anything else that keeps a process alive. It holds no state,
so restarting it costs nothing.

## Metrics

| Metric | Labels | Description |
| --- | --- | --- |
| `claude_code_up` | | `1` if the registry could be read |
| `claude_code_sessions` | `entrypoint` | Running sessions, by how they were started |
| `claude_code_session_memory_bytes` | `entrypoint` | Resident memory, summed |
| `claude_code_session_cpu_percent` | `entrypoint` | CPU percent, summed. `100` is one core |
| `claude_code_sessions_by_status` | `status` | `idle`, `waiting`, `running`, `unknown` |
| `claude_code_sessions_by_version` | `version` | **Spots a partial upgrade** |
| `claude_code_tmux_managed_sessions` | | Sessions launched by a tmux session manager |
| `claude_code_stale_registry_entries` | | Files whose process is gone |
| `claude_code_registry_entries` | | Total files, stale included |
| `claude_code_scrape_duration_seconds` | | Time to collect |

`entrypoint` is one of `cli`, `desktop`, `vscode`, `other`. **An entrypoint added by a
future release lands in `other`** rather than quietly creating a new time series.

**Empty buckets are reported as `0`, not omitted.** A series that disappears breaks
`rate()` and any alert built on it. Zero here is a fact — nothing of that kind is
running — which is different from a measurement that could not be taken.

### What is deliberately not exported

**No session content.** Working directories, session names, session IDs and prompts
never appear, as labels or otherwise. Only counts and resource usage.

That is a privacy decision and a cardinality one: `cwd` as a label would create a new
time series per directory and never release them.

## Prometheus configuration

```yaml
scrape_configs:
  - job_name: claude_code
    static_configs:
      - targets: ["your-machine.local:9102"]
```

**Scrape it, do not push it.** When a laptop leaves the network the target goes `down`,
and that is information — it separates "quiet" from "absent".

`.local` names survive DHCP changes, so there is no address to keep up to date.

See [docs/architecture.html](docs/architecture.html) for how this looks with several
machines: each Mac runs the exporter, one of them also runs Prometheus and Grafana, and
the whole database is backed up once a day.

### Things worth alerting on

```yaml
groups:
  - name: claude_code
    rules:
      - alert: ClaudeCodeStaleEntries
        # Sessions are crashing rather than exiting cleanly.
        expr: claude_code_stale_registry_entries > 5
        for: 30m

      - alert: ClaudeCodeVersionSkew
        # More than one version running: an upgrade only took effect in new sessions.
        expr: count(claude_code_sessions_by_version > 0) > 1
        for: 1h

      - alert: ClaudeCodeMemoryHigh
        expr: sum(claude_code_session_memory_bytes) > 8e9
        for: 15m
```

### What it is actually good for

**Correlating your own load with everything else.** Running ten sessions in parallel
costs memory and CPU, and the effect shows up somewhere else — swap, fan noise, a
slower machine, a saturated uplink. Those become visible only when the session count
sits on the same time axis as the rest.

**Version skew is the surprise.** Claude Code upgrades apply to new sessions, so a
long-lived one keeps running the old build. Three versions at once is normal and
invisible without this.

## Configuration

| Flag | Default | |
| --- | --- | --- |
| `--port` | `9102` | Port to listen on |
| `--bind` | `0.0.0.0` | Address to bind |
| `--registry` | `~/.claude/sessions` | Registry path |
| `--once` | | Print metrics and exit |

`CLAUDE_CODE_REGISTRY` sets the registry path from the environment.

## Requirements

Python 3.9 or newer. Nothing to install.

**Verified on macOS.** The registry format is not platform specific, so Linux and
Windows are expected to work, but they are untested — and on Windows the `ps` call
used for memory and CPU has no equivalent, so those figures will read as zero until
that is implemented. Reports welcome.

## Development

```bash
make test
```

```bash
make lint
```

Aggregation is pure — registry entries in, numbers out — so it is tested directly
against fixtures. Reading the filesystem and running `ps` are covered by a smoke job
that asserts the exporter still produces valid metrics when **no** Claude Code is
installed.

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Related

Wi-Fi and link quality for the same machine:
[macos-netwatch-exporter](https://github.com/ken-ty/macos-netwatch-exporter). The two
were one tool until it became clear they answer different questions.

## License

[Apache-2.0](LICENSE)
