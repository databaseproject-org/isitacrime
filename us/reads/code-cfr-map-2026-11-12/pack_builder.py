"""Read U.S. Code and CFR headings. Write the excerpts and questions for the model."""


from us.build.resources import connect, required_path
import duckdb, json, os, sys

rules, enf, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
c = connect(rules, read_only=True)
c.execute(f"attach '{enf}' as e (read_only)")
X = c.execute


def up_map(kind, container):

    X(f"""create or replace temp table up_{kind} as with recursive u(m, id, k) as (
          select id, parent, kind from nodes where kind = '{kind}'
          union all select u.m, n.parent, n.kind from u join nodes n on n.id = u.id
          where u.k not in ('{container}', '{kind.split('_')[0]}_title') and n.parent is not null)
        select u.m, u.id, n.kind from u join nodes n on n.id = u.id where n.kind in ('{container}', '{kind.split('_')[0]}_title')""")
    X(f"""create or replace temp table m_{kind} as select m, coalesce(max(case when kind = '{container}' then id end), max(id)) unit
          from up_{kind} group by m""")


up_map('statute', 'usc_chapter')
up_map('cfr_section', 'cfr_chapter')
up_map('cfr_part', 'cfr_chapter')
H = "json_extract_string(n.attrs, '$.heading')"
pos = json.load(open(required_path('RC_POSITIVE_LAW_TITLES'), encoding='utf-8'))


X(f"""create temp table usc_u as
  with sec as (select m.unit, m.m, s.text is not null and length(s.text) > 0 has_text, ps.statute_id is not null is_pen
               from m_statute m join nodes s on s.id = m.m left join (select distinct statute_id from penalty_sections) ps on ps.statute_id = m.m),
       ch as (select statute_id, count(*) n from e.charges where statute_id is not null group by 1)
  select sec.unit, any_value(n.kind) unit_kind, any_value(json_extract_string(n.attrs, '$.title')) title,
         any_value({H}) heading, any_value(n.label) unit_label, count(*) sections, count(*) filter (where has_text) sections_with_text,
         count(*) filter (where is_pen) penalty_sections, coalesce(sum(ch.n), 0) charge_rows
  from sec join nodes n on n.id = sec.unit left join ch on ch.statute_id = sec.m group by sec.unit""")

X(f"""create temp table cfr_u as
  with ch as (select cfr_section_id s, count(*) n from e.charges where cfr_section_id is not null group by 1),
       pc as (select cfr_part_id p, count(*) n from e.charges where cfr_part_id is not null and cfr_section_id is null group by 1),
       rr as (select cfr_section_id s, max((reach_status = 'settled')::int) settled from regulation_reaches
              where role = 'conduct' and reach_status <> 'excluded' group by 1)
  select m.unit, any_value(n.kind) unit_kind, any_value(n.label) unit_label, any_value({H}) heading, count(*) sections,
         count(rr.s) reached, coalesce(sum(rr.settled), 0) settled, coalesce(sum(ch.n), 0) section_charge_rows,
         (select coalesce(sum(pc.n), 0) from m_cfr_part mp join pc on pc.p = mp.m where mp.unit = m.unit) part_only_charge_rows
  from m_cfr_section m join nodes n on n.id = m.unit left join rr on rr.s = m.m left join ch on ch.s = m.m group by m.unit""")

X("""create temp table links as
  with a as (select ms.unit usc_unit, mc.unit cfr_unit, count(distinct e.dst) cfr_sections_authorized, count(*) authority_links
             from edges e join m_statute ms on ms.m = e.src join m_cfr_section mc on mc.m = e.dst
             where e.kind = 'authorizes' group by 1, 2),
       r as (select ms.unit usc_unit, mc.unit cfr_unit, count(distinct r.cfr_section_id) cfr_sections_settled_crime
             from regulation_reaches r join m_statute ms on ms.m = r.statute_id join m_cfr_section mc on mc.m = r.cfr_section_id
             where r.role = 'conduct' and r.reach_status = 'settled' group by 1, 2)
  select coalesce(a.usc_unit, r.usc_unit) usc_unit, coalesce(a.cfr_unit, r.cfr_unit) cfr_unit,
         coalesce(cfr_sections_authorized, 0) cfr_sections_authorized, coalesce(authority_links, 0) authority_links,
         coalesce(cfr_sections_settled_crime, 0) cfr_sections_settled_crime_by_penalties_in_unit
  from a full join r on a.usc_unit = r.usc_unit and a.cfr_unit = r.cfr_unit""")
for t, f in (('usc_u', 'usc_chapters'), ('cfr_u', 'cfr_groups'), ('links', 'usc_cfr_links')):
    X(f"copy (select * from {t}) to '{out}/{f}.csv' (header)")
titles = X(f"""select n.id, json_extract_string(n.attrs, '$.title') t, {H} heading,
                 (select count(*) from usc_u where title = json_extract_string(n.attrs, '$.title')) units,
                 (select sum(sections) from usc_u where title = json_extract_string(n.attrs, '$.title')) sections,
                 (select sum(penalty_sections) from usc_u where title = json_extract_string(n.attrs, '$.title')) penalty_sections,
                 (select sum(charge_rows) from usc_u where title = json_extract_string(n.attrs, '$.title')) charge_rows
               from nodes n where n.kind = 'usc_title' order by try_cast(t as int), t""").fetchall()
