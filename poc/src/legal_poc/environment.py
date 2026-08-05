"""Environment inspection and locked preflight gates."""

from __future__ import annotations

import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from legal_poc.errors import EnvironmentGateError
from legal_poc.io_utils import load_yaml, utc_now_iso, write_json
from legal_poc.models import (
    CoreConfig,
    DomainTaggingConfig,
    DomainTaxonomy,
    EmbeddingCandidateConfig,
    EmbeddingComparisonQuerySet,
    EmbeddingConfig,
    FilterConfig,
    HierarchyConfig,
    Neo4jConfig,
    Neo4jGraphFixtureSet,
    RelationAliases,
    RelationConfig,
    RelationContexts,
    RetrievalQuerySet,
    SourceConfig,
    TemporalExpected,
    TemporalRules,
    TemporalSources,
)
from legal_poc.paths import (
    CORE_CONFIG_PATH,
    DATA_CACHE_DIR,
    DOMAIN_TAGGING_PATH,
    DOMAIN_TAXONOMY_PATH,
    EMBEDDING_CANDIDATE_CONFIG_PATH,
    EMBEDDING_COMPARISON_GOLD_PATH,
    EMBEDDING_CONFIG_PATH,
    FILTER_CONFIG_PATH,
    HIERARCHY_CONFIG_PATH,
    NEO4J_CONFIG_PATH,
    NEO4J_GRAPH_GOLD_PATH,
    PROJECT_ROOT,
    RELATION_ALIASES_PATH,
    RELATION_CONFIG_PATH,
    RELATION_CONTEXTS_PATH,
    REPORT_DIR,
    RETRIEVAL_GOLD_PATH,
    SOURCE_CONFIG_PATH,
    TEMPORAL_EXPECTED_PATH,
    TEMPORAL_RULES_PATH,
    TEMPORAL_SOURCES_PATH,
    ensure_output_directories,
)

REQUIRED_PYTHON = (3, 12, 13)
LOCKED_PACKAGES = {
    "datasets": "5.0.0",
    "huggingface-hub": "1.24.0",
    "networkx": "3.6.1",
    "polars": "1.43.0",
    "pyarrow": "25.0.0",
    "pydantic": "2.13.4",
    "PyYAML": "6.0.3",
    "ollama": "0.6.2",
}
if sys.platform == "win32":
    LOCKED_PACKAGES["polars-runtime-compat"] = "1.43.0"


def load_source_config() -> SourceConfig:
    return SourceConfig.model_validate(load_yaml(SOURCE_CONFIG_PATH))


def load_core_config() -> CoreConfig:
    return CoreConfig.model_validate(load_yaml(CORE_CONFIG_PATH))


def load_domain_taxonomy() -> DomainTaxonomy:
    return DomainTaxonomy.model_validate(load_yaml(DOMAIN_TAXONOMY_PATH))


def load_domain_tagging_config() -> DomainTaggingConfig:
    return DomainTaggingConfig.model_validate(load_yaml(DOMAIN_TAGGING_PATH))


def load_embedding_config() -> EmbeddingConfig:
    return EmbeddingConfig.model_validate(load_yaml(EMBEDDING_CONFIG_PATH))


def load_embedding_candidate_config() -> EmbeddingCandidateConfig:
    return EmbeddingCandidateConfig.model_validate(
        load_yaml(EMBEDDING_CANDIDATE_CONFIG_PATH)
    )


def load_embedding_comparison_gold() -> EmbeddingComparisonQuerySet:
    return EmbeddingComparisonQuerySet.model_validate(
        load_yaml(EMBEDDING_COMPARISON_GOLD_PATH)
    )


def load_retrieval_gold() -> RetrievalQuerySet:
    return RetrievalQuerySet.model_validate(load_yaml(RETRIEVAL_GOLD_PATH))


def load_neo4j_config() -> Neo4jConfig:
    return Neo4jConfig.model_validate(load_yaml(NEO4J_CONFIG_PATH))


