#!/usr/bin/env python3
"""Prometheus exporter for Claude Code sessions.

    python3 claude_code_exporter.py --port 9102
    curl localhost:9102/metrics

Reports how many Claude Code sessions are running, split by how they were started,
and how much memory and CPU they are using.

**Session count cannot be derived from process names.** Claude Code, Claude Desktop
and the VS Code extension all execute the same binary, so every one of them ends in
`claude`. The registry at `~/.claude/sessions/<pid>.json` is what tells them apart.

**No session content is exposed.** Working directories, session names and IDs stay
out of the metrics; only counts and resource usage are reported.

Standard library only. Verified on macOS; the registry format is not platform
specific, so other platforms are expected to work but are untested.
"""

import argparse
import http.server
import json
import os
import re
import subprocess
import sys
import time

__version__ = "0.1.0"

REGISTRY = os.environ.get(
    "CLAUDE_CODE_REGISTRY", os.path.expanduser("~/.claude/sessions"))

# Buckets are stable label values, so a new entrypoint from a future release lands
# in "other" rather than silently creating a new time series.
ENTRYPOINTS = {
    "cli": "cli",
    "claude-desktop": "desktop",
    "claude-vscode": "vscode",
}
STATUSES = ("idle", "waiting", "running", "unknown")


def run(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa: BLE001
        return -1, "", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------------------
# Parsers and aggregation
#
# These take data and return data. Everything testable lives here; the only
# untestable parts are reading the filesystem and running ps.
# ---------------------------------------------------------------------------

def classify(entry):
    """Bucket one registry entry by how the session was started.

    `entrypoint` distinguishes the CLI from Claude Desktop and the VS Code
    extension. The `tmux` field is set only when a session manager launched it, so
    it is reported separately rather than folded in — a tmux-launched CLI session is
    still a CLI session.
    """
    ep = (entry.get("entrypoint") or "").strip()
    return ENTRYPOINTS.get(ep, "other")


def normalise_status(entry):
    """Map the registry status onto a fixed set of label values.

    A missing status is `unknown`, not an omission: the session exists either way,
    and dropping it would make the counts disagree with the totals.
    """
    st = (entry.get("status") or "").strip().lower()
    return st if st in STATUSES else "unknown"


def parse_ps(text):
    """Parse `ps -Ao pid,rss,pcpu` into {pid: (rss_kb, cpu_percent)}."""
    out = {}
    for line in (text or "").splitlines()[1:]:
        parts = line.split()
        if len(parts) < 3:
            continue
        try:
            out[int(parts[0])] = (int(parts[1]), float(parts[2]))
        except ValueError:
            continue
    return out


def read_registry(path=REGISTRY):
    """Read every session file. Unreadable or malformed files are skipped."""
    entries = []
    if not os.path.isdir(path):
        return entries
    for name in os.listdir(path):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(path, name), encoding="utf-8") as f:
                entries.append(json.load(f))
        except (OSError, json.JSONDecodeError):
            continue
    return entries


def pid_alive(pid):
    """Signal 0 checks for existence without touching the process."""
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def aggregate(entries, ps_map, alive=pid_alive):
    """Turn registry entries into the numbers that get exported.

    **Entries whose process is gone are counted as stale, not as sessions.** The
    registry keeps files behind after a crash, and counting those would inflate the
    session count exactly when something has gone wrong.
    """
    by_entrypoint = {}
    by_status = dict.fromkeys(STATUSES, 0)
    by_version = {}
    stale = 0
    tmux_managed = 0

    for entry in entries:
        pid = entry.get("pid")
        if not alive(pid):
            stale += 1
            continue
        bucket = classify(entry)
        rss_kb, cpu = ps_map.get(int(pid), (0, 0.0))
        agg = by_entrypoint.setdefault(bucket, {"count": 0, "rss_kb": 0, "cpu": 0.0})
        agg["count"] += 1
        agg["rss_kb"] += rss_kb
        agg["cpu"] += cpu
        by_status[normalise_status(entry)] += 1
        version = (entry.get("version") or "unknown").strip()
        by_version[version] = by_version.get(version, 0) + 1
        if (entry.get("tmux") or "").strip():
            tmux_managed += 1

    return {
        "by_entrypoint": by_entrypoint,
        "by_status": by_status,
        "by_version": by_version,
        "stale": stale,
        "tmux_managed": tmux_managed,
        "registry_entries": len(entries),
    }


