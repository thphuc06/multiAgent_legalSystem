CALL db.index.vector.queryNodes($index_name, $candidate_k, $embedding)
YIELD node AS pb, score
WHERE $domain IN coalesce(pb.domain_labels, [])
  AND (
    ($as_of_date IS NULL AND NOT pb.temporal_status IN $undated_excluded_statuses)
    OR
    ($as_of_date IS NOT NULL
      AND pb.temporal_status = $dated_required_status
      AND pb.hieu_luc_tu IS NOT NULL
      AND pb.hieu_luc_tu <= $as_of_date
      AND (pb.hieu_luc_den IS NULL OR $as_of_date < pb.hieu_luc_den))
  )
MATCH (owner)-[:CO_PHIEN_BAN]->(pb)
OPTIONAL MATCH (owner:Khoan)-[:THUOC]->(article:Dieu)
WITH pb, owner, score,
  CASE WHEN owner:Dieu THEN owner ELSE article END AS dieu
WHERE dieu IS NOT NULL
RETURN dieu.id AS dieu_id, owner.id AS owner_id, pb.id AS version_id,
       pb.source_doc_name AS source_doc_name, score
ORDER BY score DESC, dieu_id, version_id;