def load_neo4j_graph_gold() -> Neo4jGraphFixtureSet:
    return Neo4jGraphFixtureSet.model_validate(load_yaml(NEO4J_GRAPH_GOLD_PATH))


def load_filter_config() -> FilterConfig:
    return FilterConfig.model_validate(load_yaml(FILTER_CONFIG_PATH))


def load_hierarchy_config() -> HierarchyConfig:
    return HierarchyConfig.model_validate(load_yaml(HIERARCHY_CONFIG_PATH))


def load_relation_config() -> RelationConfig:
    return RelationConfig.model_validate(load_yaml(RELATION_CONFIG_PATH))


def load_relation_aliases() -> RelationAliases:
    return RelationAliases.model_validate(load_yaml(RELATION_ALIASES_PATH))


def load_relation_contexts() -> RelationContexts:
    return RelationContexts.model_validate(load_yaml(RELATION_CONTEXTS_PATH))


def load_temporal_sources() -> TemporalSources:
    return TemporalSources.model_validate(load_yaml(TEMPORAL_SOURCES_PATH))


def load_temporal_rules() -> TemporalRules:
    return TemporalRules.model_validate(load_yaml(TEMPORAL_RULES_PATH))


def load_temporal_expected() -> TemporalExpected:
    return TemporalExpected.model_validate(load_yaml(TEMPORAL_EXPECTED_PATH))


