#!/usr/bin/env python3
"""Data backend for the widget.

Contract (keep it this way, the QML side depends on it):
  * standard library only — no pip packages;
  * print exactly ONE JSON object to stdout and exit;
  * on failure, write a human message to stderr and exit non-zero;
  * return raw data (numbers, ISO dates, ids). Never return colors, fonts,
    sizes or pre-formatted numbers: the QML side formats with the system
    theme and locale (Kirigami.Theme, Qt.locale()).
"""
import json
import os
import sys


def collect() -> dict:
    load1, load5, load15 = os.getloadavg()
    with open("/proc/uptime", encoding="ascii") as fh:
        uptime_seconds = float(fh.read().split()[0])
    return {
        "load": [load1, load5, load15],
        "cpus": os.cpu_count() or 1,
        "uptimeSeconds": uptime_seconds,
    }


def main() -> int:
    try:
        json.dump(collect(), sys.stdout)
    except Exception as exc:  # report, never crash silently
        print(f"backend error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