def render_metrics(stats, scrape_seconds=None):
    """Render aggregated stats as Prometheus text format.

    Buckets with no sessions are still emitted as `0`. Unlike a measurement that
    could not be taken, zero here is a fact: nothing of that kind is running. A
    disappearing series would break `rate` and alerting on it.
    """
    out = []

    def block(name, help_text, rows):
        out.append(f"# HELP {name} {help_text}")
        out.append(f"# TYPE {name} gauge")
        out.extend(rows)

    out.append("# HELP claude_code_up Whether the exporter could read the session registry.")
    out.append("# TYPE claude_code_up gauge")
    out.append(f"claude_code_up {1 if stats is not None else 0}")
    if stats is None:
        return "\n".join(out) + "\n"

    buckets = sorted(set(ENTRYPOINTS.values()) | {"other"} | set(stats["by_entrypoint"]))
    empty = {"count": 0, "rss_kb": 0, "cpu": 0.0}

    block("claude_code_sessions",
          "Running Claude Code sessions, by how they were started.",
          [f'claude_code_sessions{{entrypoint="{b}"}} '
           f'{stats["by_entrypoint"].get(b, empty)["count"]}' for b in buckets])

    block("claude_code_session_memory_bytes",
          "Resident memory of running sessions, summed per entrypoint.",
          [f'claude_code_session_memory_bytes{{entrypoint="{b}"}} '
           f'{stats["by_entrypoint"].get(b, empty)["rss_kb"] * 1024}' for b in buckets])

    block("claude_code_session_cpu_percent",
          "CPU percent of running sessions, summed per entrypoint. 100 is one core.",
          [f'claude_code_session_cpu_percent{{entrypoint="{b}"}} '
           f'{round(stats["by_entrypoint"].get(b, empty)["cpu"], 1)}' for b in buckets])

    block("claude_code_sessions_by_status",
          "Running sessions by reported status.",
          [f'claude_code_sessions_by_status{{status="{s}"}} {n}'
           for s, n in sorted(stats["by_status"].items())])

    block("claude_code_sessions_by_version",
          "Running sessions by Claude Code version. Useful for spotting a partial upgrade.",
          [f'claude_code_sessions_by_version{{version="{v}"}} {n}'
           for v, n in sorted(stats["by_version"].items())])

    block("claude_code_tmux_managed_sessions",
          "Sessions started by a tmux-based session manager.",
          [f'claude_code_tmux_managed_sessions {stats["tmux_managed"]}'])

    block("claude_code_stale_registry_entries",
          "Registry files whose process is gone. Grows when sessions crash rather than exit.",
          [f'claude_code_stale_registry_entries {stats["stale"]}'])

    block("claude_code_registry_entries",
          "Total files in the session registry, stale ones included.",
          [f'claude_code_registry_entries {stats["registry_entries"]}'])

    if scrape_seconds is not None:
        block("claude_code_scrape_duration_seconds",
              "Time taken to collect these metrics.",
              [f"claude_code_scrape_duration_seconds {round(scrape_seconds, 4)}"])
    return "\n".join(out) + "\n"


def collect(registry=REGISTRY):
    """Read everything and aggregate it. Cheap enough to run per scrape."""
    started = time.time()
    entries = read_registry(registry)
    _rc, ps_out, _err = run(["ps", "-Ao", "pid,rss,pcpu"])
    stats = aggregate(entries, parse_ps(ps_out))
    return stats, time.time() - started


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class _Handler(http.server.BaseHTTPRequestHandler):
    registry = REGISTRY

    def do_GET(self):  # noqa: N802
        path = self.path.rstrip("/")
        if path in ("", "/metrics"):
            try:
                stats, elapsed = collect(self.registry)
                body = render_metrics(stats, elapsed)
            except Exception as e:  # noqa: BLE001
                print(f"collect failed: {e}", file=sys.stderr)
                body = render_metrics(None)
            self._respond(200, body, "text/plain; version=0.0.4; charset=utf-8")
        elif path == "/-/healthy":
            self._respond(200, "ok\n", "text/plain; charset=utf-8")
        else:
            self.send_error(404)

    def _respond(self, code, body, content_type):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        """Silence per-scrape access logs."""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=9102, help="port to listen on")
    ap.add_argument("--bind", default="0.0.0.0", help="address to bind to")
    ap.add_argument("--registry", default=REGISTRY, help="path to the session registry")
    ap.add_argument("--once", action="store_true",
                    help="print metrics to stdout and exit, without serving")
    ap.add_argument("--version", action="version", version=f"claude-code-exporter {__version__}")
    args = ap.parse_args()

    if args.once:
        stats, elapsed = collect(args.registry)
        sys.stdout.write(render_metrics(stats, elapsed))
        return

    _Handler.registry = args.registry
    srv = http.server.ThreadingHTTPServer((args.bind, args.port), _Handler)
    print(f"[*] registry {args.registry}")
    print(f"[*] metrics on http://{args.bind}:{args.port}/metrics")
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
