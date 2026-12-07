"""Keep opinion lookup details and withhold private parties from court captions."""

from collections import defaultdict
from csv import DictReader
from hashlib import sha256
import re

from us.build.release_lineage import literal
from us.build.reviewed_enforcement_text import apply_spans

MASK = '[name withheld]'
OPINION_URL = r'^https?://(?:www\.)?courtlistener\.com/opinion/[0-9]+'
REPORTER_START = re.compile(
    r',\s+(?=\d+\s+(?:U\s*\.\s*S\s*\.|F\s*\.|S\s*\.\s*Ct\s*\.|'
    r'L\s*\.\s*Ed\s*\.|T\s*\.\s*C\s*\.))',
    re.I,
)
OPPOSING = re.compile(r'(\s+(?:v\.|vs\.|versus)\s+)', re.I)
PROCEEDING = re.compile(r'^(In re|In the matter of|Ex parte)\s+', re.I)
GOVERNMENT_PARTIES = (
    'Public Utilities Commission',
    'Solid Waste Agency of Northern Cook County',
    'United States Army Corps of Engineers',
    'Sargent County Water Resource District',
    'City of Providence',
    'City of Green Forest',
    'Commonwealth of Massachusetts',
    'The City of New York',
    'United States of America Department of Justice',
    'United States Court of Appeals, Fifth Circuit',
    'United States Court of Appeals, Third Circuit',
    'State of Colorado',
    'Ohio Department of',
    'Yakama Nation',
    'Colorado',
    'Massachusetts',
)
STATES = (
    'Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|'
    'Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|'
    'Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|'
    'New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|'
    'Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|'
    'Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming'
)
PUBLIC_PARTY = re.compile(
    r'(?:(?:(?:the )?(?:state|commonwealth) of )(?:' + STATES + r')'
    r'|United States(?: of America)?|'
    + '|'.join(re.escape(name) for name in GOVERNMENT_PARTIES)
    + r')', re.I,
)
PROPERTY_DESCRIPTIONS = {
    'five gambling devices',
    'articles of drug',
    'united states currency in the amount of one hundred forty-five thousand, one hundred thirty-nine dollars',
    'eight (8) rhodesian stone statues',
    'an article of food consisting of 12 barrels',
    '319.88 acres of land, etc.',
    '2,507 live canary winged parakeets',
    '31 photographs 4¾" x 7"',
    'approximately 633.79 tons of yellowfin tuna',
    'any & all radio station equipment',
    '1500 90-tablet bottles',
    'any & all, et al.',
    'any and all, et al.',
    '109,980.00, more or less, in united states currency',
    '4,432 mastercases of cigarettes',
    '4,432 mastercases of cigarettes, more or less',
    '$273,969.04 u.s. currency',
    '323 "quintales" of green coffee beans',
    "one cashier's check, amount of $312,227.95",
    '37/12 dozen packages of nu-charme perfected brow tint',
}
ANONYMOUS = re.compile(r'(?:(?:John|Jane) )?Doe(?: [0-9]+)?|Under Seal', re.I)
COMPOUND_PARTY = re.compile(
    r'[;]|\s(?:and|&)\s|\b(?:a[./-]?k[./-]?a|d[./-]?b[./-]?a|alias|'
    r'also known as|doing business as)\b', re.I,
)
PARTY_SEPARATOR = re.compile(
    r',\s+(?=(?:(?:[A-Z][a-z]+(?:[.]|\s)|[A-Z][.])){2})'
)
PARTY_WORD = r"[^\W\d_]+(?:[-'’][^\W\d_]+)*[.]?"
ADJACENT_PARTY_WORDS = re.compile(rf"(?<!\w){PARTY_WORD}(?:\s+{PARTY_WORD}){{3,}}")
PARTY_ROLE = re.compile(
    r'(?i)(,?\s+(?:(?:Plaintiff|Defendant|Claimant|Applicant|Intervenor)(?:s?-[A-Za-z/-]+(?:\([0-9/-]+\))?[A-Za-z/-]*)'
    r'|and Cross-[A-Za-z-]+|Applicants-Intervenors|and Third-Party)[,.]?)$'
)
NEXT_CASE = re.compile(
    r'((?:[;,]|\. )\s*(?:and )?(?:(?:and )?Third-Party )?)'
    r'(?=United States(?: of America)?(?:\s*,[^;]+?)?\s+(?:v\.|vs\.|versus)\s+)', re.I,
)
COURT_NUMBER_LIST = (
    r'(?i)(?:(?:Criminal|Civil|D[.]C[.]) )?(?:Nos?[.] )?'
    r'(?:[0-9]{1,2}:)?(?:[0-9]{2,4}-[0-9]{3,8}(?:-[A-Z]{1,5})?'
    r'|(?:CR-|CV-)?[0-9]{2,4}-(?:[A-Z]{1,4}-)?[0-9]{1,8}(?:-[A-Z]{1,6})?)'
    r'(?:\([A-Z]{1,4}\))?'
)

