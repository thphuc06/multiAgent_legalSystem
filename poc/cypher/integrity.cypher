MATCH (n)
RETURN labels(n) AS labels, count(*) AS count
ORDER BY labels;

MATCH ()-[r]->()
RETURN type(r) AS type, count(*) AS count
ORDER BY type;

SHOW CONSTRAINTS YIELD * RETURN *;
SHOW VECTOR INDEXES YIELD * RETURN *;
