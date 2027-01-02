#!/usr/bin/env python3
"""Reject alert rules whose channel is not exactly business or infra.

Omitting channel is allowed. Recording rules are skipped. The allowed values
are alert-webhook's two routes; the Go template that lists them is not parsed.

  make rules-channels
"""
import sys
from pathlib import Path

import yaml

ALLOWED = {"business", "infra"}


def main():
    alerts = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "alerts"
    repo = Path(__file__).resolve().parents[2]
    files = []
    if alerts.is_dir():
        files = sorted(
            p for p in alerts.rglob("*") if p.is_file() and p.suffix in {".yaml", ".yml"}
        )
    if not files:
        print(f"no YAML files under {alerts}", file=sys.stderr)
        return 1

    errors = []
    for path in files:
        try:
            where = path.resolve().relative_to(repo).as_posix()
        except ValueError:
            where = path.as_posix()
        saw = False
        for doc in yaml.safe_load_all(path.read_text()):
            if doc is None:
                continue
            if not isinstance(doc, dict) or doc.get("kind") != "PrometheusRule":
                kind = doc.get("kind") if isinstance(doc, dict) else type(doc).__name__
                errors.append(f"{where}: expected a PrometheusRule, got {kind!r}")
                continue
            saw = True
            for group in doc["spec"]["groups"]:
                for rule in group["rules"]:
                    if "alert" not in rule:
                        continue
                    labels = rule.get("labels") or {}
                    if "channel" not in labels:
                        continue
                    value = labels["channel"]
                    if isinstance(value, str) and value in ALLOWED:
                        continue
                    errors.append(
                        f"{where}: alert {rule['alert']}: "
                        f'channel must be "business" or "infra", got {value!r}'
                    )
        if not saw:
            errors.append(f"{where}: no PrometheusRule document")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
