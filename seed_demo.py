"""
Seed CrossCheck with a realistic scenario and print the audit.

Scenario: a support/deployment agent that once believed "keys must be unique"
(an old truth), a human later records that a newer schema allows repeated keys
in a partition (superseding the old claim), and two sources actively disagree
about whether the migration has shipped. Naive recall would surface all of
these at equal weight; CrossCheck flags the stale and the conflicted.

Run:  python -m seed_demo  (from this directory, with relate-db installed)
"""
import os

from crosscheck import connect, record, supersede, context_brief, recall

DB = os.path.join(os.path.dirname(__file__), "store", "crosscheck.rl")


def main():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    conn = connect(DB)

    # --- Timestamps (epoch ms), oldest first ---
    t0 = 1_700_000_000_000

    # 1) An old decision that is later overturned.
    d_old = record(
        conn, summary="Keys must be globally unique across all collections",
        detail="Schema v1 enforces a single namespace for all keys.",
        kind="decision", source="lead-engineer", confidence=0.9, entity="unique-keys",
        id="d1", ts=t0,
    )

    # 2) A failed attempt born from that assumption.
    attempt = record(
        conn, summary="Pushed global dedup; rejected on perf grounds",
        detail="Regression test caught O(n^2) scanning on large collections.",
        kind="attempt", source="agent", confidence=0.8, entity="unique-keys",
        id="a1", ts=t0 + 60_000,
    )

    # 3) A fact that contradicts the old decision (two live claims conflict).
    fact_a = record(
        conn, summary="Schema v2 allows repeated keys inside a partition",
        kind="fact", source="migration-runbook", confidence=0.85, entity="unique-keys",
        id="f1", ts=t0 + 120_000,
        about=[("CONTRADICTS", "d1")],
    )

    # 4) The new decision that formally supersedes the old one.
    d_new = record(
        conn, summary="Key uniqueness is now scoped per-partition, not global",
        kind="decision", source="lead-engineer", confidence=0.95, entity="unique-keys",
        id="d2", ts=t0 + 180_000,
        about=[("SUPERSEDES", "d1"), ("SUPPORTS", "f1")],
    )
    supersede(conn, "d1", "d2")

    # 5) An active conflict on a different topic: migration status.
    record(
        conn, summary="v2 migration is fully rolled out", kind="fact",
        source="deploy-dashboard", confidence=0.9, entity="migration", id="m1", ts=t0 + 240_000,
    )
    record(
        conn, summary="v2 migration still pending in EU region", kind="fact",
        source="oncall-handbook", confidence=0.7, entity="migration", id="m2", ts=t0 + 300_000,
        about=[("CONTRADICTS", "m1")],
    )

    # --- Output ---
    print("=== RECALL (entity: unique-keys, ALL statuses, newest first) ===")
    for m in recall(conn, entity="unique-keys", status=None):
        print(f"[{m['status']:9}] {m['kind']:8} conf={m['confidence']:.2f}  {m['summary']}")

    print("\n=== AUDIT (the signature outcome) ===")
    brief = context_brief(conn)
    print(f"total memories: {len(brief['memories'])}")
    for c in brief["conflicts"]:
        print(f"\nCONFLICT  \"{c['a']['summary']}\"   <->   \"{c['b']['summary']}\"")
        print(f"          ({c['a']['source']} vs {c['b']['source']}) — both active, "
              f"answers disagree")
    for s in brief["stale"]:
        print(f"\nSTALE     \"{s['old']['summary']}\"  [{s['old']['status']}]")
        print(f"          superseded by \"{s['replacement']['summary']}\" — naive "
              f"recall would still re-trust it")

    print("\n=== remember() top-level (newest first) ===")
    for m in recall(conn, limit=5):
        print(f"[{m['status']}] {m['summary']}")

    conn.close()
    print("\nstore written to", DB)


if __name__ == "__main__":
    main()
