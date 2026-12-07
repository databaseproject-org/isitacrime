# Enforcement coverage

We compared counts from the enforcement collection with agencies' published annual totals. The comparisons cover the collection before the release's reuse filters. A comparison matches a particular measure, such as administrative orders, so several comparisons can cover the same agency and year. We selected comparisons for the summary where the measures were comparable. Each comparison gives the reporting agency, report year, measure and annual report link. The `year_basis` field says whether the source reports by calendar year, fiscal year or another period. It says `unknown` when the source records give no basis. The nine hazardous materials comparisons from the Pipeline and Hazardous Materials Safety Administration use calendar years. Their report titles and page references identify the published totals.

| Measure | Result |
| --- | ---: |
| Annual comparisons | 351 |
| Comparisons used in the summary | 146 |
| Median share of the published total in the summary | 100% |
| Summary comparisons between 90% and 110%, inclusive | 99 |

| Dataset and year pairs reviewed by December 4, 2026 | Pairs |
| --- | ---: |
| Records held | 1,378 |
| No records found within the collection window | 263 |
| Outside the collection window | 153 |

The source-year records give the source, dataset and calendar year for each outcome. A source can cover several datasets, so the totals count each dataset once per year. A calendar year before the recorded start year or after the recorded end year falls outside the collection window. The year of either boundary is eligible because the window overlaps part of that year. Where the source register gives one boundary, we apply that boundary. A year within the window with no records in the collected source counts as in window with no records. The EPA air file and the Education Department's published Clery list had no records for their empty years. The Wage and Hour dataset counts concluded actions by findings end date, using the start date when the end date is missing. Placeholder and other out-of-window dates don't count as evidence of coverage.

From the repository root, run the following in DuckDB using the [annual comparisons](annual_comparisons.csv) and [source-year counts](source_year_coverage.csv). The percentage is the loaded count divided by the published count, rounded to one decimal place.

```sql
SELECT count(*) AS comparisons,
       count(*) FILTER (WHERE used_in_summary) AS summary_comparisons,
       median(coverage_percent) FILTER (WHERE used_in_summary) AS median_percent,
       count(*) FILTER (WHERE used_in_summary AND coverage_percent BETWEEN 90 AND 110)
           AS within_band
FROM read_csv_auto('us/coverage/annual_comparisons.csv');

SELECT status, sum(source_year_count) AS source_years
FROM read_csv_auto('us/coverage/source_year_coverage.csv')
GROUP BY status
ORDER BY status;
```
