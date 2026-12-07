"""Build citation crosswalks and explain their matching methods from enforcement records and published rules."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.loaders.enforcement import common as lib

def main():
    con = lib.found()
    con.executescript("""
delete from statute_cite_crosswalks;



insert into statute_cite_crosswalks select statute_printed, source_id, statute_id, statute_sub, statute_method, count(*) from charges
  where statute_printed is not null group by statute_printed, source_id, statute_id, statute_sub, statute_method
  order by source_id, statute_printed;
delete from cfr_cite_crosswalks;
insert into cfr_cite_crosswalks select cfr_printed, source_id, cfr_part_id, cfr_section_id, cfr_paragraph, cfr_method, count(*) from charges
  where cfr_printed is not null group by cfr_printed, source_id, cfr_part_id, cfr_section_id, cfr_paragraph, cfr_method
  order by source_id, cfr_printed;
""")
    M = [
        ('statute_cite_crosswalk', 'exact', 'the cited section is a statute node in the store (us:usc:<title>:<section>)'),
        ('statute_cite_crosswalk', 'prefix_subsection', 'FJC-style cite with a subsection run on (922G, 841A=CD); the longest store section that prefixes it, subsection kept in statute_sub'),
        ('statute_cite_crosswalk', 'exact_stub', 'matches a statute node that is a store stub (known only from prosecution or other data; no text, no verdict)'),
        ('statute_cite_crosswalk', 'prefix_subsection_stub', 'as prefix_subsection, but the matched node is a store stub'),
        ('statute_cite_crosswalk', 'ambiguous_lettered_section', 'FJC cite like 18:1028A where the store holds both 1028A and 1028: read as the lettered section (1028A), but it could be 1028(a). Also an FJC cite with no letter (18:2339) where the store holds lettered sections of that number with text (2339A to 2339D): the letter may have been lost. The FJC offense code does not tell the sections apart (the same code for 18:2339, 2339A and 2339B; for 2252 and 2252A)'),
        ('statute_cite_crosswalk', 'paragraph_only_in_store', 'the store holds the cited section only as one paragraph node (us:usc:15:1639e(k)) and no section node; that node is taken'),
        ('statute_cite_crosswalk', 'paragraph_only_stub', 'as paragraph_only_in_store, but the matched node is a store stub'),
        ('statute_cite_crosswalk', 'several_paragraph_nodes', 'the store holds the cited section only as several paragraph nodes and no section node; not resolved'),
        ('statute_cite_crosswalk', 'constructed_not_in_store', 'id built from the cite by the store convention; no such statute node in the store (kept so later store versions can join). What the records show it was: table cited_ids_not_in_rules (resolve_citations.py)'),
        ('statute_cite_crosswalk', 'lookalike_character', 'the letter l read for the digit 1 or back (28 U.S.C. 139l -> 1391, 15 U.S.C. 16921 -> 1692l); not applied when lettered sections of the corrected number exist (183l may be OCR 1831o)'),
        ('statute_cite_crosswalk', 'span_to_unit', 'the cite names a span of sections (7 U.S.C. 1-26; 12 U.S.C. 181-82 = 181 to 182); statute_id is the smallest chapter, subchapter or part holding both ends, never a whole title'),
        ('statute_cite_crosswalk', 'title_from_same_record', 'the section exists only under another title, which the same action or document also cites (5 U.S.C. 53(b) beside 15 U.S.C. 53(b) -> 15 U.S.C. 53); applied per record, and only when that record points to one title'),
        ('statute_cite_crosswalk', 'non_usc_title', 'FJC title that is not a U.S. Code title (18A, 50A, D.C. Code); no id'),
        ('statute_cite_crosswalk', 'several_provisions', 'case-law row names more than one provision for one CFR cite; statute not resolved'),
        ('statute_cite_crosswalk', 'wyoming_statute_id', 'Wyoming statute assimilated under 18 U.S.C. 13, id us-wy:wss:<title-chapter-section>'),
        ('statute_cite_crosswalk', 'act_section_not_usc', 'agency cites a section of its own act (Mine Act 104(a)), not a U.S. Code section; not resolved'),
        ('statute_cite_crosswalk', 'parenthesized_letter_is_section', 'A letter in parentheses is part of the statute section number when the Code prints it that way.'),
        ('cfr_cite_crosswalk', 'exact', 'the cited section is a cfr_section node in the store'),
        ('cfr_cite_crosswalk', 'stub_in_store', 'the id exists in the store only as a stub (referenced by a layer, no text, no verdict); treated as not in the map'),
        ('cfr_cite_crosswalk', 'suffix_trimmed', 'Remove a trailing letter when the rules database contains only the base section.'),
        ('cfr_cite_crosswalk', 'letter_trimmed', 'Use the base section when it is the only matching section in the federal rules. Keep letters in Securities and Exchange Commission rule numbers.'),
        ('cfr_cite_crosswalk', 'lookalike_character', 'a letter read for the digit it looks like (O, o for 0; l, I for 1; S for 5): 16 CFR 31O.3 -> 310.3; the one correction that names a node (cite_resolution.py, by lib.Ref at load and resolve_citations.py after)'),
        ('cfr_cite_crosswalk', 'subpart_cited', 'the cite names a subpart number as if it were a section (46 CFR 164.018 = subpart 164.018 of part 164); cfr_section_id is the cfr_subpart node'),
        ('cfr_cite_crosswalk', 'sec_rule_part', 'an SEC rule number under the wrong part of 17 CFR (275.10b-5 -> 240.10b-5, 240.102 -> 242.102); the rule number, with 10(b)-5 read as 10b-5, is a node in exactly one of parts 230, 240, 242, 270 and 275; cfr_part_id follows'),
        ('cfr_cite_crosswalk', 'dash_dropped', 'the dash of a rule number lost or read as a zero (17 CFR 240.13a1 -> 240.13a-1, 240.10b05 -> 240.10b-5)'),
        ('cfr_cite_crosswalk', 'span_to_unit', 'the cite names a span of sections (31 CFR 530.101-530.809); cfr_section_id is the smallest subpart or part holding both ends'),
        ('cfr_cite_crosswalk', 'constructed_not_in_store', 'id built from the cite; no such section in the store (removed, renumbered, or a cite error). What the records show it was: table cited_ids_not_in_rules (resolve_citations.py)'),
        ('cfr_cite_crosswalk', 'part_only', 'the source names only a CFR part; cfr_part_id set, no CFR section'),
        ('cfr_cite_crosswalk', 'removed_inferred_conduct_rule', 'The regulation link inferred from a release by keyword was withdrawn. The underlying release record is retained.'),
        ('cfr_cite_crosswalk', 'presidio_code_recoded_to_park_service', 'A Presidio Trust code recorded outside the district that contains the Presidio is linked to the matching National Park Service section.'),
        ('cfr_cite_crosswalk', 'presidio_code_outside_district', 'A Presidio Trust code recorded outside the district that contains the Presidio is left unresolved when there is no matching National Park Service section.'),
        ('cfr_cite_crosswalk', 'msha_part_recoded_to_twin', "MSHA: a citation on 30 CFR 56 (surface) at a mine MSHA types as underground, or on 57 (underground and its surface operations) at a surface mine or facility, where the other part holds the same rule (same number, texts sharing at least half their five-word phrases) and the mine's other citations that year are mostly on the other part: read as the same rule in the other part; cfr_printed keeps the printed standard (charge_doubts.py; a check of 30 found 29 cited under the wrong part, 1 undecided)"),
        ('cfr_cite_crosswalk', 'unparsed', 'cite text could not be parsed'),
        ('document_case', 'docket_number', 'docket number printed in the document (or its CourtListener docket) + court -> case_id by the numbering rule'),
        ('document_case', 'docket_number_unique_office', 'court numbers by office, the document gives no office, and only one office holds that number; medium confidence (a printed office that misses stays docket_not_in_index)'),
        ('document_case', 'ambiguous_office', 'court numbers by office, no office printed, several offices hold the number; not linked'),
        ('document_case', 'docket_before_index', 'docket year before 2010, the first docket year of the case index (lib.FIRST_DOCKET_YEAR); not linked'),
        ('document_case', 'docket_number_court_from_text', 'DOJ release with no court identified by the docket number alone: the text names exactly one federal district, and that court holds the number (by the numbering rule, or the one office holding it); medium confidence (release_links.py)'),
        ('document_case', 'docket_number_court_from_office', "DOJ release with no court identified by the docket number alone and no single district named: the issuing U.S. Attorney's Office's district, which holds the number; medium confidence (release_links.py)"),
        ('document_case', 'docket_number_office_from_text', 'court numbers by office, the printed number has no office, and the same number is printed elsewhere in the release with its office digit (2:19-cr-01143); high confidence (release_links.py)'),
        ('document_case', 'docket_number_office_from_division_code', 'When the court numbers cases by office and the release omits the office number, use the printed division code if the supplied court division mapping identifies one office. The link has medium confidence.'),
        ('document_case', 'docket_not_in_index', 'parsed but no such case in cases'),
        ('document_case', 'no_court_identified', "release prints a case number but its court could not be identified (the docket number is ambiguous, and neither the district named in the release nor the issuing office's district holds that number)"),
        ('document_case', 'not_a_district_docket', 'opinion docket is appellate, Supreme Court or otherwise not a district case number'),
        ('document_case', 'cluster_not_in_metadata', 'CourtListener cluster id not in the 2026-09-30 metadata'),
        ('document_case', 'no_courtlistener_id', 'source row has no CourtListener id'),
        ('statute_cite_crosswalk', 'mine_act_section_to_usc:<method>', "MSHA names the Mine Act section of the citation (104(a)); Mine Act sections 101-120 are 30 U.S.C. 811-830 (710 + section) and 301-318 are 861-878 (560 + section). The suffix is the store lookup result (exact, exact_stub, ...). From general knowledge of the Act's classification; headings checked for 814 and 820 only"),
        ('statute_cite_crosswalk', 'mine_act_section_not_mapped', 'Mine Act section outside 101-120 and 301-318; no statute id'),
        ('cfr_cite_crosswalk', 'part_subpart_code', 'EPA rule or violation code (charges.source_rule_code: SDWA RULE_CODE, RCRA violation type 262.A, an Air program code that names its part) mapped to a 40 CFR part, and to a subpart where the code names one (cfr_printed 40 CFR Part 141 Subpart Y); cfr_part_id set, no CFR section. The mapping comes from the supplied EPA code crosswalks, which the drinking water, hazardous waste and air violation loaders produce from agency extracts.'),
        ('cfr_cite_crosswalk', 'program_code_part', 'EPA Air program code (charges.source_rule_code: CAASIP, CAAPSD, CAATVP ...) mapped to the 40 CFR part its program sits in by the structure of the regulations (state plans 52, Title V 70, CFC 82); cfr_part_id set, no CFR section. The supplied air program crosswalk comes from the EPA air violation loader.'),
        ('cfr_cite_crosswalk', 'unmapped_code', 'EPA code (charges.source_rule_code) the code map does not map to a CFR part (RCRA XXS, PCR, FSS, FEA; SDWA rule 430; Air programs with no part); no CFR or statute link'),
        ('cfr_cite_crosswalk', 'epa_label_not_a_section', 'EPA ICIS-FE&C law-section code that is a label (OTHER, UNKNOWN, PARTD, TITLE5, the statute name alone: TSCA TSCA), neither a section nor a CFR part; the code is in charges.source_rule_code, no statute id, no CFR link'),
        ('statute_cite_crosswalk', 'epa_section_not_mapped', 'EPA law-section code names a section the crosswalk does not map (Medical Waste Tracking Act, CAA 157, RCRA 3020/3023, REFA, MCRBMA); no statute id'),
        ('cfr_cite_crosswalk', 'exact_tail_dropped', 'MSHA PART_SECTION carries a tail the store cannot use (77.403-ag, 77.403(a-g)); the section before the tail is exact in the store and the tail is dropped (cfr_printed keeps it)'),
        ('cfr_cite_crosswalk', 'stub_in_store_tail_dropped', 'as exact_tail_dropped, but the section is a store stub'),
        ('agency_action', 'review_commission_docket_not_linked', 'MSHA DOCKET_NO is a Federal Mine Safety and Health Review Commission docket (CENT 2003-326-M), not a federal court docket; kept in docket_printed, not linked'),
        ('agency_action', 'docket_number_state_unique', 'EPA DOJ_DOCKET_NMBR prints a district court docket (2:13-cv-02299); EPA names no court, so the court is the one civil case in cases with that year, number and type in a state where the case has a facility (and the printed office when several). Medium confidence; filing dates checked against FJC for the linked cases'),
        ('agency_action', 'doj_matter_number_not_a_court_docket', 'EPA DOJ_DOCKET_NMBR is a DOJ matter number (90-5-1-1-12039, section-subsection-litigation-case), which names no court; not linked'),
        ('agency_action', 'docket_date_disagrees', 'EPA docket singles out one civil case, but its filing date and the EPA complaint (or DOJ referral) date are more than a year apart; not linked'),
        ('agency_action', 'docket_not_in_index', 'court docket parsed but no civil case with that year and number is in cases'),
        ('agency_action', 'docket_not_in_state', 'court docket parsed; civil cases with that year and number exist, none in a state where the EPA case has a facility'),
        ('agency_action', 'ambiguous_court_or_office', "court docket parsed; more than one civil case with that year and number in the case's states"),
        ('agency_action', 'no_court_identified', 'court docket parsed and in the index, but the case has no facility state to pick the district'),
        ('agency_action', 'not_a_court_docket', 'docket field text is not a court docket'),
        ('agency_action', 'not_a_civil_docket', 'docket parsed as a criminal or miscellaneous number, not civil'),
        ('agency_action', 'unrecognized_docket_format', 'free text in the EPA docket field (a case name, a range of numbers); not parsed'),
        ('charge_count', 'exact', "FMCSA violation code (49 CFR 392.2-SLLSWZ): section = part + leading digits of part_no_section; the section is a store cfr_section node. Year is the year of change_date (the row's last load), not the inspection year"),
    ]
    _EPA_RULES = {
        'caa_title1_7300+n': 'Clean Air Act sections 101-131 are classified to 42 U.S.C. 7401-7431 (7300 + the section number)',
        'caa_part_c_7310+n': 'CAA sections 160-169 (prevention of significant deterioration) are 42 U.S.C. 7470-7479 (7310 + section)',
        'caa_part_d_7330+n': 'CAA sections 171-173 (nonattainment, new source review) are 42 U.S.C. 7501-7503 (7330 + section)',
        'caa_title2_7319+n': 'CAA sections 202-206 (mobile sources) are 42 U.S.C. 7521-7525 (7319 + section)',
        'caa_title2_7334+n': 'CAA sections 207-216 are 42 U.S.C. 7541-7550 (7334 + section)',
        'caa_title2_7335+n': 'CAA sections 217-219 are 42 U.S.C. 7552-7554 (7335 + section)',
        'caa_title3_7300+n': 'CAA sections 301-330 are 42 U.S.C. 7601-7630 (7300 + section)',
        'caa_title6_7671+letter': 'CAA sections 601-612 (stratospheric ozone) are 42 U.S.C. 7671, 7671a ... 7671k (601 = 7671, then one letter per section)',
        'caa_special': 'CAA 183 = 42 U.S.C. 7511b, 412 = 7651k, 502 = 7661a (listed individually)',
        'cwa_1xx_1150+n': 'Clean Water Act sections 101-130 are 33 U.S.C. 1251-1280 (1150 + section)',
        'cwa_2xx_1080+n': 'CWA sections 201-220 are 33 U.S.C. 1281-1300 (1080 + section)',
        'cwa_3xx_1010+n': 'CWA sections 301-330 are 33 U.S.C. 1311-1340 (1010 + section; 309 = 1319, 311 = 1321)',
        'cwa_4xx_940+n': 'CWA sections 401-410 are 33 U.S.C. 1341-1350 (940 + section; 402 = 1342, 404 = 1344, 405 = 1345)',
        'cwa_5xx_860+n': 'CWA sections 501-520 are 33 U.S.C. 1361-1380 (860 + section)',
        'cercla_9500+n': 'CERCLA sections 101-130 are 42 U.S.C. 9601-9630 (9500 + section)',
        'epcra_10700+n': 'EPCRA sections 301-305 are 42 U.S.C. 11001-11005 (10700 + section)',
        'epcra_10710+n': 'EPCRA sections 311-313 are 42 U.S.C. 11021-11023 (10710 + section)',
        'epcra_10720+n': 'EPCRA sections 321-330 are 42 U.S.C. 11041-11050 (10720 + section)',
        'fifra_136+letter': 'FIFRA section 2 = 7 U.S.C. 136; sections 3-25 are 136a-136w (3 = 136a, 12 = 136j, 14 = 136l)',
        'sdwa_table': 'Safe Drinking Water Act sections 1401, 1411-1420, 1421-1425, 1431-1433, 1441, 1445 are 42 U.S.C. 300f, 300g to 300g-9, 300h to 300h-4, 300i to 300i-2, 300j, 300j-4 (listed individually)',
        'rcra_table': 'RCRA sections 3001-3008, 3010, 3013-3015, 3017-3018, 4005, 6001, 7003, 1004 are 42 U.S.C. 6921-6928, 6930, 6934-6936, 6938-6939, 6945, 6961, 6973, 6903 (listed individually)',
        'rcra_ust_table': 'RCRA sections 9001-9007 (underground storage tanks) are 42 U.S.C. 6991 to 6991f',
        'tsca_title1_2599+n': 'Toxic Substances Control Act sections 2-31 are 15 U.S.C. 2601-2630 (2599 + section)',
        'tsca_title2_2440+n': 'TSCA Title II (asbestos) sections 201-215 are 15 U.S.C. 2641-2655 (2440 + section)',
        'tsca_title4_2280+n': 'TSCA Title IV (lead) sections 401-412 are 15 U.S.C. 2681-2692 (2280 + section; 409 = 2689)',
        'tsca_601_2697': 'TSCA section 601 (formaldehyde) is 15 U.S.C. 2697',
        'mprsa_1310+n': 'Marine Protection, Research, and Sanctuaries Act sections 101-108 are 33 U.S.C. 1411-1418',
        'apps_section_is_usc': 'Act to Prevent Pollution from Ships: EPA prints the U.S.C. section (33 U.S.C. 1907)',
        'part_label': 'EPA code names a CFR part (PART63 = 40 CFR Part 63); recorded as cfr_part_id, no CFR section',
        'not_a_section': 'EPA code is a label, not a section; no statute id',
    }
    for _r, _t in _EPA_RULES.items():
        M.append(('epa_law_section_crosswalk', _r, _t + '. From general knowledge of how the Act is classified to the Code; an interpretation of how the Act is classified'))
    M.append(('epa_law_section_crosswalk', '<rule>+label_dropped', 'a word suffix in the EPA code (1431-PWS, 6-PCBS, 3004VU) is a label, not a subsection, and is dropped'))
    M.append(('epa_law_section_crosswalk', 'tsca_1018_is_42_usc_4852d', 'EPA files Residential Lead-Based Paint Hazard Reduction Act section 1018 (lead paint disclosure) under TSCA; it is 42 U.S.C. 4852d'))
    import glob
    import importlib.util
    import os
    for _f in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'methods_*.py'))):
        _spec = importlib.util.spec_from_file_location('m_' + os.path.basename(_f)[:-3], _f)
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        _have = {(m[0], m[1]) for m in M}
        for _m in _mod.METHODS:
            if (_m[0], _m[1]) not in _have:
                M.append(_m)
                _have.add((_m[0], _m[1]))
    from us.build.loaders.enforcement import table_layout as _ts
    M = [(_ts.NAMES.get(t, t), m, x) for t, m, x in M]
    _own = sorted({m[0] for m in M} | {'xw_cfr', 'xw_statute', 'xw_prohibition', 'xw_epa_law_section'})
    con.execute('delete from method_definitions where table_name in (' + ','.join('?' * len(_own)) + ')', _own)
    _keys = {(m[0], m[1]) for m in M}
    _left = [r for r in con.execute('select table_name, method from method_definitions').fetchall() if (r[0], r[1]) in _keys]
    for _t, _m in _left:
        con.execute('delete from method_definitions where table_name = ? and method = ?', [_t, _m])
    con.executemany('insert into method_definitions values (?,?,?)', M)
    con.commit()
    for t in ('charges', 'documents', 'document_cases', 'agency_actions', 'statute_cite_crosswalks', 'cfr_cite_crosswalks'):
        print(t, con.execute(f'select count(*) from {t}').fetchone()[0])
    con.execute('pragma wal_checkpoint(truncate)')
if __name__ == '__main__':
    require_working_root()
    main()
