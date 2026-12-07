"""Read U.S. Code provisions for civil penalties. Write the excerpts and questions for the model."""


from us.build.resources import connect
import csv, duckdb, hashlib, json, os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import statute_text as ST
import civil_text as CT

rules, popdir, mini_dir, out = sys.argv[1:5]
A, B = float(os.environ.get("FIT_A", 3235)), float(os.environ.get("FIT_B", 0.2505))
c = connect(rules, read_only=True)

pop = list(csv.DictReader(open(os.path.join(popdir, "population.csv"), encoding="utf-8")))
drop = list(csv.DictReader(open(os.path.join(popdir, "population_dropped.csv"), encoding="utf-8")))
ptr = sorted((r for r in drop if r["pointer_has_violation_words"] == "True"),
             key=lambda r: (-int(r["own_civil_charges"] or 0), r["statute_id"]))
n_civil = sum(1 for r in pop if r["rank_basis"] == "civil charges explained")
order = ([(r["statute_id"], "population", int(r["rank"])) for r in pop[:n_civil]] +
         [(r["statute_id"], "pointer sentence", None) for r in ptr] +
         [(r["statute_id"], "population", int(r["rank"])) for r in pop[n_civil:]])
ids = [s for s, _, _ in order]
mini = {}
for f in os.listdir(mini_dir):
    p = json.load(open(os.path.join(mini_dir, f), encoding="utf-8"))
    t, s = p["statute"].split(" U.S.C. ")
    mini[f"us:usc:{t}:{s}"] = open(os.path.join(mini_dir, f), "rb").read()
ST.load_units(c, set(ids) | set(mini))
tree = {r[0]: r[1:] for r in c.execute("select id, kind, label, parent, attrs from nodes where kind like 'usc_%' and kind <> 'usc_paragraph'").fetchall()}
info = {r[0]: r[1:] for r in c.execute("select id, label, text, parent, attrs from nodes where id in (select unnest(?::varchar[]))",
                                       [sorted(set(ids) | set(mini))]).fetchall()}


def dump(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False).encode("utf-8")


same = {s: dump(CT.build_pack(s, info, tree)) == raw for s, raw in mini.items()}

stem = lambda cite: cite.replace(" U.S.C. ", "_USC_").replace("/", "-").replace(" ", "_")
os.makedirs(os.path.join(out, "packs"), exist_ok=True)
checks, rows = [], []
for i, (sid, origin, rank) in enumerate(order, 1):
    pack = CT.build_pack(sid, info, tree)
    name = f"{i:04d}_{stem(pack['statute'])}.json"
    tmp = os.path.join(out, "packs", name + ".tmp")
    open(tmp, "wb").write(dump(pack)); os.replace(tmp, os.path.join(out, "packs", name))
    ck = CT.check_pack(sid, pack, info[sid][1]); ck.update(order=i, origin=origin, population_rank=rank, file=name)
    checks.append(ck)
    n = len(json.dumps(pack, ensure_ascii=False))
    rows.append({"order": i, "file": name, "statute": pack["statute"], "origin": origin, "population_rank": rank or "",
                 "chunk": f"chunk_{(i - 1) // 40:02d}", "pack_chars": n, "est_tokens": round(A + B * n)})
with open(os.path.join(out, "order.csv.tmp"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
os.replace(os.path.join(out, "order.csv.tmp"), os.path.join(out, "order.csv"))
per_chunk = collections.OrderedDict()
for r in rows:
    per_chunk.setdefault(r["chunk"], [0, 0]); per_chunk[r["chunk"]][0] += 1; per_chunk[r["chunk"]][1] += r["est_tokens"]
summary = {"packs": len(rows), "population": len(pop), "pointer_sentence_sections": [r["cite"] for r in ptr],
           "pointers_inserted_after_order": n_civil,
           "mini_test_packs_identical": f"{sum(same.values())} of {len(same)}", "mini_test_packs_differing": [k for k, v in same.items() if not v],
           "packs_with_missing_units": [x["statute"] for x in checks if x["units_missing"]],
           "packs_with_missing_plain_lines": [x["statute"] for x in checks if x["plain_lines_missing"]],
           "excerpt_packs": [x["statute"] for x in checks if "excerpt" in x["text_shown"]],
           "cut_at_size_limit": [x["statute"] for x in checks if "cut at the size limit" in x["text_shown"]],
           "empty_packs": [x["statute"] for x in checks if not x["chars_pack"]],
           "token_fit": f"tokens = {A:.0f} + {B:.4f} x pack characters (json)",
           "est_tokens_total": sum(r["est_tokens"] for r in rows),
           "est_tokens_by_chunk": {k: {"packs": v[0], "est_tokens": v[1]} for k, v in per_chunk.items()},
           "checks": checks}
with open(os.path.join(out, "pack_check.json.tmp"), "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=1, ensure_ascii=False)
os.replace(os.path.join(out, "pack_check.json.tmp"), os.path.join(out, "pack_check.json"))
print(json.dumps({k: v for k, v in summary.items() if k not in ("checks", "est_tokens_by_chunk")}, indent=1, ensure_ascii=False))
print({k: v["est_tokens"] for k, v in summary["est_tokens_by_chunk"].items()})
