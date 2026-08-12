from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POC_SRC = PROJECT_ROOT / "poc" / "src"
if str(POC_SRC) not in sys.path:
    sys.path.insert(0, str(POC_SRC))

from legal_poc.io_utils import write_json  # noqa: E402
from legal_poc.phase15_demo_health import run_demo_health  # noqa: E402


def _load_env_files() -> None:
    for env_path in (PROJECT_ROOT / ".env", PROJECT_ROOT / "poc" / "neo4j" / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip():
                os.environ.setdefault(key.strip(), value.strip())


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Non-mutating health check for the active Phase-15.5 demo."
    )
    parser.add_argument("--skip-neo4j", action="store_true")
    parser.add_argument(
        "--mode",
        choices=("demo", "regression"),
        default="demo",
        help="demo performs strict live-runtime preflight; regression is offline/import-only",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    _load_env_files()
    report = run_demo_health(mode=args.mode, skip_neo4j=args.skip_neo4j)
    payload = report.model_dump(mode="json")
    if args.output:
        write_json(args.output, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report.status in {"READY", "DEGRADED"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