DOCKET_WORDS = re.compile(
    r'(?i)\b(?:civil action|criminal action|criminal case|trial group|cause|criminal|crim|civil|'
    r'cr|civ|dockets?|case|nos?|misc|and|to|lead|con|xap|c/w)\b[.]?'
)
DOCKET_TOKEN = re.compile(r'(?=[A-Z0-9:/().-]*[0-9])[A-Z0-9:/().-]+|[.(]*[A-Z]{1,4}[.)]*')


def opinion_docket(value):
    if not value:
        return None
    value = re.sub(r'(?<=\d)_1\b', '', value.strip())
    normalized = value.translate(str.maketrans({'–': '-', '—': '-'}))
    normalized = re.sub(r'(?i)(?<![\w.])D\.C\.(?=\s+(?:Nos?\.\s+)?(?:CR-|CV-)?[0-9])', '', normalized)
    fragments = re.split(r'[\s,;&]+', DOCKET_WORDS.sub('', normalized).strip(' .'))
    if not any(char.isdigit() for char in normalized):
        return None
    if all(DOCKET_TOKEN.fullmatch(fragment.upper()) and
           (any(char.isdigit() for char in fragment) or fragment.isupper())
           for fragment in fragments if fragment.strip('.()')):
        return value
    return None


def caption_side(side):
    if PUBLIC_PARTY.fullmatch(side) or ANONYMOUS.fullmatch(side) or side.casefold() in PROPERTY_DESCRIPTIONS:
        return side
    if match := re.fullmatch(r"(?i)(All Funds on Deposit With )(.+)", side):
        return match[1] + MASK
    if match := re.fullmatch(r"(?i)((?:Estate of|(?:John|Jane) Doe, A/K/A) )(.+)", side):
        return match[1] + MASK
    if match := re.fullmatch(r'(?i)(.*?)(,? (?:et al\.|etc\.))', side):
        return caption_side(match[1]) + match[2]
    if role := PARTY_ROLE.search(side):
        return caption_side(side[:role.start()]) + role[0]
    if match := re.fullmatch(r'(?i)(United States(?: of America)?), (.*)', side):
        if match[2].casefold() == 'and':
            return side
        return match[1] + ', ' + caption_side(match[2])
    if match := re.fullmatch(r'(?i)(.+?)( Yakama Nation)$', side):
        return MASK + ', ' + match[2].lstrip()
    return MASK


def public_caption(caption):
    if not caption:
        return None
    if head := PROCEEDING.match(caption):
        return head[0] + caption_side(caption[head.end():])
    cases = NEXT_CASE.split(caption)
    for index in range(0, len(cases), 2):
        sides = OPPOSING.split(cases[index])
        cases[index] = ''.join(part if i % 2 else caption_side(part) for i, part in enumerate(sides))
    return ''.join(cases)


def public_citation(citation, caption_projector=public_caption):
    if not citation:
        return None
    if separator := REPORTER_START.search(citation):
        return caption_projector(citation[:separator.start()]) + citation[separator.start():]
    if re.fullmatch(r"No\. [A-Za-z0-9 .:,()/&-]*[A-Za-z0-9)] \([A-Za-z0-9 .]+\)", citation):
        docket = citation[:citation.rfind(' (')]
        if opinion_docket(docket):
            return citation
    if re.match(r'^\d+\s', citation):
        return citation
    return None


def opinion_citation_docket(citation):
    if not citation or not citation.startswith('No. ') or ' (' not in citation:
        return None
    return opinion_docket(citation[4:citation.rfind(' (')])


