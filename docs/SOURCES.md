# Sources

Collection links open a group of records or the publisher’s site. Use the publisher’s record number, docket, accession number or report page to find a record when one is supplied.

The federal databases draw on government downloads, court records, public listings, annual reports and responses to records requests. The dates below describe the source material and when it was collected.

U.S. government works and third-party material can carry different terms. We publish the structured information cleared for reuse. [GovInfo policy](https://www.govinfo.gov/about/policies)

Free Law Project provides CourtListener data and prohibits its use for consumer reports and eligibility decisions covered by the Fair Credit Reporting Act. [CourtListener terms](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies)

## How to follow the records

Railroad records give the annual report and page. Other enforcement links often lead to a publisher. Use the court and docket number to locate a case. Opinion captions and citations keep the government side, reporter citation, court and year where the source supplies them. Private parties’ names are withheld. The opinion record gives the printed docket or a direct publisher address where available. Some legal citations and place rules give the official record or a publisher address.

Enforcement dates describe the event recorded by each source. For the national park campfire rule, the opinion records use decision year and the U.S. Attorney records use filing date. Counts of charges can include several charges from the same document or case.

| Source | Where to find the publisher's locator |
| --- | --- |
| FDA compliance actions | The publisher’s inspection and action numbers appear together in the source record locator. The warning letter listing gives a row number in the October 26, 2026 edition. Join its action identifiers to the agency action identifier. Both warning letter tables give the same listing row. Where an enforcement event links to a warning letter, the event identifier includes that listing row. |
| FDA import refusals | Use the entry document and line. Some entries also give a refusal sequence. |
| Federal Reserve orders | Use the order or release number where supplied. A listing row refers to the October 26, 2026 copy of the enforcement actions list. |
| Comptroller of the Currency orders | Use the agency's printed order or docket number. A repeated number can identify more than one action. |
| Animal and Plant Health Inspection Service actions | Use the row in the October 26, 2026 enforcement actions list. Counting includes the header row. |
| EPA federal enforcement cases | Join `agency_actions` to `epa_case_details` on `action_id` for the case number and ICIS activity number. |
| SNAP retailer decisions | Use the agency case number to look up a decision in the [Food and Nutrition Service list](https://www.fns.usda.gov/snap/retailer/fads). |
| Railroad safety cases | Use `source_url` and `report_page` in `agency_actions` to find the report and page. Join `fra_cases` on `action_id` for the case number. |
| Nuclear Regulatory Commission actions | Join `nrc_actions` or `nrc_search_actions` to `agency_actions` on `action_id` for the letter accession number. |
| Securities and Exchange Commission administrative proceedings | Join `sec_admin_documents` to `sec_admin_proceedings` on `action_id` for the file number, release number, document type and publisher address. |

## Source register

### APHIS Animal Welfare and Horse Protection actions

Publisher: [USDA Animal and Plant Health Inspection Service](https://www.aphis.usda.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 2019-12-23 to 2026-09-30.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Bureau of Industry and Security export enforcement

Publisher: [Bureau of Industry and Security (Commerce)](https://www.bis.gov/enforcement/export-violations)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Records date from 2006-12-20 to 2026-10-02.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Bureau of Land Management

Publisher: [Bureau of Land Management](https://www.blm.gov)

The release includes structured facts when the source permits republication and the required records were available. Since September 6, 2024, the bureau can post temporary closure or restriction orders locally and online in place of Federal Register publication. The release includes 51 verified orders the bureau posted online without a matching Federal Register notice in our records. They were in effect or recurring on December 6, 2026. The orders contain 200 entries. Of those, 118 are binding and apply or restate existing rules. We couldn't confirm whether 1,353 of the 3,641 addresses checked held orders in effect.

We collected the earlier records on 2026-10-21. The web order search ran through 2026-12-06.

Record locator: Official order page when available | [GovInfo reuse policy](https://www.govinfo.gov/about/policies) (read 2026-12-03)

The bureau's Federal Register notices went through the [model review of federal land rules](../us/reads/federal-land-rules-2026-12-01/README.md). A script classified its website orders. The reference download links all 200 classifications to the script.

#### How we classified the web orders

For each passage, we used its heading, wording and matched CFR section to decide whether it applied an existing rule, repeated one or gave information such as dates and exceptions. For example, a fire order can apply the CFR to campfires outside designated sites or repeat its standing ban on tracer ammunition.

The check reproduced all ten classifications prepared from the CFR before it ran. [Classification rules](../us/build/blm_web_order_classifier.py) · [Coverage and test limits](GAPS.md#bureau-of-land-management-web-orders)

### CourtListener opinions and citations

Publisher: [Free Law Project](https://www.courtlistener.com/api/)

We credit the publisher and carry its reuse terms with the data.

The source provides bulk downloads of structured records.

Collected 2026-10-14. Records date from 1911-01-01 to 2026-01-01.

Record locator: through the court document record | [Reuse terms](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies) (read 2026-12-03)

### CourtListener opinions by cited law

Publisher: [Free Law Project](https://www.courtlistener.com/api/)

We credit the publisher and carry its reuse terms with the data.

The source provides bulk downloads of structured records.

Collected 2026-10-16. Records date from 1938-01-01 to 2026-01-01.

Record locator: through the court document record | [Reuse terms](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies) (read 2026-12-03)

### CourtListener opinion citation links

Publisher: [Free Law Project](https://www.courtlistener.com/api/)

We credit the publisher and carry its reuse terms with the data.

The source provides bulk downloads of structured records.

Collected 2026-10-19. Records date from 1968-01-01 to 2026-01-01.

Record locator: through the court document record | [Reuse terms](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies) (read 2026-12-03)

### Consumer Financial Protection Bureau

Publisher: [Consumer Financial Protection Bureau](https://www.consumerfinance.gov/enforcement/actions/)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 2012-07-17 to 2025-08-21.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Commodity Futures Trading Commission

Publisher: [Commodity Futures Trading Commission](https://www.cftc.gov/LawRegulation/EnforcementActions/index.htm)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 1995-07-27 to 2026-10-21.

Record locator: Printed action number or individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### CourtListener bulk dockets

Publisher: [Free Law Project](https://www.courtlistener.com/help/api/bulk-data/)

We credit the publisher and carry its reuse terms with the data.

The source provides bulk downloads of structured records.

Collected 2026-10-21. Records date from 2010-01-01 to 2026-01-01.

Record locator: No record link | [Reuse terms](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies) (read 2026-12-03)

### CourtListener RECAP documents

Publisher: [Free Law Project](https://www.courtlistener.com/api/)

We credit the publisher and carry its reuse terms with the data.

The source provides structured records through its data service.

Collected 2026-10-14. Coverage dates are unavailable.

Record locator: through the court document record | [Reuse terms](https://wiki.free.law/c/terms/courtlistener/courtlistenercom-terms-of-service-and-policies) (read 2026-12-03)

### Consumer Product Safety Commission notices of violation

Publisher: [Consumer Product Safety Commission](https://www.cpsc.gov/s3fs-public/CPSC-NOV-DATA-2026-10-20.xlsx)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Records date from 2009-01-06 to 2026-07-01.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Department of Justice press releases

Publisher: [U.S. Department of Justice](https://www.justice.gov/api/v1/press_releases.json)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

Collected 2026-10-14. Records date from 2015-01-05 to 2026-10-13.

Record locator: through the court document record | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Wage and Hour Division compliance actions

Publisher: [Wage and Hour Division (DOL)](https://apiprod.dol.gov/v4/get/WHD/enforcement/json)

The release includes structured facts when the source permits republication and the required records were available.

The source provides bulk downloads of structured records.

Collected 2026-10-26. Records date from 1984-08-19 to 2026-09-21.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Department of Education, Clery Act fines

Publisher: [U.S. Department of Education (Federal Student Aid)](https://studentaid.gov/data-center/school/clery-act-reports/clery-by-year)

The release includes structured facts when the source permits republication and the required records were available.

The source provides bulk downloads of structured records.

Collected 2026-10-26. Records date from 1997-12-31 to 2024-12-31.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### EOUSA National Caseload Data (LIONS)

Publisher: [Executive Office for United States Attorneys: National Caseload Data (LIONS)](https://www.justice.gov/usao/resources/foia-library/national-caseload-data/2025)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-11-09. Records date from 2010-01-01 to 2025-09-30.

Record locator: Published caseload download page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### EPA air program violations

Publisher: [Environmental Protection Agency](https://echo.epa.gov/files/echodownloads/ICIS-AIR_downloads.zip)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Records date from 1975-04-25 to 2026-10-15.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Enforcement cases, ICIS-FE&C

Publisher: [Environmental Protection Agency](https://echo.epa.gov/files/echodownloads/case_downloads.zip)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-21. Records date from 1971-03-19 to 2026-10-15.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Clean Water Act permits

Publisher: [Environmental Protection Agency](https://echo.epa.gov/files/echodownloads/npdes_downloads.zip)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### EPA hazardous waste violations

Publisher: [Environmental Protection Agency](https://echo.epa.gov/files/echodownloads/rcra_downloads.zip)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Records date from 1979-07-13 to 2026-10-16.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### EPA drinking water violations

Publisher: [Environmental Protection Agency](https://echo.epa.gov/files/echodownloads/SDWA_latest_downloads.zip)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 1975-06-01 to 2026-09-18.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FAA enforcement reports

Publisher: [Federal Aviation Administration](https://www.faa.gov/about/office_org/headquarters_offices/agc/practice_areas/enforcement/reports)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Communications Commission

Publisher: [Federal Communications Commission](https://www.fcc.gov/enforcement/orders)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 2015-01-09 to 2026-10-22.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FDA inspection citations

Publisher: [Food and Drug Administration](https://api-datadashboard.fda.gov/v1/inspections_citations)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

Collected 2026-10-26. Records date from 2008-10-01 to 2026-10-20.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FDA inspection classifications

Publisher: [Food and Drug Administration](https://api-datadashboard.fda.gov/v1/inspections_classifications)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

Collected 2026-10-26. Records date from 2008-10-01 to 2026-10-22.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FDA compliance actions

Publisher: [Food and Drug Administration](https://api-datadashboard.fda.gov/v1/compliance_actions)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

We downloaded the FDA records on 2026-10-26. The FDA’s action dates in that download range from 2008-10-01 to 2026-10-29. One record gives 2026-10-29, three days after the download.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FDA import refusals

Publisher: [Food and Drug Administration](https://api-datadashboard.fda.gov/v1/import_refusals)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

Collected 2026-10-26. Records date from 2016-10-03 to 2026-10-22.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### openFDA recalls

Publisher: [Food and Drug Administration](https://api.fda.gov/download.json)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FDA warning letters list

Publisher: [Food and Drug Administration](https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/compliance-actions-and-activities/warning-letters)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Records date from 2021-01-04 to 2026-10-14.

Record locator: detail table | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Deposit Insurance Corporation orders

Publisher: [Federal Deposit Insurance Corporation](https://orders.fdic.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-27. Records date from 1975-06-11 to 2026-08-31.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Election Commission Matters Under Review

Publisher: [Federal Election Commission](https://api.open.fec.gov/v1/legal/search/)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

Collected 2026-10-26. Records date from 1975-05-23 to 2025-06-05.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Energy Regulatory Commission civil penalties

Publisher: [Federal Energy Regulatory Commission](https://www.ferc.gov/alphabetical-list-civil-penalty-actions)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 2007-01-18 to 2026-08-03.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Financial Crimes Enforcement Network

Publisher: [Financial Crimes Enforcement Network (Treasury)](https://www.fincen.gov/news-room/enforcement-actions)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 1999-04-23 to 2026-10-13.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Financial Industry Regulatory Authority

Publisher: [Financial Industry Regulatory Authority](https://www.finra.org)

The release omits these records under the publisher’s terms.


Collected 2026-10-26. Coverage dates are unavailable.

The release contains no records from this source.

[Reuse terms](https://www.finra.org/terms-of-use) (read 2026-10-26)

### Federal Judicial Center, Integrated Database, civil file

Publisher: [Federal Judicial Center (Integrated Database)](https://www.fjc.gov/research/idb)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-21. Records date from 2010-01-01 to 2026-06-30.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Judicial Center, Integrated Database, criminal file

Publisher: [Federal Judicial Center (Integrated Database)](https://www.fjc.gov/research/idb)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-14. Records date from 2010-01-01 to 2026-01-01.

Record locator: court and docket number | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FMCSA closed enforcement cases

Publisher: [Federal Motor Carrier Safety Administration (DOT)](https://ai.fmcsa.dot.gov/EnforcementPrograms/EnforcementCases/Summary)

The release includes structured facts when the source permits republication and the required records were available.

The records come from archived annual workbooks. The agency’s linked page describes the current collection.

Collected 2026-10-26. Records date from 2004-10-01 to 2015-06-19.

Record locator: historical annual file or citation | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FMCSA roadside inspection counts

Publisher: [Federal Motor Carrier Safety Administration (DOT)](https://data.transportation.gov/resource/876r-jsdb.json)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-21. Records date from 2023-01-01 to 2026-01-01.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Food and Nutrition Service retailer decisions

The [Food and Nutrition Service](https://www.fns.usda.gov/snap/retailer/fads) is part of the U.S. Department of Agriculture.

The agency supplied the Supplemental Nutrition Assistance Program retailer decision list in full in response to a Freedom of Information Act request. The response lists no reuse conditions. We include case numbers, decision dates, case types and reported outcomes. Retailer names and addresses are withheld.

Received 2026-12-05. The agency supplied 3,105 spreadsheet rows. We merged two rows into their matching decisions. One retained both conflicting outcomes. The other had a different spelling at the same address. We held out two rows with the same case number and different decisions while we wait for the agency to clarify them. That leaves 3,101 decisions.

The agency dated 3,100 decisions, from 2021-01-08 to 2024-01-31. The response covers final decisions on review. It gives no complete sanctions list, individual citations, penalty amounts or disqualification terms.

Records can be looked up by agency case number. [Agency decision list](https://www.fns.usda.gov/snap/retailer/fads) · [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FRA annual enforcement reports

Publisher: [Federal Railroad Administration](https://railroads.dot.gov/taxonomy/term/14836)

The release includes structured facts when the source permits republication and the required records were available.

The records come from tables in published annual reports. One scanned report was transcribed using optical character recognition.

Collected 2026-10-26. Records date from 2009-10-05 to 2025-09-30.

Record locator: report URL and PDF page citation | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Reserve Board

Publisher: [Federal Reserve Board](https://www.federalreserve.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 1989-09-25 to 2026-10-08.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FSIS Quarterly Enforcement Reports

Publisher: [Food Safety and Inspection Service (USDA)](https://www.fsis.usda.gov)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Records date from 1998-07-27 to 2026-06-30.

Record locator: citation | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### FTA public records

Publisher: [Federal Transit Administration](https://data.transportation.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Trade Commission cases

Publisher: [Federal Trade Commission](https://www.ftc.gov/legal-library/browse/cases-proceedings)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 1989-04-25 to 2026-10-22.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### U.S. Fish and Wildlife Service

Publisher: [U.S. Fish and Wildlife Service](https://www.fws.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Mine Safety and Health Administration violations

Publisher: [Mine Safety and Health Administration (DOL)](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-21. Records date from 1994-09-09 to 2026-10-15.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### NHTSA consent orders

Publisher: [National Highway Traffic Safety Administration](https://www.nhtsa.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 2014-05-16 to 2024-11-14.

Record locator: Individual order where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### NOAA civil administrative enforcement

Publisher: [National Oceanic and Atmospheric Administration (OLE and General Counsel)](https://www.fisheries.noaa.gov)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Records date from 2010-03-18 to 2026-09-01.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### National Park Service

Publisher: [National Park Service](https://www.nps.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-21. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Nuclear Regulatory Commission significant enforcement actions

Publisher: [Nuclear Regulatory Commission](https://www.nrc.gov/regulations-legislation/how-we-regulate/enforcement/issued-significant-enforcement-actions)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

Collected 2026-10-27. Records date from 2016-01-14 to 2026-09-14.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Office of the Comptroller of the Currency

Publisher: [Office of the Comptroller of the Currency](https://apps.occ.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 1987-02-11 to 2026-10-13.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Office of Foreign Assets Control civil penalties

Publisher: [Office of Foreign Assets Control (Treasury)](https://ofac.treasury.gov/civil-penalties-and-enforcement-information)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-25. Records date from 2003-04-04 to 2026-10-13.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### OSHA inspections with citations

Publisher: [Occupational Safety and Health Administration (DOL)](https://apiprod.dol.gov/v4/get/OSHA/violation/json)

The release includes structured facts when the source permits republication and the required records were available.

The source provides structured records through its data service.

Collected 2026-10-26. Records date from 2021-07-01 to 2026-09-23.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Occupational Safety and Health Administration (DOL)

Publisher: [Occupational Safety and Health Administration (DOL)](https://apiprod.dol.gov/v4)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Public Access to Court Electronic Records (PACER)

Publisher: [Public Access to Court Electronic Records (PACER)](https://pacer.uscourts.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-21. Records date from 2015-01-01 to 2026-01-01.

Record locator: through the court document record | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### PHMSA hazardous materials reports

Publisher: [Pipeline and Hazardous Materials Safety Administration (DOT)](https://www.phmsa.dot.gov/regulatory-compliance/hazmat/enforcement-decisions)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### PHMSA hazardous materials penalty cases

Publisher: [Pipeline and Hazardous Materials Safety Administration (DOT)](https://www.phmsa.dot.gov/enforcement-documents)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Records date from 2011-12-31 to 2023-12-31.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### PHMSA pipeline enforcement

Publisher: [Pipeline and Hazardous Materials Safety Administration (DOT)](https://primis.phmsa.dot.gov/enforcement-documents/PHMSA%20Pipeline%20Enforcement%20Raw%20Data.txt)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Records date from 2002-01-02 to 2026-09-29.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### SEC administrative proceedings

Publisher: [Securities and Exchange Commission](https://www.sec.gov/enforcement-litigation/administrative-proceedings)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Records date from 2014-10-03 to 2026-10-26.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### SEC litigation releases

Publisher: [Securities and Exchange Commission](https://www.sec.gov/enforcement-litigation/litigation-releases)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-26. Records date from 1997-04-29 to 2026-10-21.

Record locator: Individual source entry where available | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### TSA enforcement summaries

Publisher: [Transportation Security Administration](https://www.regulations.gov/docket/TSA-2009-0024)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Records date from 2009-12-15 to 2020-12-31.

Record locator: Bulk download | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Coast Guard vessel deficiencies

Publisher: [U.S. Coast Guard](https://homeport.uscg.mil)

The release includes structured facts when the source permits republication and the required records were available.

The records come from lists or tables in agency publications.

Collected 2026-10-26. Records date from 2018-01-01 to 2025-11-29.

Record locator: citation | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### U.S. Sentencing Commission

Publisher: [U.S. Sentencing Commission](https://www.ussc.gov)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-14. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### IRS Data Book

Publisher: [Internal Revenue Service (Treasury)](https://www.irs.gov/statistics/soi-tax-stats-irs-data-book)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Records date from 2015-01-01 to 2025-01-01.

Record locator: the published-total source link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### IRS criminal investigation program

Publisher: [Internal Revenue Service (Treasury)](https://www.irs.gov/statistics/soi-tax-stats-criminal-investigation-program-by-status-or-disposition-irs-data-book-table-3-10)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Records date from 2015-01-01 to 2025-01-01.

Record locator: the published-total source link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### IRS civil penalty tables

Publisher: [Internal Revenue Service (Treasury)](https://www.irs.gov/statistics/soi-tax-stats-civil-penalties-assessed-and-abated-by-type-of-tax-and-type-of-penalty-irs-data-book-table-4-2)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Records date from 1995-01-01 to 2025-01-01.

Record locator: the published-total source link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### IRS criminal investigation annual report

Publisher: [Internal Revenue Service Criminal Investigation](https://www.irs.gov/pub/irs-pdf/p3583.pdf)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Records date from 2023-01-01 to 2025-01-01.

Record locator: the published-total source link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Department of Justice, Tax Division

Publisher: [Department of Justice, Tax Division](https://www.justice.gov/jmd/file/820916/dl)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Records date from 2015-01-01 to 2021-01-01.

Record locator: the published-total source link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Treasury Inspector General investigation highlights

Publisher: [Treasury Inspector General for Tax Administration](https://catalog.data.gov/dataset/investigation-highlights)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. The last year of coverage is 2025, recorded as 2025-01-01. The start date is unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### United States Tax Court

Publisher: [United States Tax Court](https://www.ustaxcourt.gov/reports_and_statistics.html)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### IRS reading room

Publisher: [Internal Revenue Service (Treasury)](https://www.irs.gov/privacy-disclosure/irs-freedom-of-information-reading-room)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Coverage dates are unavailable.

Record locator: No record link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Administrative Office of the United States Courts

Publisher: [Administrative Office of the United States Courts](https://www.uscourts.gov/data-news/reports/statistical-reports/judicial-business-united-states-courts)

The release includes structured facts when the source permits republication and the required records were available.

Collected 2026-10-28. Records date from 2015-01-01 to 2025-01-01.

Record locator: the published-total source link | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### U.S. Code

Publisher: [Office of the Law Revision Counsel](https://uscode.house.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

We derive offense items from the penalty reading and the text of the U.S. Code. They carry forward act counts from the original crime reading. The release copies the resulting records. [How we build the offense items](../us/schema/federal_rules/SCHEMA.md#building-offense-items)

### Code of Federal Regulations

Publisher: [Office of the Federal Register and Government Publishing Office](https://www.ecfr.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Government publications

Publisher: [Government Publishing Office](https://www.govinfo.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Register

Publisher: [Office of the Federal Register](https://www.federalregister.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal agency reference information

Publisher: [Federal Register, eCFR and USA.gov](https://www.usa.gov/agency-index)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### National park superintendent rules

Publisher: [National Park Service](https://www.nps.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### National wildlife refuge rules

Publisher: [U.S. Fish and Wildlife Service](https://www.fws.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### National forest orders

Publisher: [U.S. Forest Service](https://www.fs.usda.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal land rules in the Code of Federal Regulations

Publisher: [Office of the Federal Register](https://www.ecfr.gov/)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Consolidated screening list

Publisher: [International Trade Administration](https://www.trade.gov/consolidated-screening-list)

The release includes structured facts when the source permits republication and the required records were available.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Federal Aviation Administration flight restrictions

Publisher: [Federal Aviation Administration](https://udds-faa.opendata.arcgis.com/)

The release includes structured facts when the source permits republication and the required records were available.

The records come from FAA maps and temporary flight restriction notices.

The collection date and coverage dates aren't recorded.

Record locator: FAA service record or temporary-flight-restriction notice | [Reuse terms](https://www.govinfo.gov/about/policies) (read 2026-12-03)

### Municipal codes published by Municode

Publisher: [municode](https://www.civicplus.help/legal-center/docs/civicplus-terms-of-use)

The release omits these records under the publisher’s terms.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.civicplus.help/legal-center/docs/civicplus-terms-of-use) (read 2026-12-03)

### CivicPlus municipal publications

Publisher: [civicplus](https://www.civicplus.help/legal-center/docs/civicplus-terms-of-use)

The release omits these records under the publisher’s terms.

The collection date and coverage dates aren't recorded.

Record locator: official publication or agency reference page | [Reuse terms](https://www.civicplus.help/legal-center/docs/civicplus-terms-of-use) (read 2026-12-03)
