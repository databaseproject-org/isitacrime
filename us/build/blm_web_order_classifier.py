"""Classify a Bureau of Land Management web order passage against its matched CFR section."""

import re


def classify(section_heading, passage, cfr_section):
    heading = section_heading.casefold()
    text = ' '.join(passage.casefold().split()).strip('• ')
    if re.search(r'exempt|penalt|recommend|definition|duration|^dates|affected area|area description|^effective', heading):
        return 'not_a_restriction'
    if 'always prohibited' in heading and re.fullmatch(r'43 CFR 9212\.1\([a-f]\)', cfr_section):
        return 'restates'
    ammunition = (r'(?:discharge (?:of )?a firearm using|fire a) '
                  r'(?:incendiary (?:or|and) tracer|tracer (?:or|and) incendiary) (?:ammunition|device)\.?')
    if 'year-round' in heading and re.fullmatch(ammunition, text):
        return 'restates'
    if re.search(r'prohibit|restrict|discussion of the rules|closure|closed', heading) and any(
        section in cfr_section for section in ('8364.1', '9212.1', '9212.2', '9212.0-6')
    ):
        return 'applies'
    return None
