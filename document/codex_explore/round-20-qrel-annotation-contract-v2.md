# Round 20 synthetic qrel annotation contract — execution v2

This contract supersedes annotation contract v1 before any assessor row existed.
The v1 freeze manifest remains in the private directory for audit.

## Reason for the execution amendment

The first assessor-A request under v1 supplied approximately 60,000 candidate
characters at a 32K context. Qwen3 8B runs split across CPU/GPU on this host and
did not return before the preregistered 300-second client timeout. The process
stopped with zero assessor rows, so no legal label, positive candidate or score
was observed.

V2 changes only evidence transport:

- every candidate still appears exactly once to each assessor;
- full text is used when it fits; otherwise deterministic query-overlap sentence
  extraction is used;
- representation is 400–700 characters per candidate with an 18,000-character
  total target per query;
- context is 16,384 tokens and maximum output is 1,024 tokens;
- client timeout is 600 seconds;
- HTTP/transport failures are caught and may retry the identical request hash.

Unchanged: pool hash, model/digest, assessor/adjudicator identities and seeds,
temperature zero, candidate permutations, grade definitions, positive-only
schema, omitted-item grade 0, adjudication rules, temporal/novelty validation,
retrieval candidate and all acceptance gates.

This remains a POC annotation limitation: long provisions are represented by a
deterministic evidence-focused excerpt. The final report must disclose it.
