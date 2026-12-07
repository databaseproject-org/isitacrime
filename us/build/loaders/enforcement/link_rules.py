"""Define levels of evidence for charge and court links."""
from pathlib import Path
from us.build.resources import configured_path, required_path
CFR = {
    'exact': ('section', 'cite', 'the cited CFR section is a store node'),
    'exact_tail_dropped': ('section', 'cite', 'section before an unusable tail is the link'),
    'suffix_trimmed': ('section', 'cite', 'base section of a model-year style suffix'),
    'letter_trimmed': ('section', 'cite', 'base section of a trailing letter'),
    'stub_in_store': ('section', 'cite', 'cite names a section; the node is a stub'),
    'constructed_not_in_store': ('section', 'cite', 'cite names a section; no such node'),
    'part_only': ('part', 'cite', 'cite names a CFR part with no section'),
    'inferred_conduct_rule': ('section', 'other', 'a keyword rule matched described conduct to a section; the source does not print the citation'),
    'removed_inferred_conduct_rule': ('none', 'other', 'a press release a keyword rule had matched to a regulation; the inferred regulation is excluded'),
    'presidio_code_recoded_to_park_service': ('section', 'other', 'a Presidio Trust code charged outside N.D. Cal., read as the Park Service section it copies (doubtful until a document confirms)'),
    'presidio_code_outside_district': ('none', 'other', 'a Presidio Trust code charged outside N.D. Cal. with no Park Service twin; no section (doubtful)'),
    'msha_part_recoded_to_twin': ('section', 'cite', 'an MSHA citation on the part of 30 CFR 56 or 57 the mine does not fall under, whose mine was cited mostly under the other part that year, read as the same rule in that part'),
    'family_multi_part': ('part', 'family_code', 'FRA family code maps to several parts; links are fra_case_link rows'),
    'family_not_mapped': ('none', 'other', 'FRA family code with no CFR part'),
    'lookalike_character': ('section', 'cite', 'a look-alike character in the printed number read as the digit or letter it stands for'),
    'subpart_cited': ('section', 'cite', 'a subpart number cited as a section; the link is the subpart'),
    'sec_rule_part': ('section', 'cite', 'an SEC rule number under the wrong part of 17 CFR'),
    'dash_dropped': ('section', 'cite', 'the dash of a rule number lost or read as a zero'),
    'span_to_unit': ('section', 'cite', 'a span of sections; the link is the smallest unit holding both ends'),
    'stub_in_store_tail_dropped': ('section', 'cite', 'as exact_tail_dropped, the node is a stub'),
    'no_family_code': ('none', 'other', 'FRA report prints no family code'),
    'sec_rule_number_cut_short': ('part', 'cite', 'an SEC rule number cut short (17 CFR 240.13a is rule 13a-<n>): the part, no section'),
    'part_subpart_code': ('part', 'part_subpart_code', 'EPA rule or violation code mapped to a CFR part; no section'),
    'program_code_part': ('part', 'family_code', 'EPA Air program code mapped to the CFR part its program sits in'),
    'unmapped_code': ('none', 'other', 'EPA code the code map does not map to a CFR part'),
    'epa_label_not_a_section': ('none', 'other', 'EPA law-section code that is a label, not a section or part'),
}
STAT_SEC = [
    'exact',
    'prefix_subsection',
    'ambiguous_lettered_section',
    'exact_stub',
    'prefix_subsection_stub',
    'constructed_not_in_store',
    'paragraph_only_in_store',
    'vgba_sec_1404_to_usc_8003',
    'wyoming_statute_id',
    'mine_act_section_to_usc:exact',
    'mine_act_section_to_usc:constructed_not_in_store',
    'mine_act_section_to_usc:exact_stub',
    'mine_act_section_to_usc:prefix_subsection',
]
STAT_SEC += [
    'lookalike_character',
    'span_to_unit',
    'title_from_same_record',
    'range_to_enclosing_unit',
    'moved_to_range_entry:exact',
    'moved_to_range_entry:exact_stub',
    'moved_to_range_entry:prefix_subsection',
    'paragraph_only_stub',
    'former_section_successor',
    'read_from_held_text',
    'parenthesized_letter_is_section',
]
STAT = {m: ('section', 'cite', 'the cite names a U.S.C. section (or a Wyoming section)') for m in STAT_SEC}
STAT.update({
    'act_column': ('act', 'act_column', 'the source has a column naming the Act; the link is the Act section it maps to'),
    'act_level': ('act', 'cite', 'the source names the Act as a whole'),
    'act_column_unlinked': ('none', 'act_column', 'Act column that maps to no U.S.C. node'),
    'basis_code': ('part', 'basis_code', 'FSIS report basis code (SSOP, SPS, HACCP, INH, INT, Other); see fsis_basis_code_map for the level of each code'),
    'international_convention': ('none', 'international_convention', 'convention or code (SOLAS, MARPOL) with no node in the map'),
    'permit': ('none', 'permit', 'permit condition'),
    'standard': ('none', 'other', 'industry standard (CGA, IMDG)'),
    'other_body_rule': ('none', 'other', 'rule of another body'),
    'state_plan_or_other_standard': ('none', 'other', 'state plan or other standard'),
    'no_cite': ('none', 'other', 'the source gives no cite'),
    'epa_section_not_mapped': ('none', 'other', 'EPA section the crosswalk does not map'),
    'cfr_range': ('none', 'other', 'a range of CFR sections'),
    'lettered_section_not_in_store': ('none', 'other', 'lettered section, store holds only the unlettered one'),
    'non_cfr_reference': ('none', 'other', 'act or standard as a whole, or descriptive text'),
    'non_usc_title': ('none', 'other', 'title that is not in the U.S. Code'),
    'not_a_section_number': ('none', 'other', 'the cite names section 0 (the source field held no section); no id (lane 3e, 11/9/26)'),
})