def opinion_court(court, citation, url):
    if court:
        return court
    if re.match(OPINION_URL + r'(?:/|$)', url or ''):
        if re.match(r'^https?://(?:www[.])?courtlistener[.]com/opinion/2959747(?:/|$)', url):
            return 'Supreme Court of the United States'
    if citation:
        match = re.search(r'\(((?:[0-9]{1,2}(?:st|d|th)|D[.]C[.]|Fed[.]) Cir[.]) ', citation)
        if match:
            return match[1]
    return None


def docket_locator(field):
    docket_list = COURT_NUMBER_LIST + r'(?:[;,] *' + COURT_NUMBER_LIST.removeprefix('(?i)') + r')*'
    return f'CASE WHEN regexp_full_match(trim({field}), {literal(docket_list)}) THEN trim({field}) END'


def neutral_opinion_url(field):
    direct = (
        r'https://caselaw[.]findlaw[.]com/court/us-[0-9]+(?:st|nd|rd|th)-circuit/[0-9]+[.]html'
        r'|https://static[.]case[.]law/us/[0-9]+/cases/[0-9]+-[0-9]+[.]json'
        r'|https://www[.]supremecourt[.]gov/search[.]aspx[?]filename=/docket/docketfiles/html/public/[0-9]+-[0-9]+[.]html'
    )
    return (f'CASE WHEN regexp_full_match({field}, {literal(direct)}) THEN {field} '
            f"ELSE nullif(regexp_extract({field}, {literal(OPINION_URL)}), '') || '/' END")


def evidence_kind():
    return """CASE
        WHEN link_route='caselaw_holding' AND holding_or_dicta='holding' THEN 'Holding identified'
        WHEN link_route='cited_in_criminal_opinion' THEN 'Citation near charging language'
        WHEN link_strength='passing' THEN 'Passing citation'
        WHEN link_route='caselaw_candidate' THEN 'Candidate citation'
        ELSE 'Opinion link'
    END"""


def read_caption_spans(path):
    spans = defaultdict(list)
    verbatim = set()
    with path.open(newline='') as handle:
        for row in DictReader(handle, delimiter='\t'):
            key = row['document_id'], row['value_sha256']
            if row['start'] and row['end'] and key not in verbatim:
                spans[key].append((int(row['start']), int(row['end'])))
            elif row['start'] or row['end'] or key in spans:
                raise ValueError('Conflicting or incomplete caption review decisions.')
            else:
                verbatim.add(key)
                spans[key] = []
    return dict(spans)


def read_verbatim_captions(path):
    with path.open(newline='') as handle:
        return {(row['document_id'], row['caption_sha256'])
                for row in DictReader(handle, delimiter='\t') if row['reason'].strip()}


def review_caption(caption, document_id, reviewed, verbatim=()):
    if not caption:
        return None
    digest = sha256(caption.encode()).hexdigest()
    key = document_id, digest
    spans = reviewed.get(key)
    if spans:
        return apply_spans(caption, digest, spans)
    if key in verbatim:
        return caption
    sides = OPPOSING.split(caption)[::2]
    compound = len(sides) > 2 or any(
        (COMPOUND_PARTY.search(side) or PARTY_SEPARATOR.search(side) or ADJACENT_PARTY_WORDS.search(side))
        and not PUBLIC_PARTY.fullmatch(side)
        and side.casefold() not in PROPERTY_DESCRIPTIONS
        for side in sides
    )
    if compound or spans is not None:
        raise ValueError('The opinion caption requires reviewed party spans or a verbatim approval.')
    return public_caption(caption)


def install_opinion_functions(connection, reviewed=None, verbatim=()):
    reviewed = reviewed or {}

    def caption(text, document_id):
        return review_caption(text, document_id, reviewed, verbatim)

    def citation(text, document_id):
        return public_citation(text, lambda embedded: caption(embedded, document_id))

    connection.create_function('public_opinion_docket', opinion_docket, ['VARCHAR'], 'VARCHAR', null_handling='special')
    connection.create_function('public_opinion_citation_docket', opinion_citation_docket,
                               ['VARCHAR'], 'VARCHAR', null_handling='special')
    connection.create_function('public_opinion_court', opinion_court,
                               ['VARCHAR', 'VARCHAR', 'VARCHAR'], 'VARCHAR', null_handling='special')
    connection.create_function('public_opinion_caption', caption, ['VARCHAR', 'VARCHAR'], 'VARCHAR', null_handling='special')
    connection.create_function('public_opinion_citation', citation, ['VARCHAR', 'VARCHAR'], 'VARCHAR', null_handling='special')