def run_environment_smoke(*, raise_on_failure: bool = True) -> dict[str, Any]:
    ensure_output_directories()
    errors: list[str] = []
    warnings: list[str] = []

    source_config = load_source_config()
    core_config = load_core_config()
    taxonomy = load_domain_taxonomy()
    tagging_config = load_domain_tagging_config()
    filter_config = load_filter_config()
    hierarchy_config = load_hierarchy_config()
    relation_config = load_relation_config()
    relation_aliases = load_relation_aliases()
    relation_contexts = load_relation_contexts()
    temporal_sources = load_temporal_sources()
    temporal_rules = load_temporal_rules()
    temporal_expected = load_temporal_expected()

    actual_python = tuple(sys.version_info[:3])
    if actual_python != REQUIRED_PYTHON:
        errors.append(
            f"Python must be {'.'.join(map(str, REQUIRED_PYTHON))}; "
            f"found {'.'.join(map(str, actual_python))}"
        )

    package_versions: dict[str, str | None] = {}
    for package, expected in LOCKED_PACKAGES.items():
        try:
            actual = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            actual = None
        package_versions[package] = actual
        if actual != expected:
            errors.append(f"{package} must be {expected}; found {actual or 'not installed'}")

    expected_download_bytes = sum(
        file.size for source in source_config.sources.values() for file in source.files
    )
    disk = shutil.disk_usage(PROJECT_ROOT)
    required_free = max(
        source_config.minimum_free_disk_bytes,
        expected_download_bytes * 2,
    )
    if disk.free < required_free:
        errors.append(
            f"Insufficient free disk: need {required_free} bytes, found {disk.free} bytes"
        )

    if len(core_config.documents) != len({document.key for document in core_config.documents}):
        errors.append("core_documents.yaml contains duplicate keys")
    taxonomy_ids = set(taxonomy.label_ids)
    if set(filter_config.domains) != taxonomy_ids:
        errors.append("filter_rules.yaml domains must exactly match domain_taxonomy.yaml")
    referenced_domain_ids = (
        {domain for document in core_config.documents for domain in document.domains}
        | {document.domain for document in hierarchy_config.gold_documents}
        | {document.domain for document in temporal_rules.support_documents}
    )
    if referenced_domain_ids - taxonomy_ids:
        errors.append(
            "configs reference domains outside taxonomy: "
            f"{sorted(referenced_domain_ids - taxonomy_ids)}"
        )
    if hierarchy_config.expected_document_count != relation_config.expected_document_count:
        errors.append("Phase 1 and Phase 2 expected document counts differ")
    known_doc_names = {document.doc_name for document in hierarchy_config.gold_documents}
    _ = relation_aliases
    context_documents = {
        value
        for row in relation_contexts.contexts
        for value in (row.source_doc_name, row.target_doc_name)
    }
    allowed_overlay = {row.doc_name for row in temporal_rules.support_documents}
    if context_documents - known_doc_names - allowed_overlay:
        errors.append(
            "relation_contexts.yaml contains documents outside base/support contracts: "
            f"{sorted(context_documents - known_doc_names - allowed_overlay)}"
        )
    source_ids = {source.source_id for source in temporal_sources.sources}
    referenced_sources = {
        source_id for row in temporal_rules.coverage for source_id in row.source_ids
    } | {source_id for row in temporal_rules.transitions for source_id in row.source_ids}
    if referenced_sources - source_ids:
        errors.append(
            "temporal_rules.yaml references unknown official sources: "
            f"{sorted(referenced_sources - source_ids)}"
        )
    if len(temporal_expected.fixtures) < temporal_expected.minimum_fixture_count:
        errors.append("temporal_expected.yaml is below its configured minimum")

    git_commit = _command_output(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT)
    git_status = _command_output(["git", "status", "--short"], cwd=PROJECT_ROOT)
    if git_status:
        warnings.append("Working tree is dirty; run manifest records this state")

    tools = {
        "uv": _command_output(["uv", "--version"]),
        "git": _command_output(["git", "--version"]),
        "docker_client": _command_output(["docker", "--version"]),
        "ollama": _command_output(["ollama", "--version"]),
    }
    gpu = _gpu_info()

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "captured_at": utc_now_iso(),
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "warnings": warnings,
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
        },
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "processor": platform.processor(),
        },
        "gpu": gpu,
        "tools": tools,
        "packages": package_versions,
        "disk": {
            "project_drive": str(PROJECT_ROOT.drive),
            "total_bytes": disk.total,
            "free_bytes": disk.free,
            "required_free_bytes": required_free,
            "planned_download_bytes": expected_download_bytes,
        },
        "git": {
            "commit": git_commit,
            "dirty": bool(git_status),
            "status": git_status.splitlines() if git_status else [],
        },
        "config": {
            "sources": sorted(source_config.sources),
            "core_document_count": len(core_config.documents),
            "domains": sorted(filter_config.domains),
            "taxonomy_version": taxonomy.taxonomy_version,
            "domain_tagging_rule_version": tagging_config.rule_version,
            "hierarchy_rule_version": hierarchy_config.rule_version,
            "hierarchy_gold_document_count": len(hierarchy_config.gold_documents),
            "relation_rule_version": relation_config.rule_version,
            "relation_context_rule_version": relation_contexts.rule_version,
            "temporal_rule_version": temporal_rules.rule_version,
            "temporal_fixture_count": len(temporal_expected.fixtures),
            "cache_dir": str(DATA_CACHE_DIR),
        },
    }
    write_json(REPORT_DIR / "environment_smoke.json", report)
    if errors and raise_on_failure:
        raise EnvironmentGateError("; ".join(errors))
    return report


def _gpu_info() -> list[dict[str, str]]:
    output = _command_output(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.total,driver_version",
            "--format=csv,noheader,nounits",
        ]
    )
    if not output:
        return []
    devices = []
    for line in output.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) == 3:
            devices.append(
                {
                    "name": fields[0],
                    "memory_mib": fields[1],
                    "driver_version": fields[2],
                }
            )
    return devices


def _command_output(command: list[str], *, cwd: Path | None = None) -> str:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    return (completed.stdout or completed.stderr).strip()


def print_report(report: dict[str, Any]) -> None:
    print(json.dumps(report, ensure_ascii=False, indent=2))
