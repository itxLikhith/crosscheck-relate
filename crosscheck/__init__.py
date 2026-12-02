"""
CrossCheck — a persistent agent memory that flags stale and contradictory context.

Built on Relate by Neo4j (embedded Cypher graph database, relatedb.ai).
Runs entirely inside your process; the graph lives in one `.rl` file.

Core idea
---------
Agents (and people) accumulate context over time: decisions, facts, failed
attempts, handoffs. Flat logs re-surface everything at equal weight, so an
agent re-trusts the stale "key must be unique" claim long after a newer memory
superseded it. CrossCheck models memories as *nodes* connected by typed
*relationships* (CONTRADICTS, SUPERSEDES, SUPPORTS), so answering "what do I
believe right now?" is a graph traversal — and conflicts are visible, not
buried in a text log.

Graph model
-----------
(:Memory {
    id, kind: decision|fact|attempt|handoff,
    summary, detail, source, ts, confidence,
    status: active|superseded|refuted
})-[:ABOUT]->(:Entity {name})
(:Memory)-[:CONTRADICTS]->(:Memory)
(:Memory)-[:SUPERSEDES]->(:Memory)
(:Memory)-[:SUPPORTS]->(:Memory)
"""

from __future__ import annotations

import os
import time
import uuid

import relate

KINDS = {"decision", "fact", "attempt", "handoff"}
STATUSES = {"active", "superseded", "refuted"}
REL_TYPES = {"CONTRADICTS", "SUPERSEDES", "SUPPORTS"}

# --------------------------------------------------------------------------- #
# Schema + store helpers
# --------------------------------------------------------------------------- #

SCHEMA = [
    "CREATE CONSTRAINT memory_id IF NOT EXISTS FOR (m:Memory) REQUIRE m.id IS UNIQUE;",
    "CREATE CONSTRAINT entity_name IF NOT EXISTS FOR (e:Entity) REQUIRE e.name IS UNIQUE;",
]


def connect(db_path):
    """Open a Relate store (single file), creating the schema on first use."""
    conn = relate.connect(db_path)
    for stmt in SCHEMA:
        conn.execute(stmt)
    conn.commit()
    return conn


# --------------------------------------------------------------------------- #
# Write side
# --------------------------------------------------------------------------- #

def _merge_entity(conn, name):
    if name:
        conn.execute("MERGE (e:Entity {name: $name})", {"name": name})


def record(conn, *, summary, detail="", source="unknown", kind="fact",
           confidence=0.7, entity=None, about=None, id=None, ts=None):
    """
    Record a memory and link it to prior memories it contradicts or supports.

    If `about` is given, it may be either an Entity name (string) or a list of
    (relationship_type, memory_id) tuples used to connect to existing memories.
    Returns the new memory's id.
    """
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {sorted(KINDS)}")
    if not (0 <= confidence <= 1):
        raise ValueError("confidence must be in [0,1]")
    mid = id or _new_id()
    ts = ts if ts is not None else int(time.time() * 1000)
    status = "active"

    conn.execute(
        """
        CREATE (m:Memory {
            id: $id, kind: $kind, summary: $summary, detail: $detail,
            source: $source, ts: $ts, confidence: $confidence, status: $status
        })
        """,
        {"id": mid, "kind": kind, "summary": summary, "detail": detail,
         "source": source, "ts": ts, "confidence": confidence, "status": status},
    )

    if entity:
        conn.execute(
            "MATCH (m:Memory {id: $id}) MERGE (e:Entity {name: $name}) "
            "MERGE (m)-[:ABOUT]->(e)",
            {"id": mid, "name": entity},
        )

    if about:
        for rel, target_id in about:
            rel = rel.upper()
            if rel not in REL_TYPES:
                raise ValueError(f"unsupported relationship {rel}")
            conn.execute(
                f"MATCH (m:Memory {{id: $id}}) MATCH (t:Memory {{id: $tid}}) "
                f"MERGE (m)-[:{rel}]->(t)",
                {"id": mid, "tid": target_id},
            )

    conn.commit()
    return mid


def supersede(conn, old_id, new_id):
    """Mark `old_id` superseded and point it at `new_id`."""
    conn.execute(
        "MATCH (old:Memory {id: $old}) MATCH (new:Memory {id: $new}) "
        "SET old.status = 'superseded' MERGE (new)-[:SUPERSEDES]->(old)",
        {"old": old_id, "new": new_id},
    )
    conn.commit()


def _new_id():
    return uuid.uuid4().hex[:12]


# --------------------------------------------------------------------------- #
# Read side
# --------------------------------------------------------------------------- #

def _row_to_memory(row):
    return {
        "id": row["id"], "kind": row["kind"], "summary": row["summary"],
        "source": row["source"], "ts": row["ts"], "confidence": row["confidence"],
        "status": row["status"],
    }


def recall(conn, *, entity=None, kind=None, status="active", limit=50):
    """Return memories, newest-first, optionally filtered by entity/kind/status."""
    match_parts = ["(m:Memory)"]
    where, params = [], {}
    if entity:
        match_parts.append("-[:ABOUT]->(e:Entity {name: $entity}) ")
        params["entity"] = entity
    if kind:
        where.append("m.kind = $kind")
        params["kind"] = kind
    if status:
        where.append("m.status = $status")
        params["status"] = status
    pattern = "MATCH " + "".join(match_parts).strip()
    if where:
        pattern += " WHERE " + " AND ".join(where)
    topic_expr = "e.name AS topic" if entity else "NULL AS topic"
    query = f"{pattern} RETURN m, {topic_expr} ORDER BY m.ts DESC LIMIT $limit"
    cur = conn.execute(query, {**params, "limit": limit})
    out = []
    for row in cur:
        m = _row_to_memory(row["m"])
        m["topic"] = row["topic"]
        out.append(m)
    return out


