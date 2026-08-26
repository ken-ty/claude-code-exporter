# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-08-26

Split out of a private monitoring project, where it had been bolted onto a network
exporter. Session counts and link quality answer different questions and belong apart.

### Added

- Session counts by entrypoint (`cli`, `desktop`, `vscode`, `other`), with resident
  memory and CPU summed per bucket.
- Counts by reported status and by Claude Code version. **Version skew is normal and
  invisible without this** — upgrades only apply to newly started sessions.
- `claude_code_stale_registry_entries`, counting registry files whose process is gone.
- `/-/healthy` endpoint and `--once` for one-shot output.
- Tests covering classification, aggregation and Prometheus rendering, including that
  no session content can leak into labels.
- CI on Linux and macOS, asserting the exporter still produces valid metrics when
  Claude Code is not installed at all.

### Notes

- Collection happens at scrape time. Reading the registry and running `ps` takes tens
  of milliseconds, so there is no background loop and no state to lose on restart.
- The external `ccs ls --json` call from the original implementation is gone. The
  registry already carries `status`, so the dependency was unnecessary.

[Unreleased]: https://github.com/ken-ty/claude-code-exporter/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ken-ty/claude-code-exporter/releases/tag/v0.1.0