with open(f'{out}/usc_titles.csv.tmp', 'w', encoding='utf-8') as fh:
    fh.write('title,heading,positive_law,units,sections,penalty_sections,charge_rows\n')
    for _, t, h, u, s, p, ch in titles:
        fh.write(f'{t},"{h}",{pos.get(t)},{u},{s},{p},{ch}\n')
os.replace(f'{out}/usc_titles.csv.tmp', f'{out}/usc_titles.csv')


def put(sub, name, obj):
    d = f'{out}/packs/{sub}'; os.makedirs(d, exist_ok=True)
    p = f'{d}/{name}.json'; json.dump(obj, open(p + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=0); os.replace(p + '.tmp', p)

pen = {r[0] for r in X("select distinct statute_id from penalty_sections").fetchall()}
uh = dict(X("select unit, heading from cfr_u").fetchall()); uh.update(dict(X("select unit, heading from usc_u").fetchall()))
link_rows = X("select * from links").fetchall()
by_usc, by_cfr = {}, {}
for u, cf, auth, al, crime in link_rows:
    by_usc.setdefault(u, []).append((auth, crime, cf)); by_cfr.setdefault(cf, []).append((auth, crime, u))
secs = {}
for m, unit, parent, ph, h, label in X(f"""select m.m, m.unit, s.parent, json_extract_string(p.attrs, '$.heading'), json_extract_string(s.attrs, '$.heading'), s.label
        from m_statute m join nodes s on s.id = m.m left join nodes p on p.id = s.parent
        order by m.unit, try_cast(regexp_extract(s.id, ':([0-9]+)[^:]*$', 1) as int), s.id""").fetchall():
    secs.setdefault(unit, []).append((parent, ph, h or label, m in pen))
for unit, kind, title, heading, label, n, nt, npen, chg in X("select * from usc_u").fetchall():
    lines, last = [], None
    for parent, ph, h, isp in secs.get(unit, []):
        if parent != unit and parent != last and ph:
            lines.append(f'== {ph}')
        last = parent
        lines.append(('[penalty] ' if isp else '') + (h or ''))
    top = sorted(by_usc.get(unit, []), reverse=True)[:8]
    put('usc', unit.replace(':', '_'), {'id': unit, 'unit': label, 'title_heading': next((x[2] for x in titles if x[1] == title), ''),
        'positive_law_title': pos.get(title), 'heading': heading, 'sections': n, 'penalty_sections': npen,
        'enforcement_charge_rows': chg, 'outline': lines,
        'cfr_chapters_it_authorizes': [{'cfr': uh.get(cf, cf), 'sections': a, 'sections_reached_by_its_penalties': cr} for a, cr, cf in top if a or cr]})
parts = {}
for unit, ph, h in X(f"""select m.unit, json_extract_string(p.attrs, '$.heading'), {H} from m_cfr_part m join nodes n on n.id = m.m
        left join nodes p on p.id = n.parent and p.kind = 'cfr_subchapter' order by m.unit, try_cast(regexp_extract(n.id, ':([0-9]+)$', 1) as int), n.id""").fetchall():
    parts.setdefault(unit, []).append((ph, h))
for unit, kind, label, heading, n, reached, settled, sch, pch in X("select * from cfr_u").fetchall():
    lines, last = [], None
    for ph, h in parts.get(unit, []):
        if ph and ph != last:
            lines.append(f'== {ph}')
        last = ph; lines.append(h or '')
    top = sorted(by_cfr.get(unit, []), reverse=True)[:8]
    put('cfr', unit.replace(':', '_'), {'id': unit, 'unit': label, 'heading': heading, 'sections': n, 'sections_with_a_crime_route': reached,
        'enforcement_charge_rows_section_cites': sch, 'enforcement_charge_rows_part_cites': pch, 'parts': lines,
        'code_units_authorizing_it': [{'usc': uh.get(u, u), 'sections': a, 'sections_reached_by_their_penalties': cr} for a, cr, u in top if a or cr]})
for _, t, h, u, s, p, ch in titles:
    rows = X("select unit_label, heading, sections, penalty_sections from usc_u where title = ? order by try_cast(regexp_extract(unit, ':ch:([0-9]+)', 1) as int), unit", [t]).fetchall()
    put('titles', f'title_{t}', {'title': t, 'heading': h, 'positive_law': pos.get(t), 'sections': s, 'penalty_sections': p,
        'enforcement_charge_rows': ch, 'units': [f'{a}: {b} ({c} sections, {d} with penalties)' for a, b, c, d in rows]})
print('usc units', X('select count(*) from usc_u').fetchone(), 'cfr units', X('select count(*) from cfr_u').fetchone(),
      'links', X('select count(*) from links').fetchone(), 'titles', len(titles))
