#!/usr/bin/env python3
"""Tests for claude-code-exporter.

Everything that turns registry entries into numbers is a pure function, so it is
tested directly. Only reading the filesystem and running `ps` are left out.

Run with: python3 -m unittest discover -v
"""

import json
import os
import unittest

import claude_code_exporter as cce

HERE = os.path.dirname(os.path.abspath(__file__))


def entries():
    with open(os.path.join(HERE, "testdata", "registry_sample.json"), encoding="utf-8") as f:
        return json.load(f)


# Every pid except 9999 is treated as running.
def alive(pid):
    return int(pid) != 9999


class TestClassify(unittest.TestCase):
    def test_known_entrypoints(self):
        self.assertEqual(cce.classify({"entrypoint": "cli"}), "cli")
        self.assertEqual(cce.classify({"entrypoint": "claude-desktop"}), "desktop")
        self.assertEqual(cce.classify({"entrypoint": "claude-vscode"}), "vscode")

    def test_unknown_entrypoint_falls_into_other(self):
        """A new entrypoint must not silently create a new time series."""
        self.assertEqual(cce.classify({"entrypoint": "some-future-thing"}), "other")

    def test_missing_entrypoint(self):
        self.assertEqual(cce.classify({}), "other")

    def test_tmux_does_not_change_the_bucket(self):
        """A tmux-launched CLI session is still a CLI session."""
        self.assertEqual(cce.classify({"entrypoint": "cli", "tmux": "cc/x:0.0"}), "cli")


class TestNormaliseStatus(unittest.TestCase):
    def test_known(self):
        for st in ("idle", "waiting", "running"):
            self.assertEqual(cce.normalise_status({"status": st}), st)

    def test_missing_becomes_unknown_not_dropped(self):
        """Dropping it would make the status counts disagree with the total."""
        self.assertEqual(cce.normalise_status({}), "unknown")
        self.assertEqual(cce.normalise_status({"status": None}), "unknown")

    def test_unexpected_value(self):
        self.assertEqual(cce.normalise_status({"status": "hibernating"}), "unknown")

    def test_case_insensitive(self):
        self.assertEqual(cce.normalise_status({"status": "IDLE"}), "idle")


class TestParsePs(unittest.TestCase):
    def test_parses(self):
        text = "  PID    RSS  %CPU\n 1001 102400   3.2\n 1002  51200   0.0\n"
        got = cce.parse_ps(text)
        self.assertEqual(got[1001], (102400, 3.2))
        self.assertEqual(got[1002], (51200, 0.0))

    def test_skips_malformed_rows(self):
        self.assertEqual(cce.parse_ps("PID RSS %CPU\nnot a row\n1 2\n"), {})

    def test_empty(self):
        self.assertEqual(cce.parse_ps(""), {})


class TestAggregate(unittest.TestCase):
    def stats(self):
        ps = {1001: (100000, 1.0), 1002: (200000, 2.0), 1003: (300000, 3.0),
              1004: (400000, 4.0), 1005: (500000, 5.0)}
        return cce.aggregate(entries(), ps, alive=alive)

    def test_dead_pids_are_stale_not_sessions(self):
        """The registry keeps files after a crash. Counting them would inflate the
        session count exactly when something has gone wrong."""
        s = self.stats()
        self.assertEqual(s["stale"], 1)
        self.assertEqual(s["by_entrypoint"]["cli"]["count"], 2)
        self.assertEqual(s["registry_entries"], 6)

    def test_resources_summed_per_bucket(self):
        s = self.stats()
        self.assertEqual(s["by_entrypoint"]["cli"]["rss_kb"], 300000)
        self.assertAlmostEqual(s["by_entrypoint"]["cli"]["cpu"], 3.0)

    def test_status_counts_match_session_total(self):
        s = self.stats()
        sessions = sum(v["count"] for v in s["by_entrypoint"].values())
        self.assertEqual(sum(s["by_status"].values()), sessions)

    def test_missing_status_lands_in_unknown(self):
        self.assertEqual(self.stats()["by_status"]["unknown"], 1)

    def test_versions(self):
        s = self.stats()
        self.assertEqual(s["by_version"]["2.1.245"], 2)
        self.assertEqual(s["by_version"]["2.1.241"], 1)

    def test_tmux_managed_counted_separately(self):
        self.assertEqual(self.stats()["tmux_managed"], 2)

    def test_process_missing_from_ps_does_not_crash(self):
        s = cce.aggregate(entries(), {}, alive=alive)
        self.assertEqual(s["by_entrypoint"]["cli"]["rss_kb"], 0)
        self.assertEqual(s["by_entrypoint"]["cli"]["count"], 2)

    def test_empty_registry(self):
        s = cce.aggregate([], {}, alive=alive)
        self.assertEqual(s["registry_entries"], 0)
        self.assertEqual(s["by_entrypoint"], {})


class TestRenderMetrics(unittest.TestCase):
    def text(self):
        ps = dict.fromkeys((1001, 1002, 1003, 1004, 1005), (1024, 1.0))
        return cce.render_metrics(cce.aggregate(entries(), ps, alive=alive), 0.01)

    def test_help_and_type_precede_every_sample(self):
        seen = set()
        for line in self.text().splitlines():
            if line.startswith("# TYPE "):
                name = line.split()[2]
                self.assertNotIn(name, seen, f"TYPE for {name} came after its samples")
            elif line and not line.startswith("#"):
                seen.add(line.split("{")[0].split()[0])

    def test_empty_buckets_are_zero_not_absent(self):
        """A disappearing series breaks alerting; zero here is a fact, not a gap."""
        text = self.text()
        self.assertIn('claude_code_sessions{entrypoint="vscode"} 1', text)
        text_empty = cce.render_metrics(cce.aggregate([], {}, alive=alive))
        for bucket in ("cli", "desktop", "vscode", "other"):
            self.assertIn(f'claude_code_sessions{{entrypoint="{bucket}"}} 0', text_empty)

    def test_memory_reported_in_bytes(self):
        self.assertIn('claude_code_session_memory_bytes{entrypoint="cli"} 2097152', self.text())

    def test_no_session_content_is_exposed(self):
        """Working directories, names and session ids must never become labels."""
        text = self.text()
        for leak in ("cwd", "sessionId", "/Users/", "name="):
            self.assertNotIn(leak, text)

    def test_failure_reports_down(self):
        text = cce.render_metrics(None)
        self.assertIn("claude_code_up 0", text)
        self.assertNotIn("claude_code_sessions{", text)

    def test_every_metric_uses_the_prefix(self):
        for line in self.text().splitlines():
            if line and not line.startswith("#"):
                self.assertTrue(line.startswith("claude_code_"), line)

    def test_ends_with_newline(self):
        self.assertTrue(self.text().endswith("\n"))


class TestReadRegistry(unittest.TestCase):
    def test_missing_directory_is_not_an_error(self):
        self.assertEqual(cce.read_registry("/nonexistent/path/xyz"), [])


if __name__ == "__main__":
    unittest.main()