def conflict_scan(conn):
    """
    The signature outcome: return every active claim that is *contradicted by
    another active claim* (CONFLICT) or has been superseded/refuted but would
    still be surfaced by a naive recall (STALE).
    """
    conflicts = []
    for row in conn.execute(
        """
        MATCH (a:Memory {status:'active'})-[:CONTRADICTS]->(b:Memory {status:'active'})
        RETURN a.id AS aid, a.summary AS a_summary, a.source AS a_source,
               b.id AS bid, b.summary AS b_summary, b.source AS b_source
        ORDER BY a.ts
        """
    ):
        conflicts.append({
            "type": "CONFLICT",
            "a": {"id": row["aid"], "summary": row["a_summary"], "source": row["a_source"]},
            "b": {"id": row["bid"], "summary": row["b_summary"], "source": row["b_source"]},
        })

    stale = []
    for row in conn.execute(
        """
        MATCH (n:Memory {status:'active'})-[:SUPERSEDES]->(old:Memory)
        RETURN old.id AS oid, old.summary AS summary, old.status AS status,
               n.id AS nid, n.summary AS n_summary
        """
    ):
        stale.append({
            "type": "STALE",
            "old": {"id": row["oid"], "summary": row["summary"], "status": row["status"]},
            "replacement": {"id": row["nid"], "summary": row["n_summary"]},
        })

    return {"conflicts": conflicts, "stale": stale}


def context_brief(conn, *, entity=None):
    """A human/agent-facing summary of what to trust right now."""
    memories = recall(conn, entity=entity, status=None, limit=200)
    scan = conflict_scan(conn)
    return {"memories": memories, **scan}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def graph_dump(conn):
    """Export the full graph as {nodes, edges} for visualization / README."""
    nodes, edges = [], []
    for row in conn.execute(
        "MATCH (m:Memory)-[:ABOUT]->(e:Entity) RETURN m, e.name AS topic"
    ):
        m = row["m"]
        nodes.append({"id": f"m:{m['id']}", "label": m["summary"],
                      "kind": m["kind"], "status": m["status"],
                      "source": m["source"], "ts": m["ts"], "topic": row["topic"]})
    for row in conn.execute(
        "MATCH (a:Memory)-[r]->(b:Memory) "
        "RETURN a.id AS src, b.id AS dst, type(r) AS rel"
    ):
        edges.append({"source": f"m:{row['src']}", "target": f"m:{row['dst']}",
                      "rel": row["rel"]})
    return {"nodes": nodes, "edges": edges}


def main(argv=None):
    import argparse

    p = argparse.ArgumentParser(prog="crosscheck", description=__doc__)
    p.add_argument("--db", default=os.environ.get("CROSSCHECK_DB", "crosscheck.rl"))
    sub = p.add_subparsers(dest="cmd", required=True)

    rec = sub.add_parser("record")
    rec.add_argument("summary")
    rec.add_argument("--kind", default="fact", choices=sorted(KINDS))
    rec.add_argument("--detail", default="")
    rec.add_argument("--source", default="unknown")
    rec.add_argument("--confidence", type=float, default=0.7)
    rec.add_argument("--entity", default=None)
    rec.add_argument("--about", nargs="*", default=None,
                     help="REL:memory_id pairs, e.g. CONTRADICTS:abc123")

    sc = sub.add_parser("supersede")
    sc.add_argument("old_id")
    sc.add_argument("new_id")

    rk = sub.add_parser("recall")
    rk.add_argument("--entity", default=None)
    rk.add_argument("--kind", default=None)
    rk.add_argument("--status", default=None)

    au = sub.add_parser("audit")
    au.add_argument("--entity", default=None)

    args = p.parse_args(argv)
    conn = connect(args.db)

    if args.cmd == "record":
        about = None
        if args.about:
            about = []
            it = iter(args.about)
            for rel in it:
                about.append((rel, next(it)))
        mid = record(conn, summary=args.summary, detail=args.detail,
                     kind=args.kind, source=args.source, confidence=args.confidence,
                     entity=args.entity, about=about)
        print(mid)
    elif args.cmd == "supersede":
        supersede(conn, args.old_id, args.new_id)
        print("superseded", args.old_id, "by", args.new_id)
    elif args.cmd == "recall":
        for m in recall(conn, entity=args.entity, kind=args.kind, status=args.status):
            print(f"[{m['status']:9}] {m['kind']:8} {m['confidence']:.1f}  "
                  f"{m['summary']}  <{m['source']}>")
    elif args.cmd == "audit":
        brief = context_brief(conn, entity=args.entity)
        print(f"memories: {len(brief['memories'])}")
        for c in brief["conflicts"]:
            print(f"CONFLICT: \"{c['a']['summary']}\" <-> \"{c['b']['summary']}\" "
                  f"(from {c['a']['source']} vs {c['b']['source']})")
        for s in brief["stale"]:
            print(f"STALE: \"{s['old']['summary']}\" is {s['old']['status']} — "
                  f"superseded by \"{s['replacement']['summary']}\"")
        if not brief["conflicts"] and not brief["stale"]:
            print("no conflicts or stale memories detected")
    conn.close()


if __name__ == "__main__":
    main()
