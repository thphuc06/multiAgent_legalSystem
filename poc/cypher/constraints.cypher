// Render one statement per allowlisted label/type; identifiers cannot be Cypher parameters.
CREATE CONSTRAINT `${constraint_name}` IF NOT EXISTS
FOR (n:`${node_label}`) REQUIRE n.id IS UNIQUE;

CREATE CONSTRAINT `${constraint_name}` IF NOT EXISTS
FOR ()-[r:`${relationship_type}`]-() REQUIRE r.id IS UNIQUE;
