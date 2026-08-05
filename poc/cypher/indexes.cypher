CREATE VECTOR INDEX `${index_name}` IF NOT EXISTS
FOR (n:`${node_label}`) ON (n.`${embedding_property}`)
OPTIONS {indexConfig: {
  `vector.dimensions`: $dimension,
  `vector.similarity_function`: $similarity,
  `vector.quantization.enabled`: $quantization_enabled,
  `vector.hnsw.m`: $hnsw_m,
  `vector.hnsw.ef_construction`: $hnsw_ef_construction
}};
