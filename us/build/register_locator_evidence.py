"""Retain the Federal Register lookup citations and the document numbers considered."""

from us.build.release_lineage import literal

DOCUMENT_AND_DATE = r'(?:C[0-9]-)?[0-9]{2,4}-[0-9]+\|[0-9]{4}-[0-9]{2}-[0-9]{2}'
LOOKUP_CITATION = (
    r'[0-9]+ FR [0-9]+'
    r'(?:; https://www[.]federalregister[.]gov/api/v1/documents/'
    r'(?:C[0-9]-)?[0-9]{2,4}-[0-9]+\?publication_date=[0-9]{4}-[0-9]{2}-[0-9]{2})?'
)


def register_locator_columns():
    result = [f'''CASE WHEN regexp_full_match(lookup_evidence, {literal(LOOKUP_CITATION)})
                      THEN lookup_evidence END AS lookup_evidence''']
    for column in ('lookup_reason_evidence', 'split_documents_evidence'):
        result.append(f'''
            list_transform(
                list_filter(try_cast({column} AS VARCHAR[]),
                    lambda item: regexp_full_match(item, {literal(DOCUMENT_AND_DATE)})),
                lambda item: struct_pack(document_number := split_part(item, '|', 1),
                                         publication_date := try_cast(split_part(item, '|', 2) AS DATE))
            ) AS {column}
        ''')
    return result + [
        """list_filter(json_extract_string(details,'$.lsa_issues[*]'),
                        lambda issue: regexp_full_match(issue, '[0-9]{4}-[0-9]{2}')) AS lsa_issues""",
        "try_cast(json_extract(details,'$.lsa_years') AS INTEGER[]) AS lsa_years",
    ]
