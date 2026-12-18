MATCH (art:Partizione {id: $article})-[:CONTIENE*0..]->(p:Partizione)
      -[:HA_INTERVALLO]->(i:Intervallo)
WITH i.dal AS dal, p.atto AS act, count(DISTINCT p) AS parts,
     collect(DISTINCT i.stato) AS states
OPTIONAL MATCH (:Atto {id: act})-[:EVENTO]->(e:Evento)-[:CAUSATO_DA]->(m)
  WHERE dal - duration({days: 90}) <= e.data <= dal AND m.id <> act
WITH dal, parts, states, e, m ORDER BY dal, e.data DESC, m.id
WITH dal, parts, states, collect(m.id)[0] AS amending_act,
     collect(toString(e.data))[0] AS event_date
RETURN toString(dal) AS dal, parts, states, amending_act, event_date
ORDER BY dal
