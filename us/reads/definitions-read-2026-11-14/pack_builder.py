"""Read statutory sections and defined terms. Write the excerpts and questions for the model."""


from us.build.resources import connect
import duckdb, json, csv, random, os, re, sys, glob, collections
J = os.environ['DEFINITION_READ_WORK']
mode, W = sys.argv[1], sys.argv[2]
c = connect(os.environ['RULES_DB'], read_only=True)
rows = {r["def_id"]: r for r in json.load(open(f"{J}/out/candidates_definitions.json"))}
links = collections.defaultdict(list)
for l in csv.DictReader(open(f"{J}/out/candidate_links.csv", encoding="utf-8")):
    links[l["def_id"]].append(l)
prim = sorted(d for d, r in rows.items() if not r["generic"] and not r["broad_only"])


def label(addr, cite):
    return addr[len(cite):] if addr and addr.startswith(cite) else (addr or "")


def item(d):
    r = rows[d]; s = r["def_statute"]
    full, a = c.execute("select text, attrs from nodes where id=?", [s]).fetchone()
    full = full or ""; a = json.loads(a or "{}"); cite = a.get("cite", s)
    ps = c.execute("select id, address, text from nodes where kind='usc_paragraph' and id like ?", [s + "#%"]).fetchall()
    pos = lambda x: (full.find((x[2] or "")[:60]) if x[2] else -1)
    ps = sorted(ps, key=lambda x: (pos(x) if pos(x) >= 0 else 10**9, x[0]))
    pid = r["def_paragraph"]
    lines = (["[lead] " + a["lead_text"]] if pid == s and a.get("lead_text") else [])
    lines += [f"[{label(addr, cite)}] {t}" for i, addr, t in ps if t and (pid == s or i == pid or i.startswith(pid + "."))]
    if not ps:
        lines = ["[section text] " + full]
    anc, p = [], pid
    while "#" in p and "." in p.split("#")[1]:
        p = p.rsplit(".", 1)[0]
        t = next((x for x in ps if x[0] == p), None)
        if t and t[2]: anc.insert(0, f"[{label(t[1], cite)}] {t[2]}")
    uses, seen = [], set()
    for l in links[d]:
        key = (l["using_paragraph"], l["tier_id"].split("!")[0])
        if "broad" in l["how"] or key in seen:
            continue
        seen.add(key)
        tq = c.execute("select cite, act_quote from penalty_tiers where tier_id=?", [l["tier_id"]]).fetchone()
        ut = c.execute("select address, text from nodes where id=?", [l["using_paragraph"] or l["using_statute"]]).fetchone()
        uc = c.execute("select attrs->>'cite', attrs->>'lead_text' from nodes where id=?", [l["using_statute"]]).fetchone()
        uses.append(dict(punishing_tier=tq[0] if tq else l["tier_id"], tier_punishes=(tq[1] or "")[:300] if tq else "",
                         prohibition_section=uc[0], prohibition_lead=uc[1] or "",
                         prohibition_paragraph=(ut[0] or uc[0]) if ut else uc[0], prohibition_text=(ut[1] or "")[:1500] if ut else ""))
        if len(uses) == 3:
            break
    return dict(def_id=d, term=r["term"], defining_section=cite, heading=a.get("heading", ""),
                definition_paragraph=label(next((x[1] for x in ps if x[0] == pid), cite), cite) or "(whole section)",
                lead_and_ancestors=anc, definition_text="\n".join(lines), prohibitions_using_the_term=uses)


