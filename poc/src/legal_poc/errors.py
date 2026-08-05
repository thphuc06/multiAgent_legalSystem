"""Typed failures used by the local PoC command-line entrypoints."""


class PocError(RuntimeError):
    """Base class for an expected PoC gate failure."""


class EnvironmentGateError(PocError):
    """The local execution environment does not satisfy the locked contract."""


class SourceFingerprintError(PocError):
    """A pinned remote or local source does not match its committed fingerprint."""


class DatasetProfileError(PocError):
    """The dataset schema or aggregate fingerprint does not match the contract."""


class CurationGateError(PocError):
    """Corpus curation cannot safely proceed or be promoted."""


class HierarchyParseError(PocError):
    """The hierarchy input contract or deterministic parse failed."""


class HierarchyValidationError(PocError):
    """The hierarchy graph or evaluation gate failed."""


class RelationBuildError(PocError):
    """Relation mention detection, resolution, or materialization failed."""


class RelationValidationError(PocError):
    """The relation graph or evaluation gate failed."""


class TemporalBuildError(PocError):
    """The Phase 3 source, review, or temporal build contract failed."""


class TemporalValidationError(PocError):
    """The temporal graph or bounded fixture gate failed."""


class DomainTaggingError(PocError):
    """The Phase 4 taxonomy, model, response, or review contract failed."""


class DomainTaggingValidationError(PocError):
    """The Phase 4 evaluation or reproducibility gate failed."""


class EmbeddingBuildError(PocError):
    """The Phase 5 model, text, vector, or build contract failed."""


class EmbeddingValidationError(PocError):
    """The Phase 5 retrieval, parity, reproducibility, or performance gate failed."""


class Neo4jPhaseError(PocError):
    """The Phase 6 environment, import, index, retrieval, or graph gate failed."""


class Neo4jStaleDatabaseError(Neo4jPhaseError):
    """The configured database contains graph identities from another input contract."""


class Neo4jExpansionLimitError(Neo4jPhaseError):
    """A bounded graph traversal exceeded a configured context budget."""


class Phase7Error(PocError):
    """The bounded Phase 7 evidence, generation, or verification contract failed."""


class RetrievalAgentError(PocError):
    """The isolated retrieval-evidence subagent contract or gate failed."""
