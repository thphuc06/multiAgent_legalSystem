"""Canonical project paths for the local PoC phases."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
POC_ROOT = PROJECT_ROOT / "poc"
CONFIG_DIR = POC_ROOT / "config"
DATA_CACHE_DIR = PROJECT_ROOT / "data" / "cache" / "hf"
RAW_POC_DIR = PROJECT_ROOT / "data" / "raw" / "poc"
BUILD_POC_DIR = PROJECT_ROOT / "build" / "poc"
MANIFEST_DIR = BUILD_POC_DIR / "manifests"
REPORT_DIR = BUILD_POC_DIR / "reports"
HIERARCHY_DIR = BUILD_POC_DIR / "hierarchy"
RELATION_DIR = BUILD_POC_DIR / "relations"
TEMPORAL_DIR = BUILD_POC_DIR / "temporal"
TAGGING_DIR = BUILD_POC_DIR / "tagging"
EMBEDDING_DIR = BUILD_POC_DIR / "embedding"
NEO4J_DIR = BUILD_POC_DIR / "neo4j"
RETRIEVAL_DIR = BUILD_POC_DIR / "retrieval"
RETRIEVAL_AGENT_DIR = BUILD_POC_DIR / "phase7_5"
RETRIEVAL_AGENT_REMEDIATION_DIR = BUILD_POC_DIR / "phase7_5_r1"
RETRIEVAL_AGENT_R2_DIR = BUILD_POC_DIR / "phase7_5_r2"
PHASE8_DIR = BUILD_POC_DIR / "phase8"
PHASE8_5_DIR = BUILD_POC_DIR / "phase8_5"
PHASE9_DIR = BUILD_POC_DIR / "phase9"
PHASE10_DIR = BUILD_POC_DIR / "phase10"
PHASE11_DIR = BUILD_POC_DIR / "phase11"
TEMPORAL_SOURCE_CACHE_DIR = DATA_CACHE_DIR / "official-temporal"
OLLAMA_CACHE_DIR = PROJECT_ROOT / "data" / "cache" / "ollama" / "domain-tagging"
EMBEDDING_MODEL_CACHE_ROOT = (
    PROJECT_ROOT / "data" / "cache" / "huggingface" / "model-snapshots"
)
GOLD_DIR = POC_ROOT / "gold"

SOURCE_CONFIG_PATH = CONFIG_DIR / "source_files.yaml"
CORE_CONFIG_PATH = CONFIG_DIR / "core_documents.yaml"
FILTER_CONFIG_PATH = CONFIG_DIR / "filter_rules.yaml"
HIERARCHY_CONFIG_PATH = CONFIG_DIR / "hierarchy_rules.yaml"
RELATION_CONFIG_PATH = CONFIG_DIR / "relation_rules.yaml"
RELATION_ALIASES_PATH = CONFIG_DIR / "relation_aliases.yaml"
RELATION_CONTEXTS_PATH = CONFIG_DIR / "relation_contexts.yaml"
TEMPORAL_SOURCES_PATH = CONFIG_DIR / "temporal_sources.yaml"
TEMPORAL_RULES_PATH = CONFIG_DIR / "temporal_rules.yaml"
TEMPORAL_EXPECTED_PATH = CONFIG_DIR / "temporal_expected.yaml"
DOMAIN_TAXONOMY_PATH = CONFIG_DIR / "domain_taxonomy.yaml"
DOMAIN_TAGGING_PATH = CONFIG_DIR / "domain_tagging.yaml"
EMBEDDING_CONFIG_PATH = CONFIG_DIR / "embedding_text_policy.yaml"
EMBEDDING_CANDIDATE_CONFIG_PATH = CONFIG_DIR / "embedding_candidates.yaml"
NEO4J_CONFIG_PATH = CONFIG_DIR / "neo4j_import.yaml"
HIERARCHY_GOLD_PATH = GOLD_DIR / "hierarchy_gold.jsonl"
HIERARCHY_GOLD_MANIFEST_PATH = GOLD_DIR / "hierarchy_gold_manifest.json"
RELATION_GOLD_PATH = GOLD_DIR / "relations_gold.jsonl"
RELATION_GOLD_MANIFEST_PATH = GOLD_DIR / "relations_gold_manifest.json"
TEMPORAL_GOLD_MANIFEST_PATH = GOLD_DIR / "temporal_expected_manifest.json"
DOMAIN_TAGGING_GOLD_PATH = GOLD_DIR / "domain_tagging_gold.jsonl"
DOMAIN_TAGGING_GOLD_MANIFEST_PATH = GOLD_DIR / "domain_tagging_gold_manifest.json"
RETRIEVAL_GOLD_PATH = GOLD_DIR / "retrieval_queries.yaml"
RETRIEVAL_GOLD_MANIFEST_PATH = GOLD_DIR / "retrieval_queries_manifest.json"
EMBEDDING_COMPARISON_GOLD_PATH = GOLD_DIR / "embedding_model_comparison.yaml"
EMBEDDING_COMPARISON_GOLD_MANIFEST_PATH = (
    GOLD_DIR / "embedding_model_comparison_manifest.json"
)
TOKEN_BOUNDARY_GOLD_PATH = GOLD_DIR / "embedding_token_boundaries.json"
NEO4J_GRAPH_GOLD_PATH = GOLD_DIR / "neo4j_graph_smoke.yaml"
NEO4J_GRAPH_GOLD_MANIFEST_PATH = GOLD_DIR / "neo4j_graph_smoke_manifest.json"


def ensure_output_directories() -> None:
    """Create only generated/gitignored directories."""

    for path in (
        DATA_CACHE_DIR,
        RAW_POC_DIR,
        MANIFEST_DIR,
        REPORT_DIR,
        HIERARCHY_DIR,
        RELATION_DIR,
        TEMPORAL_DIR,
        TAGGING_DIR,
        EMBEDDING_DIR,
        NEO4J_DIR,
        RETRIEVAL_DIR,
        RETRIEVAL_AGENT_DIR,
        RETRIEVAL_AGENT_REMEDIATION_DIR,
        TEMPORAL_SOURCE_CACHE_DIR,
        OLLAMA_CACHE_DIR,
        EMBEDDING_MODEL_CACHE_ROOT,
    ):
        path.mkdir(parents=True, exist_ok=True)
