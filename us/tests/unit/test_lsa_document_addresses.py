"""Check lsa document addresses using example records or a supplied database."""


from us.build.loaders.cfr_amendments import fr_urls


def test_lsa_document_from_1994_gets_federalregister_addresses():
    h, j = fr_urls({'document_number': '94-4247', 'date': '1994-03-03'})
    assert h == 'https://www.federalregister.gov/d/94-4247'
    assert j == 'https://www.federalregister.gov/api/v1/documents/94-4247?publication_date=1994-03-03'


def test_scan_document_keeps_its_govinfo_issue_and_no_api_record():
    assert fr_urls({'scan': True, 'date': '1983-05-02', 'document_number': '83-1'}) == ('https://www.govinfo.gov/app/details/FR-1983-05-02', None)


def test_no_number_no_pointer():
    assert fr_urls({'document_number': None, 'date': '1995-01-01'}) == (None, None)
