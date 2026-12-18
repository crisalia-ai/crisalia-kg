MATCH (art:Partizione {id: $article})-[:CONTIENE*0..]->(p:Partizione)
      -[:HA_INTERVALLO]->(i:Intervallo)
WHERE i.dal <= date($d) AND (i.al IS NULL OR i.al >= date($d))
MATCH (act:Atto {id: art.atto})
RETURN p.id AS partition, i.stato AS state,
  CASE WHEN i.stato = 'non_letto'
         OR date($d) > date(coalesce(act.osservato_fino_al, $d))
       THEN 'unknown'
       WHEN i.stato = 'vigente' THEN 'in force'
       ELSE 'not in force' END AS in_force,
  toString(i.dal) AS since, i.testo AS text
ORDER BY partition
