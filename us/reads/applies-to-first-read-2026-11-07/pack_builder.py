"""Read penalty text and cited regulations. Write the excerpts and questions for the model."""


from us.build.resources import connect
import json, os, sys
import duckdb

OUT = sys.argv[1]
ONLY = set(sys.argv[2:])
PACK_CHARS = int(os.environ.get("PACK_CHARS", 60000))
c = connect(os.environ['RULES_DB'], read_only=True)
need = {n for (n,) in c.sql("select distinct node from facts where field in ('penalty_tier.reaches_regulations', "
                            "'penalty_tier.reaches_instruments')").fetchall()}
tiers = {}
for nid, label, act, parent in c.sql("select id, label, text, parent from nodes where kind='penalty_tier'").fetchall():
    if nid in need:
        tiers[nid] = {"tier_id": nid, "cite": label, "act_quote": act, "statute": parent}
for node, field, value in c.sql("select node, field, value from facts where field in ('penalty_tier.reaches_regulations', "
                                "'penalty_tier.reaches_instruments', 'penalty_tier.max_term')").fetchall():
    if node in tiers:
        f = field.split(".", 1)[1]
        tiers[node][f] = json.loads(value) if value[:1] in "[{" else value
by_st = {}
for t in tiers.values():
    by_st.setdefault(t["statute"], []).append(t)
labels = dict(c.sql("select id, label from nodes where kind='statute'").fetchall())
os.makedirs(os.path.join(OUT, "packs"), exist_ok=True)
packs, cur, size = [], [], 0
for st in sorted(by_st):
    cite = labels.get(st, st)
    if ONLY and cite not in ONLY:
        continue
    text = c.sql("select text from nodes where id=?", params=[st]).fetchone()[0] or ""
    item = {"statute": cite, "statute_text": text, "tiers": sorted(by_st[st], key=lambda x: x["tier_id"])}
    if cur and size + len(text) > PACK_CHARS:
        packs.append(cur); cur, size = [], 0
    cur.append(item); size += len(text)
if cur:
    packs.append(cur)
for i, p in enumerate(packs, 1):
    stem = f"applies_{i:04d}"
    json.dump({"statute": stem, "statutes": p}, open(os.path.join(OUT, "packs", stem + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
print(json.dumps({"tiers": sum(len(x["tiers"]) for p in packs for x in p), "statutes": sum(len(p) for p in packs),
                  "packs": len(packs), "chars": sum(len(json.dumps(p, ensure_ascii=False)) for p in packs)}))
