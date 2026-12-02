# CrossCheck — an agent memory that flags stale and contradictory context

**One-line pitch:** a persistent, single-file memory for agents and teams where
recall is a *graph traversal* — so a superseded fact is visible as stale, and two
claims that can't both be true are flagged as conflicting, instead of being
re-surfaced at equal weight like a flat log.

Built on **Relate by Neo4j** (embedded Cypher graph database, `relatedb.ai`).
Runs entirely inside your Python process; the whole memory lives in **one `.rl`
file**. No server, no signup, no network call.

---

## Use case

People *and* agents accumulate context over time: decisions, facts, failed
attempts, handoffs. Finished work is rarely written down, and when you come back
to a topic you re-derive it from raw comments, which all float at the same
weight. The result: a stale claim ("keys must be globally unique") keeps getting
re-trusted long after a newer memory superseded it, and when two sources disagree
nobody can tell which one is current.

**Who benefits:** coding agents that should not repeat a teammate's dead ends,
support/workflow agents that need the *current* truth about a subject, and the
humans auditing what an agent "remembers." The relationships that matter are:
which claim contradicts which, which decision superseded which, and which entity
a memory is about.

## How it uses Relate

- **Mode:** single file (`store/crosscheck.rl`).
- **Why this mode:** the rubric asks judges to *clone it, run it, and see your
  graph without asking anything*. A single-file store is one versionable artifact:
  it is committed to the repo, reopened read-only by the CLI, and inspectable in
  any editor. Relate's in-process engine means there is no server to deploy and
  no API key — it runs in a plain Python venv.
- **What the graph models:**

  ```
  (:Memory {id, kind, summary, detail, source, ts, confidence, status})
      status ∈ active | superseded | refuted
  (:Entity {name})

  (m:Memory)-[:ABOUT]->(e:Entity)
  (a:Memory)-[:CONTRADICTS]->(b:Memory)   # both can't be true at once
  (n:Memory)-[:SUPERSEDES]->(o:Memory)    # o still exists, but stop using it
  (n:Memory)-[:SUPPORTS]->(m:Memory)
  ```

  Uniqueness constraints on `Memory.id` and `Entity.name` are declared in the
  schema (`crosscheck/__init__.py`), so a memory or a topic can never be
  duplicated.

- **Why the graph and not a log:** the three reads the product depends on are
  inherently *topological* — "list active claims that contradict another active
  claim" (`CONFLICT`), "list active memories that still point at a superseded
  one" (`STALE`), and "everything about this entity, newest first." Each is a
  short Cypher `MATCH` over a `CONTRADICTS`/`SUPERSEDES` edge. A flat, append-only
  log forces you to scan every row and re-derive the relationships by hand; the
  graph makes the conflict a first-class object you can query, count, and show.

## Setup and run

```bash
# Python 3.9+ (came up on 3.14; anything modern works)
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Optional CLI on PATH
python -m crosscheck --help

# Reproduce the demo graph from scratch (wipes store/ and reseeds)
python seed_demo.py
```

Refresh your PATH with `relate` if you want the raw Cypher surface too
(`curl -sSfL https://relatedb.ai/install.sh | bash`), but **it is not required** —
the Python package ships the engine.

## Where the data lives

`store/crosscheck.rl` (committed). It was created by `seed_demo.py` and holds a
6-node, 4-edge memory graph:

- `unique-keys` topic: an old decision (`d1`) → superseded by `d2`, a
  `SUPPORTS`-linked fact (`f1`) that `CONTRADICTS` `d1`, and a failed attempt
  (`a1`) born from the old assumption.
- `migration` topic: two *active* facts (`m1`, `m2`) that contradict each other.

## The signature outcome

```bash
python -m crosscheck --db store/crosscheck.rl audit
```

```
CONFLICT  "v2 migration still pending in EU region"  <->  "v2 migration is fully rolled out"
          (oncall-handbook vs deploy-dashboard) — both active, answers disagree
STALE     "Keys must be globally unique across all collections"  [superseded]
          superseded by "Key uniqueness is now scoped per-partition, not global" — naive recall would still re-trust it
```

A flat log cannot tell you either of those things. That is the point.

## CLI reference

```bash
python -m crosscheck --db <store> record "summary" [--kind decision|fact|attempt|handoff] \
    [--detail ...] [--source ...] [--confidence 0..1] [--entity name] \
    [--about CONTRADICTS:id SUPPORTS:id ...]
python -m crosscheck --db <store> supersede <old_id> <new_id>
python -m crosscheck --db <store> recall [--entity name] [--kind ...] [--status ...]
python -m crosscheck --db <store> audit [--entity name]
```

## Project layout

```
crosscheck/__init__.py   # schema, write ops, recall, conflict scan, CLI
crosscheck/__main__.py   # python -m entry point
seed_demo.py             # rebuilds store/crosscheck.rl with the demo graph
store/crosscheck.rl      # the committed persistent Relate store
requirements.txt         # relate-db
```

## License

MIT.
