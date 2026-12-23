"""Sandbox entrypoint for Northstar Equities (predicted-stocks-week-01).

The make.fun grading sandbox runs this file with no network access. Its only
job is to copy the bind receipt, PREDICTED.json, from /bot to /output so the
scorer can read the signed performance window from predicted.gg directly.
The live trading bot (bot.py) runs on our own infrastructure, never here.
"""

import shutil
from pathlib import Path


def main() -> int:
    source = Path("/bot/PREDICTED.json")
    destination = Path("/output/PREDICTED.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
