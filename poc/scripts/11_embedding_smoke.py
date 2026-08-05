"""Acquire and verify the pinned Phase 5 embedding model."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.embedding import (  # noqa: E402
    acquire_model_snapshot,
    assert_direct_encode_safe,
    create_token_boundary_fixture,
    inspect_runtime,
    load_embedding_model,
    load_phase5_inputs,
    validate_token_boundary_fixture,
    write_strict_json,
)
from legal_poc.environment import (  # noqa: E402
    load_domain_taxonomy,
    load_embedding_config,
    load_retrieval_gold,
)
from legal_poc.errors import EmbeddingBuildError, PocError  # noqa: E402
from legal_poc.io_utils import sha256_file, utc_now_iso  # noqa: E402
from legal_poc.paths import (  # noqa: E402
    MANIFEST_DIR,
    REPORT_DIR,
    TOKEN_BOUNDARY_GOLD_PATH,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", choices=("baseline", "latest"), required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument(
        "--online-acquire",
        action="store_true",
        help="Resolve and download the exact pinned revision before the offline probe.",
    )
    parser.add_argument("--write-token-fixture", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if args.overwrite and not args.write_token_fixture:
        parser.error("--overwrite requires --write-token-fixture")

    try:
        config = load_embedding_config()
        runtime = inspect_runtime(config, args.runtime)
        acquisition = acquire_model_snapshot(config, online=args.online_acquire)
        phase = load_phase5_inputs(
            config,
            load_domain_taxonomy(),
            load_retrieval_gold(),
        )
        model, contract = load_embedding_model(config, device=args.device)
        if args.write_token_fixture:
            if TOKEN_BOUNDARY_GOLD_PATH.exists() and not args.overwrite:
                raise EmbeddingBuildError(
                    "Tokenizer boundary fixture exists; pass --overwrite explicitly"
                )
            fixture = create_token_boundary_fixture(model.tokenizer, config)
            write_strict_json(TOKEN_BOUNDARY_GOLD_PATH, fixture)
        elif not TOKEN_BOUNDARY_GOLD_PATH.exists():
            raise EmbeddingBuildError(
                "Tokenizer boundary fixture is missing; create it during acquisition"
            )
        fixture = json.loads(TOKEN_BOUNDARY_GOLD_PATH.read_text(encoding="utf-8"))
        validate_token_boundary_fixture(model.tokenizer, config, fixture)
        boundary = {row["expected_token_count"]: row for row in fixture["fixtures"]}
        assert_direct_encode_safe(model.tokenizer, boundary[512]["text"], config)
        rejected_513 = False
        try:
            assert_direct_encode_safe(model.tokenizer, boundary[513]["text"], config)
        except EmbeddingBuildError:
            rejected_513 = True
        if not rejected_513:
            raise EmbeddingBuildError("The 513-token direct-encode guard did not fail")
        report = {
            "schema_version": "1.0",
            "generated_at": utc_now_iso(),
            "status": "PASS",
            "runtime": runtime,
            "model_contract": contract,
            "model_manifest_sha256": sha256_file(MANIFEST_DIR / "model_manifest.json"),
            "model_file_count": len(acquisition["files"]),
            "offline_probe": True,
            "trust_remote_code": config.model.trust_remote_code,
            "token_boundary_fixture_sha256": sha256_file(TOKEN_BOUNDARY_GOLD_PATH),
            "phase3_hash": phase["phase3_hash"],
            "maximum_claim": "TECHNICAL_PASS",
            "independent_legal_signoff": False,
        }
        write_strict_json(
            REPORT_DIR / f"embedding_smoke_{args.runtime}.json",
            report,
        )
    except (PocError, OSError, ValueError) as error:
        failure = {
            "schema_version": "1.0",
            "generated_at": utc_now_iso(),
            "status": "INCOMPATIBLE" if args.runtime == "latest" else "FAIL",
            "runtime": args.runtime,
            "device": args.device,
            "error": str(error),
            "maximum_claim": "TECHNICAL_PASS",
            "independent_legal_signoff": False,
        }
        write_strict_json(
            REPORT_DIR / f"embedding_smoke_{args.runtime}.json",
            failure,
        )
        print(f"EMBEDDING_SMOKE_FAIL: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