if mode == "round2":
    seed, r1 = int(sys.argv[3]), sys.argv[4]
    done = {(p["term"].lower(), p["defining_section"], p["definition_paragraph"]) for p in
            (json.load(open(f, encoding="utf-8")) for f in glob.glob(os.path.join(r1, "*.json")))}
    FIXED = [("us:usc:39:3001", "nonmailable"), ("us:usc:21:361", "adulterated"), ("us:usc:21:387c", "misbranded"),
             ("us:usc:18:921#a.20", "crime punishable"), ("us:usc:8:1101#a.3", "alien"),
             ("us:usc:21:802#32", "controlled substance analogue"), ("us:usc:42:6903#5", "hazardous waste"),
             ("us:usc:16:1532#6", "endangered species"), ("us:usc:7:136#q", "misbranded"), ("us:usc:15:2052", "banned hazardous")]
    fixed = []
    for p, t in FIXED:
        m = [d for d in prim if (rows[d]["def_paragraph"] == p or rows[d]["def_paragraph"].startswith(p + ".")) and t in rows[d]["term"].lower()]
        print("fixed", p, t, m[:3]); fixed += m[:1]
    if os.environ.get("POINTER"):
        fixed = []
        for f in sys.argv[5:]:
            for pk in glob.glob(os.path.join(f, "*.json")):
                for it in json.load(open(pk, encoding="utf-8")).get("definitions", []):
                    done.add((it["term"].lower(), it["defining_section"], it["definition_paragraph"]))
    items0 = {d: item(d) for d in fixed}
    pool = [d for d in prim if d not in fixed]
    random.seed(seed); random.shuffle(pool)
    ids = list(fixed)
    npt = int(os.environ.get("POINTER", "0"))
    flagged = [d for d in pool if rows[d]["n_cond_reg"] or rows[d]["n_cond_std"]]
    for want, src in ((npt, flagged), (30, pool)):
        for d in src:
            if len(ids) >= want: break
            if d in ids: continue
            it = item(d)
            if (it["term"].lower(), it["defining_section"], it["definition_paragraph"]) in done: continue
            if src is flagged and len(it["definition_text"]) > 8000: continue
            items0[d] = it; ids.append(d)
    items = [items0[d] for d in ids]
else:
    items = [item(d) for d in prim]

os.makedirs(f"{W}/packs", exist_ok=True); os.makedirs(f"{W}/out", exist_ok=True)
size = lambda it: len(it["definition_text"]) + sum(len(u["prohibition_text"]) for u in it["prohibitions_using_the_term"])
items.sort(key=lambda it: (it["defining_section"], it["def_id"]))
packs, cur = [], []
for it in items:
    if len(it["definition_text"]) > 6000:
        packs.append([it]); continue
    if cur and (len(cur) == 8 or sum(map(size, cur)) + size(it) > 16000):
        packs.append(cur); cur = []
    cur.append(it)
if cur: packs.append(cur)
for n, p in enumerate(packs, 1):
    json.dump(dict(statute=f"B{n:04d}", definitions=p), open(f"{W}/packs/B{n:04d}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({it["def_id"]: f"B{n:04d}" for n, p in enumerate(packs, 1) for it in p}, open(f"{W}/out/def_to_pack.json", "w"), indent=0)
print("definitions", len(items), "packs", len(packs), "chars", sum(map(size, items)))
if mode == "round2":
    POINT = re.compile(r"regulation|standard|prescribe|\blist|designat|schedule|\border|compendium|pharmacop|formulary|\brules?\b|guidance|good manufacturing|promulgat|requirement|index", re.I)
    ws = []
    for it in items:
        ws.append(dict(def_id=it["def_id"], term=it["term"], section=it["defining_section"], par=it["definition_paragraph"],
                       anc=[a[:200] for a in it["lead_and_ancestors"]], n_chars=len(it["definition_text"]),
                       head=it["definition_text"][:500],
                       uses=[(u["punishing_tier"], u["tier_punishes"][:150], u["prohibition_paragraph"], u["prohibition_text"][:250]) for u in it["prohibitions_using_the_term"]],
                       pointers=[ln[:400] for ln in it["definition_text"].split("\n") if POINT.search(ln)]))
    json.dump(ws, open(f"{W}/out/key_worksheet.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
