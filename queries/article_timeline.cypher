MATCH (art:Partizione {id: $article})-[:CONTIENE*0..]->(p:Partizione)
      -[:HA_INTERVALLO]->(i:Intervallo)
MATCH (act:Atto {id: art.atto})
RETURN p.id AS partition, p.tipo AS kind, p.num AS num,
  toString(i.dal) AS dal, toString(i.al) AS al, i.stato AS state,
  i.flag AS flags, toString(act.osservato_fino_al) AS observed_until
ORDER BY partition, dal
