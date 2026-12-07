# Campfires under 36 CFR 2.13

The database counts seven prohibited acts across six provisions of 36 CFR 2.13, the National Park Service rule on fires. The regulation covers where and how a fire may be lit, tended and extinguished. [Read the regulation](https://www.ecfr.gov/current/title-36/section-2.13)

Run `duckdb` from the download folder once you've [downloaded, checked and unpacked all three databases](../us/README.md). The following commands open the three databases for reading.

```sql
ATTACH 'federal_rules.duckdb' AS rules (READ_ONLY);
ATTACH 'federal_reference.duckdb' AS reference (READ_ONLY);
ATTACH 'federal_enforcement.duckdb' AS enforcement (READ_ONLY);
```

## Which acts does the database count?

```sql
SELECT paragraph_printed AS paragraph, n_acts AS acts
FROM rules.prohibition_items
WHERE cfr_section_id = 'us:cfr:36:2.13' AND is_counted
ORDER BY paragraph_printed;
```

| paragraph | acts |
| --- | --- |
| a.1 | 1 |
| a.2 | 1 |
| a.3 | 1 |
| a.4 | 1 |
| a.5 | 1 |
| b | 2 |

## Which statutes supply the criminal penalties?

```sql
SELECT DISTINCT
    replace(substr(grant_statute_id, 8), ':', ' U.S.C. ') AS rulemaking_authority,
    replace(substr(statute_id, 8), ':', ' U.S.C. ') AS penalty_statute
FROM rules.regulation_reaches
WHERE cfr_section_id = 'us:cfr:36:2.13'
  AND role = 'conduct' AND penalty_kind = 'criminal' AND reach_status = 'settled'
ORDER BY penalty_statute;
```

| rulemaking_authority | penalty_statute |
| --- | --- |
| 54 U.S.C. 100751 | 18 U.S.C. 1865 |
| 54 U.S.C. 320102 | 18 U.S.C. 1866 |

## Which agency is listed, and what maximum prison term does the database show?

```sql
SELECT a.agency_name, s.n_items, s.n_acts, s.offense_class, s.max_term_days
FROM rules.federal_crime_sections s
JOIN reference.agencies a USING (agency_id)
WHERE s.cfr_section_id = 'us:cfr:36:2.13';
```

| agency_name | n_items | n_acts | offense_class | max_term_days |
| --- | --- | --- | --- | --- |
| National Park Service | 6 | 7 | Class B misdemeanor | 180 |

## How many source charge records link directly to the campfire section?

```sql
SELECT count(*) AS linked_charge_rows,
       count(DISTINCT case_id) AS distinct_recorded_case_ids
FROM enforcement.charges
WHERE cfr_section_id = 'us:cfr:36:2.13';
```

| linked_charge_rows | distinct_recorded_case_ids |
| --- | --- |
| 138 | 2 |


The rules database records a maximum term of 180 days. The enforcement query counts source rows, so several records may describe the same count in a case. The second figure counts distinct case identifiers where a source record gives one.

## Run the same queries in Python

Install the pinned package with `python -m pip install duckdb==1.5.6`. After checking the download hashes, run this in Bash from the folder with the three unpacked databases. On Windows, use Git Bash or Windows Subsystem for Linux (WSL). The four results match the tables above.

```sh
python - <<'PYTHON'
import duckdb

settings = {
    "temp_directory": "duckdb-scratch",
    "memory_limit": "6GB",
    "max_temp_directory_size": "4GB",
}
with duckdb.connect(config=settings) as db:
    db.execute("ATTACH 'federal_rules.duckdb' AS rules (READ_ONLY);")
    db.execute("ATTACH 'federal_reference.duckdb' AS reference (READ_ONLY);")
    db.execute("ATTACH 'federal_enforcement.duckdb' AS enforcement (READ_ONLY);")

    db.sql("""
        SELECT paragraph_printed AS paragraph, n_acts AS acts
        FROM rules.prohibition_items
        WHERE cfr_section_id = 'us:cfr:36:2.13' AND is_counted
        ORDER BY paragraph_printed;
    """).show()

    db.sql("""
        SELECT DISTINCT
            replace(substr(grant_statute_id, 8), ':', ' U.S.C. ') AS rulemaking_authority,
            replace(substr(statute_id, 8), ':', ' U.S.C. ') AS penalty_statute
        FROM rules.regulation_reaches
        WHERE cfr_section_id = 'us:cfr:36:2.13'
          AND role = 'conduct' AND penalty_kind = 'criminal' AND reach_status = 'settled'
        ORDER BY penalty_statute;
    """).show()

    db.sql("""
        SELECT a.agency_name, s.n_items, s.n_acts, s.offense_class, s.max_term_days
        FROM rules.federal_crime_sections s
        JOIN reference.agencies a USING (agency_id)
        WHERE s.cfr_section_id = 'us:cfr:36:2.13';
    """).show()

    db.sql("""
        SELECT count(*) AS linked_charge_rows,
               count(DISTINCT case_id) AS distinct_recorded_case_ids
        FROM enforcement.charges
        WHERE cfr_section_id = 'us:cfr:36:2.13';
    """).show()
PYTHON
```