def _case(col, m, idx):
    return 'case ' + ' '.join(("when %s='%s' then '%s'" % (col, k, v[idx]) for k, v in m.items())) + ' else NULL end'
cfr_lvl = _case('cfr_method', CFR, 0).replace('case ', "case when cfr_method like 'inferred_conduct_rule%' then 'section' ", 1)
cfr_bas = _case('cfr_method', CFR, 1).replace('case ', "case when cfr_method like 'inferred_conduct_rule%' then 'other' ", 1)
st_lvl = _case('statute_method', STAT, 0)
st_bas = _case('statute_method', STAT, 1)
st_lvl_eff = "case when statute_id is null and (%s) in ('section','act') then 'none' else (%s) end" % (st_lvl, st_lvl)
st_lvl_eff = "case when statute_method = 'basis_code' then 'none' else (%s) end" % st_lvl_eff
AGENCY_LEVEL = """case
 when coalesce(({cl}),'none')<>'none' then (case when ({cl})='section' and cfr_paragraph is not null then 'paragraph' else ({cl}) end)
 when coalesce(({sl}),'none')<>'none' then (case when ({sl})='section' and statute_sub is not null then 'paragraph' else ({sl}) end)
 else 'none' end""".format(cl=cfr_lvl, sl=st_lvl_eff)
AGENCY_BASIS = """case
 when coalesce(({cl}),'none')<>'none' then (case when statute_method = 'basis_code' then ({sb}) else ({cb}) end)
 when coalesce(({sl}),'none')<>'none' then ({sb})
 when statute_method is not null and ({sb}) is not null then ({sb})
 when ({cb}) is not null then ({cb})
 else 'other' end""".format(cl=cfr_lvl, sl=st_lvl_eff, sb=st_bas, cb=cfr_bas)
COURT_LEVEL = """case when exists (select 1 from charge_paragraphs p where p.charge_id = ch.charge_id) then 'paragraph'
  when (ch.statute_id is not null and ch.statute_sub is not null) or (ch.cfr_section_id is not null and ch.cfr_paragraph is not null) then 'paragraph'
  when ch.statute_id is not null or ch.cfr_section_id is not null then 'section'
  when ch.cfr_part_id is not null then 'part' else 'none' end"""
COURT_BASIS = 'case when (' + COURT_LEVEL + ") = 'none' then 'other' else 'cite' end"
VERSION = """(select max_by(v.rule_version_id, v.valid_from_date) from rule_versions v where v.cfr_section_id = ch.cfr_section_id
  and v.valid_from_date <= ch.charge_date and (v.valid_to_date is null or ch.charge_date <= v.valid_to_date))"""
