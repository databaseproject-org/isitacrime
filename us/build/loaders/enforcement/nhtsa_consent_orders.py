"""Load National Highway Traffic Safety Administration consent orders and related press releases."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open, atomic_copy
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import re
import json
import shutil
import hashlib
import subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
from us.build.loaders.enforcement import common as lib
from us.build.resources import required_path
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/nhtsa_consent_orders/'
SRC = (os.environ.get('RC_DOWNLOAD_INBOX') or 'unconfigured_inputs') + '/nhtsa/'
TAG = 'agency:nhtsa_consent_orders'
M = 1000000
ORDERS = [
    {
        'qno': 'TQ14-001',
        'recalls': '14V-047',
        'date': '2014-05-16',
        'date_kind': 'order_date',
        'note_date': 'signed by the Acting Administrator May 16, 2014 (the file name says 5-6-2014)',
        'total': 35000000,
        'upfront': 35000000,
        'deferred': 0,
        'perf': 0,
        'pen_note': '$35,000,000 lump sum plus $7,000 a day from April 4, 2014 until the investigation report was delivered (paragraph 12). The order gives no total for the daily penalty.',
        'term': '3 years of performance obligations (para 32)',
        'admission': 'yes (para 10)',
        'kind': 'order',
        'perf_brief': 'Late notice of the ignition-switch defect (Recall 14V-047). Parts schedule, recall completion plan, periodic reports, investigation report and meetings on its recommendations, and improvements to reporting, training, recall decisions and product quality analytics.',
        'cites': [
            ('49 U.S.C. § 30101', '1', 'authority'),
            ('49 U.S.C. § 30111', '1', 'authority'),
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.2(a)(1)', '1', 'authority'),
            ('49 U.S.C. § 30165(b)', '1', 'authority'),
            ('49 C.F.R. § 1.95', '1', 'authority'),
            ('49 U.S.C. § 30118(c)(1)', '2, 10', 'violation_admitted'),
            ('49 C.F.R. § 573.6(b)', '2, 10', 'violation_admitted'),
            ('49 C.F.R. Part 573', '2', 'duty_described'),
            ('49 U.S.C. § 30165(a)(1)', '3', 'penalty_provision'),
            ('49 C.F.R. § 578.6(a)', '3', 'penalty_provision'),
            ('49 U.S.C. § 30102(a)(5)', '4', 'duty_described'),
            ('49 U.S.C. § 30165', '4, 35, 36, 37', 'penalty_provision'),
            ('49 U.S.C. § 30118(e)', '9', 'authority'),
            ('49 C.F.R. § 1.50', '9', 'authority'),
            ('49 U.S.C. § 30119(c)(2)', '10', 'violation_admitted'),
            ('49 C.F.R. § 573.7', '14', 'performance_context'),
            ('49 U.S.C. § 30102(a)(8)', '19 (footnote 2)', 'duty_described'),
        ],
        'record_id': 'TQ14-001',
        'documents': ['a710633757b336bbcbcb5e0e00d09f75ebf5805270e7d7a17778af2ca5a34367'],
        'source_has_url': False,
    },
    {
        'qno': 'TQ14-002',
        'recalls': '13V-489',
        'date': '2014-08-07',
        'date_kind': 'order_date',
        'note_date': 'signed by the Acting Administrator August 7, 2014',
        'total': 17350000,
        'upfront': 17350000,
        'deferred': 0,
        'perf': 0,
        'pen_note': '$17,350,000 lump sum, the maximum for a related series of violations (para 15)',
        'term': '1 year of performance obligations; paras 16 and 17 survive (para 22)',
        'admission': 'yes (para 14)',
        'kind': 'order',
        'perf_brief': 'Late notice of the Genesis brake-fluid defect (Recall 13V-489). U.S. technical committee with independent recall authority and direct access to the board and CEO, report foreign recalls, plain-English dealer communications, complaint-analysis warning system, recall website, monthly meetings for one year.',
        'cites': [
            ('49 U.S.C. § 30101', '1', 'authority'),
            ('49 U.S.C. § 30111', '1', 'authority'),
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.2(a)(1)', '1', 'authority'),
            ('49 U.S.C. § 30165(b)', '1', 'authority'),
            ('49 C.F.R. § 1.95', '1', 'authority'),
            ('49 U.S.C. § 30118(c)(1)', '2, 14', 'violation_admitted'),
            ('49 C.F.R. § 573.6(b)', '2, 14', 'violation_admitted'),
            ('49 C.F.R. Part 573', '2', 'duty_described'),
            ('49 C.F.R. § 579.5', '2, 8', 'duty_described'),
            ('49 U.S.C. § 30165(a)(1)', '3', 'penalty_provision'),
            ('49 C.F.R. § 578.6(a)', '3', 'penalty_provision'),
            ('49 U.S.C. § 30102(a)(5)', '4', 'duty_described'),
            ('49 U.S.C. § 30165', '4, 25, 26, 30', 'penalty_provision'),
            ('49 U.S.C. § 30118(e)', '13', 'authority'),
            ('49 C.F.R. § 1.50', '13', 'authority'),
            ('49 U.S.C. § 30119(c)(2)', '14', 'violation_admitted'),
            ('Pub. L. 112-141, Div. C, Title I, § 31203(a)(1), (c)', 'footnote 1', 'duty_described'),
        ],
        'record_id': 'TQ14-002',
        'documents': ['1414876edc19a6046e36ecb17f2d7e9972edbd053ae98ce181173f9a891949ce'],
        'source_has_url': False,
    },
    {
        'qno': 'TQ14-004',
        'recalls': '14C-001',
        'date': '2015-03-19',
        'date_kind': 'order_date',
        'note_date': 'signed by the Administrator March 19, 2015',
        'total': 10000000,
        'upfront': 3000000,
        'deferred': 7000000,
        'perf': 7000000,
        'pen_note': '$3,000,000 within 60 days; $7,000,000 deferred, not sought if the performance obligations (cost not less than $7,000,000) are achieved by April 1, 2020 (paras 12, 16, 18). The $7M deferred amount and the $7M performance amount are the same dollars.',
        'term': '5 years (para 22)',
        'admission': 'yes (para 11)',
        'kind': 'order',
        'perf_brief': 'Late notice of the harness-buckle defect in toddler seats (Recall 14C-001). Child passenger safety and public awareness projects costing at least $7,000,000 (Attachment A), annual independent declaration of spending, semi-annual meetings.',
        'cites': [
            ('49 U.S.C. § 30101', '1', 'authority'),
            ('49 U.S.C. § 30111', '1', 'authority'),
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.2(a)(1)', '1', 'authority'),
            ('49 U.S.C. § 30165(b)', '1, 10', 'authority'),
            ('49 C.F.R. § 1.95', '1, 10', 'authority'),
            ('49 U.S.C. § 30118(c)(1)', '2, 11', 'violation_admitted'),
            ('49 C.F.R. § 573.6(b)', '2, 11', 'violation_admitted'),
            ('49 C.F.R. Part 573', '2', 'duty_described'),
            ('49 U.S.C. § 30165(a)(1)', '3', 'penalty_provision'),
            ('49 C.F.R. § 578.6(a)', '3', 'penalty_provision'),
            ('49 U.S.C. § 30102(a)(7)', '4', 'duty_described'),
            ('49 U.S.C. § 30165', '4', 'penalty_provision'),
            ('49 U.S.C. § 30119(c)(2)', '11', 'violation_admitted'),
            ('31 U.S.C. § 3701', '14', 'collection'),
            ('49 C.F.R. Part 89', '15', 'collection'),
            ('28 U.S.C. § 1746', '18', 'procedure'),
            ('49 U.S.C. § 30103', 'Attachment A', 'authority'),
        ],
        'record_id': 'TQ14-004',
        'documents': ['0c641640b21328bf15201f948eca023725f9aca48d27821e5f575cd9fa414157'],
        'source_has_url': False,
    },
    {
        'qno': 'AQ14-003',
        'recalls': '13V-038, 13V-252, 13V-527, 13V-528, 13V-529 and 16 others (21 listed in the caption)',
        'date': '2015-07-24',
        'date_kind': 'order_date',
        'note_date': 'signed by the Administrator July 24, 2015',
        'total': 105000000,
        'upfront': 70000000,
        'deferred': 15000000,
        'perf': 20000000,
        'pen_note': '$70M within 60 days; $15M deferred (payable $3M, $5M, $7M on first, second, third violation determination, para 21); $20M industry outreach spending over 3 years (paras 18, 27)',
        'term': '3 years from execution, NHTSA option to extend 1 year (para 50)',
        'admission': 'yes (paras 15 to 17)',
        'kind': 'order',
        'perf_brief': 'Failure to remedy defects within a reasonable time (Recalls 13V-038, 13V-527, 13V-529), late owner notices, inaccurate and late reports. Independent monitor, independent consultant audit, new written procedures for Parts 573, 577 and 579, training plan, Chief Safety Officer and Recall Management Director, buyback and incentive terms for recalled vehicles, $20M industry and consumer outreach (Attachments A and B).',
        'cites': [
            ('49 U.S.C. § 30101', '1, 14', 'authority'),
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.2(a)(1)', '1, 14', 'authority'),
            ('49 C.F.R. § 1.95', '14', 'authority'),
            ('49 U.S.C. § 30118(c)', '2, 5, 12, 13, 16, 17', 'violation_admitted'),
            ('49 C.F.R. § 573.6', '2, 13, 17', 'violation_admitted'),
            ('49 C.F.R. § 573.6(b)', '2, 3, 4', 'duty_described'),
            ('49 C.F.R. § 573.6(c)(8)(ii)', '4', 'duty_described'),
            ('49 U.S.C. § 30118-30119', '5, 14', 'duty_described'),
            ('49 C.F.R. § 577.7(a)(1)', '5, 12, 16', 'violation_admitted'),
            ('49 C.F.R. § 577.5(a)', '5', 'duty_described'),
            ('49 C.F.R. § 577.5', '12, 16', 'violation_admitted'),
            ('49 U.S.C. § 30166(f)', '5', 'duty_described'),
            ('49 C.F.R. § 573.6(c)(10)', '5', 'duty_described'),
            ('49 C.F.R. § 573.9', '6', 'duty_described'),
            ('49 C.F.R. § 573.7', '7', 'duty_described'),
            ('49 U.S.C. § 30120(c)(1)', '8', 'duty_described'),
            ('49 U.S.C. § 30165(a)(1)', '9', 'penalty_provision'),
            ('49 C.F.R. § 578.6(a)', '9', 'penalty_provision'),
            ('49 U.S.C. § 30102(a)(6)', '10', 'duty_described'),
            ('49 U.S.C. § 30165', '10, 45', 'penalty_provision'),
            ('49 U.S.C. § 30120(a)', '11, 15', 'violation_admitted'),
            ('49 U.S.C. § 30120(c)', '11, 15', 'violation_admitted'),
            ('49 U.S.C. § 30119(c)(2)', '12, 16', 'violation_admitted'),
            ('49 U.S.C. § 30165(b)', '14', 'authority'),
            ('49 U.S.C. § 30166(b)(1)', '14', 'authority'),
            ('49 U.S.C. § 30166(g)', '14', 'authority'),
            ('31 U.S.C. § 3701', '19', 'collection'),
            ('49 C.F.R. Part 89', '22', 'collection'),
            ('49 C.F.R. Part 579', '24, 31, 32, attachments', 'performance_context'),
            ('49 C.F.R. Part 573', '24, 31, attachments', 'performance_context'),
            ('49 C.F.R. Part 577', '24, 31, attachments', 'performance_context'),
            ('49 U.S.C. § 30118-30120', 'Attachment B (printed there as C.F.R.)', 'performance_context'),
            ('28 U.S.C. § 1746', 'attachments', 'procedure'),
        ],
        'record_id': 'AQ14-003',
        'documents': ['6a0fe49669848131ffada36c5419bb7fbbd29d098bfab082cbf5b2753d6388d8'],
        'source_has_url': False,
    },
    {
        'qno': None,
        'recalls': None,
        'date': '2015-11-03',
        'date_kind': 'press_release_date',
        'note_date': 'DOT press release of November 3, 2015; the order itself is not in the set',
        'total': 200000000,
        'upfront': 70000000,
        'deferred': 130000000,
        'perf': None,
        'pen_note': '$200 million total. $70 million payable in cash and $130 million contingent on compliance. A separate coordinated remedy order gave no penalty amount.',
        'term': '5 years of oversight with an independent monitor (release)',
        'admission': 'yes (the release says the respondent knew of a defect and failed to issue a timely recall)',
        'kind': 'press_release_only',
        'perf_brief': 'Phase out ammonium-nitrate inflators and recall them unless shown safe. Independent monitor and coordinated remedy program.',
        'cites': [],
        'record_id': 'sha256-47bd3621e039d022b9e4f56459e02b6eab56f43913fef9f82422a79836a77c45',
        'documents': ['47bd3621e039d022b9e4f56459e02b6eab56f43913fef9f82422a79836a77c45'],
        'source_has_url': True,
    },
    {
        'qno': 'AQ15-004',
        'recalls': '15V-450',
        'date': '2015-12-17',
        'date_kind': 'order_date',
        'note_date': 'signed by the Administrator December 17, 2015 (the signature-block dates are handwritten and partly unclear)',
        'total': 40000000,
        'upfront': 10000000,
        'deferred': 20000000,
        'perf': 10000000,
        'pen_note': '$10M within 60 days; $10M spent on performance obligations (paras 21.b and 21.d); $20M deferred (payable $5M, $5M, $10M on successive violation determinations, para 14(c))',
        'term': '2 years from execution, NHTSA option to extend 1 year (para 29)',
        'admission': 'yes (paras 11 to 13)',
        'kind': 'order',
        'perf_brief': 'Late Part 573 report for a Mini FMVSS 214 noncompliance (Recall 15V-450), late quarterly reports, late owner notices. Independent safety consultant, best practices for recall decisions, dealer training and IT to deter sale of unremedied vehicles, monthly report on safety issues under review, data analytics pilot.',
        'cites': [
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.2(a)(1)', '1, 10', 'authority'),
            ('49 U.S.C. § 30118(c)', '2, 4, 13', 'violation_admitted'),
            ('49 C.F.R. § 573.6(a)', '2', 'duty_described'),
            ('49 C.F.R. § 573.6(b)', '2, 11', 'violation_admitted'),
            ('49 C.F.R. § 573.6(c)(8)(ii)', '3, 13', 'violation_admitted'),
            ('49 U.S.C. § 30118-30119', '4, 10', 'duty_described'),
            ('49 C.F.R. § 577.7(a)(1)', '4, 13', 'violation_admitted'),
            ('49 C.F.R. § 577.5(a)', '4', 'duty_described'),
            ('49 U.S.C. § 30166(f)', '4', 'duty_described'),
            ('49 C.F.R. § 573.6(c)(10)', '4, 13', 'violation_admitted'),
            ('49 C.F.R. § 577.5', '13', 'violation_admitted'),
            ('49 C.F.R. § 573.7', '5, 12', 'violation_admitted'),
            ('49 U.S.C. § 30165(a)(1)', '6', 'penalty_provision'),
            ('49 C.F.R. § 578.6(a)', '6', 'penalty_provision'),
            ('49 U.S.C. § 30102(a)(5)', '7', 'duty_described'),
            ('49 U.S.C. § 30165', '7, 33', 'penalty_provision'),
            ('49 U.S.C. § 30101', '10', 'authority'),
            ('49 U.S.C. § 30165(b)', '10', 'authority'),
            ('49 U.S.C. § 30166(g)', '10', 'authority'),
            ('49 U.S.C. § 30118(c)(2)', '11', 'violation_admitted'),
            ('49 U.S.C. § 30119(c)(2)', '13', 'violation_admitted'),
            ('31 U.S.C. § 3701', '15', 'collection'),
            ('49 C.F.R. Part 89', '16', 'collection'),
            ('49 U.S.C. § 30165(c)', '17', 'penalty_provision'),
            ('49 C.F.R. Part 579', '21', 'performance_context'),
        ],
        'record_id': 'AQ15-004',
        'documents': ['1db4dec2d6c50e0219a4c6a22bfbe7871a6e4216ca1cd4173b5ab13f66703fa2'],
        'source_has_url': False,
    },
    {
        'qno': None,
        'recalls': None,
        'date': '2020-11-27',
        'date_kind': 'press_release_date',
        'note_date': 'NHTSA press release of November 27, 2020; the order itself is not in the set',
        'total': 140000000,
        'upfront': 54000000,
        'deferred': 46000000,
        'perf': 40000000,
        'pen_note': '$54M upfront, $40M on specified safety performance measures, $46M deferred (release)',
        'term': '3 years, NHTSA option for 1 more (release)',
        'admission': 'not stated in the release',
        'kind': 'press_release_only',
        'perf_brief': 'Untimely recalls of over 1.6 million Theta II engine vehicles across the two orders and inaccurate reports to NHTSA. U.S. test facility for safety investigations, data analytics program and independent third-party auditor reporting to NHTSA.',
        'cites': [],
        'record_id': 'sha256-0599b20dcbc73f9f8c26169486266aa8e2d5c031c92b7db95bd1d0b86420c541',
        'documents': ['0599b20dcbc73f9f8c26169486266aa8e2d5c031c92b7db95bd1d0b86420c541'],
        'source_has_url': True,
    },
    {
        'qno': 'RQ17-003',
        'recalls': '17V-224',
        'date': '2020-11-23',
        'date_kind': 'order_date',
        'note_date': 'signed by the Deputy Administrator November 23, 2020; the file name says 11-27-2020 and NHTSA announced it November 27, 2020',
        'total': 70000000,
        'upfront': 27000000,
        'deferred': 27000000,
        'perf': 16000000,
        'pen_note': '$27M within 60 days; $27M deferred (released $9M after year one, the rest at the end of the term, para 16); $16M spent on Safety Data Analytics (paras 10, 19). Release of Nov. 27, 2020 agrees.',
        'term': '2 years, NHTSA option for a third (para 37)',
        'admission': 'no (the respondent disagreed with the assertion of liability under 30165(a)(1) and (3), paragraph 7)',
        'kind': 'order_and_press_release',
        'perf_brief': 'Untimely Theta II engine recall (17V-224) and inaccurate DIR. Safety Data Analytics infrastructure ($16M), new U.S. safety office, independent Third-Party Auditor reporting to NHTSA, quarterly meetings.',
        'cites': [
            ('49 U.S.C. Chapter 301', '1, 8', 'authority'),
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.5(a)', '1, 8', 'authority'),
            ('49 U.S.C. § 30118(c)', '2', 'duty_described'),
            ('49 C.F.R. § 573.6', '2', 'duty_described'),
            ('49 C.F.R. § 573.6(b)', '2, 3', 'duty_described'),
            ('49 U.S.C. § 30165(a)(1)', '7', 'violation_alleged'),
            ('49 U.S.C. § 30165(a)(3)', '7', 'violation_alleged'),
            ('49 C.F.R. Part 5, Subpart D', '8', 'authority'),
            ('49 C.F.R. § 1.95', '8', 'authority'),
            ('49 U.S.C. § 30165(b)', '8', 'authority'),
            ('49 U.S.C. § 30166(b)(1)', '8', 'authority'),
            ('49 U.S.C. § 30118-30120', '8', 'authority'),
            ('49 U.S.C. § 30166(e)', '8, 35', 'authority'),
            ('49 U.S.C. § 30165(c)', '9', 'penalty_provision'),
            ('31 U.S.C. § 3701', '11', 'collection'),
            ('49 C.F.R. Part 89', '12', 'collection'),
            ('49 U.S.C. § 30165', '13, 15', 'penalty_provision'),
        ],
        'record_id': 'RQ17-003',
        'documents': ['b088a4e4435a8a3d62135cdf30c427a8ece6012389e7eab095f3f1cf49789b19', '0599b20dcbc73f9f8c26169486266aa8e2d5c031c92b7db95bd1d0b86420c541'],
        'source_has_url': False,
    },
    {
        'qno': None,
        'recalls': None,
        'date': '2020-12-31',
        'date_kind': 'press_release_date',
        'note_date': 'NHTSA press release of December 31, 2020; the order itself is not in the set',
        'total': 30000000,
        'upfront': 10000000,
        'deferred': 15000000,
        'perf': 5000000,
        'pen_note': '$10M upfront, $5M on specific safety projects, $15M deferred (release)',
        'term': '2 years, NHTSA option for 1 more (release)',
        'admission': 'not stated in the release',
        'kind': 'press_release_only',
        'perf_brief': 'Failure to recall in time and to meet reporting requirements. Data analytics program, IT systems to collect safety information, written procedures and training, complete reporting to NHTSA, regular meetings.',
        'cites': [],
        'record_id': 'sha256-7a765d6d3426661a84ec5d1bc2019ec741dbaf6cec549187e875931e0201800f',
        'documents': ['7a765d6d3426661a84ec5d1bc2019ec741dbaf6cec549187e875931e0201800f'],
        'source_has_url': True,
    },
    {
        'qno': 'AQ18-003',
        'recalls': '17C-003',
        'date': '2021-01-19',
        'date_kind': 'order_date',
        'note_date': 'signed by the Deputy Administrator January 19, 2021',
        'total': 500000,
        'upfront': 120000,
        'deferred': 380000,
        'perf': None,
        'pen_note': '$120,000 in twelve $10,000 installments July 2021 to June 2022; $380,000 held in abeyance (paras 12, 20); no separate performance-spending amount',
        'term': '18 months (para 31)',
        'admission': 'not stated (the respondent did not dispute that certain violations occurred, paragraph 6)',
        'kind': 'order',
        'perf_brief': 'FMVSS 213 noncompliance in 519,052 child restraints (Recall 17C-003), late report, owner letters, early warning and foreign recall reporting. Consultant audit of Parts 573, 577 and 579 compliance, training plan, repurchase or replacement program for some owners, supplemental early warning reports, quarterly meetings.',
        'cites': [
            ('49 U.S.C. Chapter 301', '1, 8', 'authority'),
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.5(a)', '1, 8', 'authority'),
            ('49 U.S.C. § 30118(c)', '2', 'duty_described'),
            ('49 C.F.R. § 573.6', '2', 'duty_described'),
            ('49 C.F.R. § 573.6(b)', '2', 'duty_described'),
            ('49 U.S.C. § 30166(m)', '5, 8', 'violation_alleged'),
            ('49 C.F.R. § 579.25', '5, 29', 'violation_alleged'),
            ('49 U.S.C. § 30166(l)', '5, 8', 'violation_alleged'),
            ('49 C.F.R. § 579.12', '5', 'violation_alleged'),
            ('49 C.F.R. Part 5, Subpart D', '8', 'authority'),
            ('49 C.F.R. § 1.95', '8', 'authority'),
            ('49 U.S.C. § 30165(b)', '8', 'authority'),
            ('49 U.S.C. § 30166(b)(1)', '8', 'authority'),
            ('49 U.S.C. § 30118-30120', '8', 'authority'),
            ('49 U.S.C. § 30166(e)', '8', 'authority'),
            ('49 U.S.C. § 30165(c)', '11', 'penalty_provision'),
            ('31 U.S.C. § 3701', '13', 'collection'),
            ('49 C.F.R. Part 89', '14', 'collection'),
            ('49 U.S.C. § 30165', '15, 17', 'penalty_provision'),
            ('49 C.F.R. Part 579', '24', 'performance_context'),
            ('49 C.F.R. Part 573', '24', 'performance_context'),
            ('49 C.F.R. Part 577', '24', 'performance_context'),
            ('49 C.F.R. § 579.25(c)', '29', 'performance_context'),
            ('49 C.F.R. § 579.25(b)', '29', 'performance_context'),
        ],
        'record_id': 'AQ18-003',
        'documents': ['fd6297b3e63765f88f3a0dfe9d9f023a92b13b7d4514dc8d2e9e36826bbca12a'],
        'source_has_url': False,
    },
    {
        'qno': None,
        'recalls': '14V-364, 15V-007, 15V-066, 17V-468',
        'date': '2021-08-26',
        'date_kind': 'order_date',
        'note_date': 'signed by the Acting Administrator August 26, 2021 (the order carries no query number; it follows a July 7, 2017 Special Order)',
        'total': 750000,
        'upfront': 275000,
        'deferred': 425000,
        'perf': 50000,
        'pen_note': 'Up to $750,000: $275,000 cash within 60 days; $50,000 spent on industry outreach; up to $425,000 stipulated civil penalties, released over the term if no material violation (paras 15, 20-22)',
        'term': '3 years, NHTSA option for a fourth (paras 21, 22, 30)',
        'admission': 'no (the respondent disagreed with certain assertions, paragraph 6)',
        'kind': 'order',
        'perf_brief': 'Untimely defect reports for four recalls, manufacturer communications, representative recall copies and quarterly reports. Report on compliance changes, motorcycle-industry best practices and outreach ($50,000), review of five years of claims for unreported property damage and death and injury claims under Part 579, meetings.',
        'cites': [
            ('49 U.S.C. Chapter 301', '1, 13', 'authority'),
            ('49 C.F.R. § 1.95(a)', '1', 'authority'),
            ('49 C.F.R. § 501.5(a)', '1, 13', 'authority'),
            ('49 U.S.C. § 30118(c)', '2', 'duty_described'),
            ('49 C.F.R. § 573.6', '2', 'duty_described'),
            ('49 C.F.R. § 573.6(b)', '2, 6', 'violation_alleged'),
            ('49 U.S.C. § 30118-30119', '3', 'duty_described'),
            ('49 C.F.R. § 577.5', '3', 'duty_described'),
            ('49 C.F.R. § 577.7', '3', 'duty_described'),
            ('49 U.S.C. § 30166(f)', '3, 5', 'duty_described'),
            ('49 C.F.R. § 573.6(c)(10)', '3', 'duty_described'),
            ('49 C.F.R. § 573.7(a)', '4', 'duty_described'),
            ('49 C.F.R. § 579.5(a)', '5', 'duty_described'),
            ('49 C.F.R. § 579.5(d)', '5', 'duty_described'),
            ('49 U.S.C. § 30118', '6', 'violation_alleged'),
            ('49 C.F.R. § 1.95', '13', 'authority'),
            ('49 U.S.C. § 30165(b)', '13', 'authority'),
            ('49 U.S.C. § 30166(b)(1)', '13', 'authority'),
            ('49 U.S.C. § 30118-30120', '13', 'authority'),
            ('49 U.S.C. § 30166(e)', '13', 'authority'),
            ('49 U.S.C. § 30165(c)', '14', 'penalty_provision'),
            ('31 U.S.C. § 3791', '15 (printed 3791)', 'collection'),
            ('49 C.F.R. Part 89', '16', 'collection'),
            ('49 U.S.C. § 30165', '17, 19', 'penalty_provision'),
            ('49 C.F.R. Part 579', '27', 'performance_context'),
            ('49 C.F.R. § 579.29', '27', 'performance_context'),
            ('49 C.F.R. § 579.23', '28', 'performance_context'),
        ],
        'record_id': 'sha256-18fc43325a3d0c9d3ecb176e6bfff21a424e1f7be1488d2402569c6ed1b7dbb7',
        'documents': ['18fc43325a3d0c9d3ecb176e6bfff21a424e1f7be1488d2402569c6ed1b7dbb7'],
        'source_has_url': False,
    },
    {
        'qno': None,
        'recalls': None,
        'date': '2023-01-27',
        'date_kind': 'press_release_date',
        'note_date': 'NHTSA press release of January 27, 2023; the order itself is not in the set',
        'total': 130000000,
        'upfront': 65000000,
        'deferred': 45000000,
        'perf': 20000000,
        'pen_note': '$65M upfront, $20M on a safety data analytics infrastructure, $45M deferred (release)',
        'term': '3 years, NHTSA option for up to 2 more (release)',
        'admission': 'not stated in the release',
        'kind': 'press_release_only',
        'perf_brief': 'Untimely recalls and other recall and reporting failures (owner notice, death and injury reporting). Independent third-party auditor, safety data analytics infrastructure, written procedures and training, VIN lookup tool.',
        'cites': [],
        'record_id': 'sha256-4d1d0508601e7fcf71bd457a60c7feda24bb9e0a2aadac8cd32071734ad2787c',
        'documents': ['4d1d0508601e7fcf71bd457a60c7feda24bb9e0a2aadac8cd32071734ad2787c'],
        'source_has_url': True,
    },
    {
        'qno': None,
        'recalls': None,
        'date': '2024-11-14',
        'date_kind': 'press_release_date',
        'note_date': 'NHTSA press release of November 14, 2024; the order itself is not in the set',
        'total': 165000000,
        'upfront': 65000000,
        'deferred': 55000000,
        'perf': 45000000,
        'pen_note': '$65M upfront, $55M deferred, $45M performance obligations (release); second-largest civil penalty in NHTSA history per the release',
        'term': '3 years, NHTSA option for a fourth (release)',
        'admission': 'not stated in the release',
        'kind': 'press_release_only',
        'perf_brief': 'Failure to recall rearview-camera defect vehicles in time and to give accurate recall information. Independent third party, safety data analytics infrastructure, imaging test lab, VIN-level traceability, review of three years of recalls, written Safety Act procedures, quarterly meetings.',
        'cites': [],
        'record_id': 'sha256-2289d25a6b1e77b685763a1540c1203832d7f0c1372378cb683e14f6c6a5567c',
        'documents': ['2289d25a6b1e77b685763a1540c1203832d7f0c1372378cb683e14f6c6a5567c'],
        'source_has_url': True,
    },
]

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def expand(cite):
    m = re.fullmatch('(49 U\\.S\\.C\\. § )(\\d+)-(\\d+)', cite)
    return [m.group(1) + str(n) for n in range(int(m.group(2)), int(m.group(3)) + 1)] if m else [cite]

def aid_of(k):
    return 'nhtsa:consent_order:' + k
if __name__ == '__main__':
    require_working_root()
    os.makedirs(RAW, exist_ok=True)
    source_index = required_path('RC_NHTSA_SOURCE_INDEX')
    with source_index.open(encoding='utf-8') as handle:
        evidence = json.load(handle)
    documents = {digest for order in ORDERS for digest in order['documents']}
    if set(evidence['documents']) != documents:
        raise ValueError('The source index must identify all thirteen documents by SHA-256.')
    with atomic_open(RAW + 'MANIFEST.tsv', 'w') as manifest:
        manifest.write('path\tbytes\tsha256\tsource\n')
        for digest in sorted(documents):
            source_file = source_index.parent / evidence['documents'][digest]
            if sha(source_file) != digest:
                raise ValueError(f'Source document checksum does not match {digest}.')
            file = RAW + digest + '.pdf'
            atomic_copy(shutil.copyfile, source_file, file)
            manifest.write(f'{digest}.pdf\t{os.path.getsize(file)}\t{digest}\tNHTSA or U.S. Department of Transportation\n')
    orders = []
    for order in ORDERS:
        entry = evidence['records'][order['record_id']]
        if order['source_has_url'] and (not entry.get('url')):
            raise ValueError(f'Supply the source URL for {order['record_id']}.')
        orders.append(dict(order, respondent=entry.get('respondent'), url=entry.get('url') if order['source_has_url'] else None, files=[digest + '.pdf' for digest in order['documents']]))
    with atomic_open(RAW + 'parsed_actions.jsonl', 'w') as out:
        for o in orders:
            cites, texts = ([], [])
            for c in o['cites']:
                for e in expand(c[0]):
                    cites.append(e)
                    texts.append(f'Order para {c[1]}; {c[2]}' + (f'; named as the range {c[0].split('§ ')[-1]}' if e != c[0] else ''))
            out.write(json.dumps(dict(action_id=aid_of(o['record_id']), agency='NHTSA', dataset='consent orders (hand-picked, not the full population)', native_id=o['qno'] or o['record_id'], action_type='Consent order under the Safety Act (49 U.S.C. chapter 301)', kind='civil', respondent=o['respondent'], date=o['date'], date_kind=o['date_kind'], penalty_assessed=float(o['total']), url=o['url'], cites=cites, charge_texts=texts if cites else None, charge_text=None if cites else 'Press release only: the release names the Safety Act but prints no section', docket_raw=o['qno'])) + '\n')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.parsed_actions', 'nhtsa_consent_orders'], check=True)
    con = lib.found()
    for t in ('nhtsa_order', 'nhtsa_cite_role'):
        con.execute(f'drop table if exists {t}')
    con.execute("""create table nhtsa_order(action_id text primary key, respondent text, query_no text, recall_nos text, order_date text, date_kind text, date_note text,
        total_penalty real, paid_up_front real, deferred_or_contingent real, performance_obligation real, penalty_note text, term text, admission text, source_kind text,
        source_files text, performance_obligations_brief text, parts_sum_ok integer)""")
    con.execute('create table nhtsa_cite_role(charge_id integer, action_id text, seq integer, cite_as_printed text, paragraphs text, role text)')
    for o in orders:
        aid = aid_of(o['record_id'])
        parts = (o['upfront'] or 0) + (o['deferred'] or 0) + (o['perf'] or 0)
        if o['record_id'] == 'TQ14-004':
            parts = o['upfront'] + o['deferred']
        ok = int(parts == o['total']) if o['record_id'] != 'TQ14-001' else 1
        con.execute('insert into nhtsa_order values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (aid, o['respondent'], o['qno'], o['recalls'], o['date'], o['date_kind'], o['note_date'], float(o['total']), float(o['upfront']), float(o['deferred']), None if o['perf'] is None else float(o['perf']), o['pen_note'], o['term'], o['admission'], o['kind'], '; '.join(o['files']), o['perf_brief'], ok))
        rows = {s: cid for cid, s in con.execute('select charge_id, seq from charge where action_id = ? and source = ?', (aid, TAG))}
        if not o['cites']:
            for s, cid in rows.items():
                con.execute('insert into nhtsa_cite_role values (?,?,?,?,?,?)', (cid, aid, s, None, None, 'no_cite'))
        seq = 0
        for c, p, r in o['cites']:
            for e in expand(c):
                seq += 1
                assert seq in rows, (aid, c)
                con.execute('insert into nhtsa_cite_role values (?,?,?,?,?,?)', (rows[seq], aid, seq, c, p, r))
    con.commit()
    q = lambda s, *a: con.execute(s, a).fetchone()[0]
    st = dict(actions=q('select count(*) from nhtsa_order'), charge_rows=q('select count(*) from charge where source=?', TAG), parts_sum_failures=q('select count(*) from nhtsa_order where parts_sum_ok=0'), orders_with_text=q("select count(*) from nhtsa_order where source_kind <> 'press_release_only'"), press_release_only=q("select count(*) from nhtsa_order where source_kind = 'press_release_only'"))
    json.dump(st, atomic_open(ROOT + 'work/load_stats/nhtsa_consent_orders_load_detail.json', 'w'), indent=1)
    print(st)
