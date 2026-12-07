"""Read standards descriptions and publisher prices. Write the excerpts and questions for the model."""


from us.build.resources import connect
import os, duckdb, csv
J = os.environ['READ_WORK']
c = connect(os.environ['RULES_DB'], read_only=True)
rows = c.execute("""with crim as (select cfr_section_id from prohibition_section_reaches
                                  where has_conduct and is_in_force and criminal_reach in ('settled route', 'read yes'))
    select s.standard_id, s.title, s.publisher, s.edition, s.year, s.free_access, count(distinct i.cfr_section_id) n,
           list(distinct i.cfr_section_id order by i.cfr_section_id)[1:3] ex, any_value(s.designation_evidence) ev
    from cfr_incorporations i join crim using (cfr_section_id) join incorporated_standards s using (standard_id)
    group by all order by n desc, s.standard_id""").fetchall()
cut = rows[49][6]
hdr = ['rank', 'standard_id', 'title', 'publisher', 'edition', 'year', 'free_access_indexed', 'n_crime_rules', 'example_sections', 'designation_evidence']
for name, sel in (('top_standards.csv', [r for r in rows if r[6] >= cut]), ('all_crime_standards.csv', rows)):
    with open(f'{J}/standards/{name}', 'w', newline='') as f:
        w = csv.writer(f); w.writerow(hdr)
        for i, r in enumerate(sel, 1):
            w.writerow([i, *r[:7], '; '.join(r[7]), r[8]])
print('crime standards', len(rows), 'top', len([r for r in rows if r[6] >= cut]), 'cut', cut)
