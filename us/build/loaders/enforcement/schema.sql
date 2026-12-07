create table database_notes(key text primary key, value text);

create table case_index(case_uid text primary key, court text, office text, case_type text, year integer, num integer,
  docket_display text, numbering text,
  src_courtlistener integer default 0, cl_records integer default 0,
  fjc_verified integer default 0, src_fjc_only integer default 0,
  pacer_seen integer default 0, pacer_first_seen text,
  tier text);
create table case_source(case_uid text, source text, source_record_id text, as_of text, method text);
create table case_number_scheme(court text, case_type text, year integer, numbers integer, multi_office_numbers integer, mode text,
  primary key(court, case_type, year));
create table civil_cases_us_party(court text, fjc_district text, office text, docket text, docket_year integer, num integer, filedate text,
  nos text, termdate text, disp text, amtrec text, tapeyear text, case_uid text, primary key(court, office, docket));

create table agency_action(
  action_id text primary key,
  source_label text, dataset text, native_id text,
  action_type text,
  respondent_type text,
  respondent_org text,
  state text, court text,
  docket_raw text, case_uid text, case_link_method text,
  opened_date text, closed_date text,
  penalty_proposed real, penalty_assessed real, penalty_paid real,
  source_url text, as_of text,
  respondent_is_individual text,

  tier text, tier_rule_no integer,
  entity_id integer,
  penalty_kind text, redress_usd real,
  penalty_best real, penalty_best_basis text, penalty_best_year integer, penalty_best_2025usd real,
  case_link_confidence text,
  event_uid text, event_primary integer,
  agency_id text,
  action_kind text);

create table document(
  document_id text primary key,
  kind text,
  source text, source_url text,
  date text, court text, court_level text,
  reporter_cite text,
  stage text,
  regulatory integer,
  n_individuals integer, n_organizations integer,
  store_case_node text,
  tier text,
  agency_id text);
create table document_case(
  document_id text, case_uid text, docket_raw text, method text, confidence text);

create table charge(
  charge_id integer primary key,
  subject_kind text,
  case_uid text, action_id text, document_id text,
  party_key text,
  source text,
  source_record_id text,
  stage text,
  seq integer,
  statute_raw text, statute_id text, statute_sub text, statute_method text,
  cfr_raw text, cfr_part text, rule_node_id text, cfr_paragraph text, cfr_method text,
  source_rule_code text,

  charge_text text,
  offense_level text,
  disposition text, disposition_code text,
  prison_months real, probation_months real, fine_usd real,
  penalty_text text,

  date text, date_kind text,

  case_link_method text, count_uid text, offense_uid text,
  link_level text, link_basis text, rule_version_id text);

create table statute_cite_crosswalk(statute_raw text, source text, statute_id text, statute_sub text, method text, n integer,
  unique(statute_raw, source, statute_id, statute_sub, method));
create table cfr_cite_crosswalk(cfr_raw text, source text, cfr_part text, rule_node_id text, cfr_paragraph text, method text, n integer,
  unique(cfr_raw, source, cfr_part, rule_node_id, cfr_paragraph, method));
create table method_def(table_name text, method text, meaning text, primary key(table_name, method));

create table charge_paragraph(charge_id integer, paragraph_node text, address text, method text);
