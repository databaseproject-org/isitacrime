# Worked queries

These queries use the federal downloads. Each example names the download to open.

## Broadcast hoaxes

Why does the project say the federal broadcast-hoax rule can be punished under 47 U.S.C. 502?

**Download** Rules

```sql
SELECT is_reached,reason FROM prohibition_route_answers WHERE cfr_section_id='us:cfr:47:73.1217' AND statute_id='us:usc:47:502' AND penalty_kind='criminal';
```

## False-statement readings

Which prompt, model and grading produced the finding that the federal false-statements law creates crimes?

**Download** Rules

```sql
SELECT r.model,r.effort,r.read_date,r.prompt_file,r.n_items,r.grading_status,r.grading_files,s.creates_crime,s.read_id,s.model AS row_model FROM statute_crime_sections s LEFT JOIN reads r USING(read_id) WHERE s.statute_id='us:usc:18:1001';
```

## Campfire extinguishing rule

What official wording should I cite if I propose a correction about putting out campfires under 36 CFR 2.13(b)?

**Download** Rules

```sql
SELECT p.text,coalesce(p.source_url,s.source_url) AS official_url FROM nodes p LEFT JOIN nodes s ON s.id='us:cfr:36:2.13' WHERE p.id='us:cfr:36:2.13#b';
```

## Yellowstone aircraft restrictions

Which prompt and model classified Yellowstone’s drone rules, and what grading supports that read?

**Download** Reference

```sql
SELECT DISTINCT r.model,r.effort,r.read_date,r.prompt_file,r.n_items,r.grading_status,r.grading_files,'yes' AS applicable,p.read_id FROM places z JOIN place_rule_places l USING(place_id) JOIN place_rules pr USING(place_rule_id) JOIN place_rule_readings p USING(place_rule_id) LEFT JOIN reads r ON r.read_id=p.read_id WHERE z.name='Yellowstone National Park' AND (pr.text ILIKE '%unmanned aircraft%' OR pr.text ILIKE '%drone%') ORDER BY 3,9;
```

## Dates for campfire enforcement

Over what years and from which sources did we record direct charges and agency actions for the national park campfire rule?

**Download** Enforcement

Court opinions use decision year. U.S. Attorney records use filing date. The results count charges and their linked actions, documents and cases separately.

```sql
SELECT source_id, charge_date_kind AS date_basis, count(*) AS n_charge_rows,
 count(DISTINCT document_id) AS n_documents, count(DISTINCT case_id) AS n_cases,
 count(DISTINCT action_id) AS n_agency_actions, count(charge_date) AS n_dated_charge_rows,
 min(year(charge_date)) AS first_year, max(year(charge_date)) AS last_year FROM charges
 WHERE cfr_section_id='us:cfr:36:2.13' GROUP BY source_id, charge_date_kind ORDER BY 1,2;
```

## Clean Air Act opinion readings

Can I see which prompt and model linked published opinions to the Clean Air Act’s enforcement statute, and how the links were graded?

**Download** Enforcement

The prompts are available. The catalog marks both readings as ungraded. It lists the model and effort as “not recorded.”

```sql
SELECT DISTINCT coalesce(nullif(nullif(r.model,''),'unrecorded'),'not recorded') AS model,
       coalesce(nullif(nullif(r.effort,''),'unrecorded'),'not recorded') AS effort,r.read_date,r.prompt_file,r.n_items,r.grading_status,r.grading_files,'yes' AS applicable,l.read_id FROM opinion_links l JOIN opinions o USING(document_id) LEFT JOIN reads r ON r.read_id=l.read_id WHERE l.statute_id='us:usc:42:7413' AND o.is_published ORDER BY 3,9;
```

## Mine safety coverage

How close was the loaded Mine Safety and Health Administration count to the agency’s published fiscal 2024 comparator, and where did that figure come from?

**Download** Enforcement

The totals use the agency’s fiscal year. The result points to the page or table that gives the published count.

```sql
SELECT b.n_benchmark,b.n_loaded,round(b.coverage_pct,2) AS pct,b.benchmark_year_basis,b.loaded_year_basis,b.source_url,e.table_or_page FROM benchmark_coverages b JOIN enforcement_benchmarks e USING(benchmark_id) WHERE b.agency_id='mine-safety-and-health-administration' AND b.fiscal_year=2024 AND b.is_in_rollup ORDER BY 1;
```
