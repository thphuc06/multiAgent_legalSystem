"""Acquire pinned source files and produce the immutable dataset profile."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.environment import load_source_config, run_environment_smoke  # noqa: E402
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.profile import profile_datasets  # noqa: E402
from legal_poc.sources import acquire_sources, verify_local_sources  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--online-acquire",
        action="store_true",
        help="Inventory and download the exact pinned allowlist before profiling.",
    )
    mode.add_argument(
        "--offline",
        action="store_true",
        help="Forbid acquisition; verify and profile the existing local snapshot.",
    )
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Write reports but do not fail the command on profile mismatch.",
    )
    args = parser.parse_args()
    try:
        run_environment_smoke()
        config = load_source_config()
        manifest = (
            acquire_sources(config)
            if args.online_acquire
            else verify_local_sources(config)
        )
        report = profile_datasets(config, raise_on_failure=not args.no_fail)
    except PocError as error:
        print(f"PROFILE_FAIL: {error}", file=sys.stderr)
        return 2
    summary = {
        "source_status": manifest["status"],
        "profile_status": report["status"],
        "vbpl_fingerprint": report["vbpl"]["fingerprint"],
        "uts_fingerprint": report["uts_vlc"]["fingerprint"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
