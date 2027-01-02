#!/usr/bin/env python3
"""Cases for check_alert_channels.py."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

SCRIPT = Path(__file__).resolve().parents[1] / "check_alert_channels.py"
OMIT = object()


def rule(name, channel=OMIT, record=False):
    body = {"expr": "up", ("record" if record else "alert"): name}
    if channel is not OMIT:
        body["labels"] = {"severity": "warning", "channel": channel}
    return body


def prom(groups, name="x"):
    return {
        "apiVersion": "monitoring.coreos.com/v1",
        "kind": "PrometheusRule",
        "metadata": {"name": name, "labels": {"channel": "bussiense"}},
        "spec": {"groups": [{"name": g, "rules": rules} for g, rules in groups]},
    }


def run(root):
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(root)], text=True, capture_output=True
    )


class Tests(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Empty document, then two groups: business, infra, recording, no channel.
            (root / "a.yaml").write_text(yaml.safe_dump_all([
                None,
                prom([
                    ("g1", [
                        rule("Biz", "business"),
                        rule("Inf", "infra"),
                        rule("job:up:sum", record=True),
                        {"alert": "NoLabels", "expr": "up"},
                    ]),
                    ("g2", [{"alert": "SeverityOnly", "expr": "up", "labels": {"severity": "warning"}}]),
                ]),
            ]))
            (root / "b.yaml").write_text(yaml.safe_dump(
                prom([("g3", [rule("AlsoInfra", "infra")])], "b")
            ))
            proc = run(root)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_invalid(self):
        bad = {
            "Typo": "bussiense",
            "Empty": "",
            "Null": None,
            "List": ["business"],
            "Dict": {"foo": "bar"},
            "Num": 7,
            "Bool": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.yaml").write_text(yaml.safe_dump(
                prom([("ok", [rule("Kept", "business")])], "a")
            ))
            groups = [("good", [rule("Fine", "infra")])]
            groups += [(name, [rule(name, value)]) for name, value in bad.items()]
            (root / "b.yaml").write_text(yaml.safe_dump(prom(groups, "b")))
            (root / "c.yaml").write_text(yaml.safe_dump(
                {"kind": "ConfigMap", "metadata": {"name": "nope"}}
            ))
            proc = run(root)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("b.yaml", proc.stderr)
        for name, value in bad.items():
            self.assertIn(f"alert {name}:", proc.stderr)
            self.assertIn(repr(value), proc.stderr)
        self.assertIn("c.yaml", proc.stderr)
        self.assertIn("ConfigMap", proc.stderr)

    def test_empty_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = run(tmp)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no YAML files", proc.stderr)


if __name__ == "__main__":
    unittest.main()
