create table if not exists msha_detail(
  action_id text primary key,
  mine_id text, mine_state text, mine_type text, coal_metal text,
  violator_id text, violator_type text,
  sig_sub text,
  negligence text, likelihood text, injury_illness text, no_affected integer,
  section_of_act text,
  assess_case_no text, assess_type text, assess_status text, assess_status_date text,
  proposed_penalty_assessed_file real, current_assessment real, paid_assessed_file real,
  docket_decision_type text, docket_original_penalty real, docket_decision_penalty real, n_docket_rows integer,
  contested integer);
create table if not exists epa_case_detail(
  action_id text primary key,
  activity_id text, case_number text, activity_type_code text,
  fiscal_year integer, region text, lead text, status text, status_date text, outcome text,
  doj_docket_raw text, doj_docket_kind text,
  regional_docket text,
  fed_penalty real, state_local_penalty real, supplemental_project real, compliance_action_cost real,
  federal_cost_recovery real, state_local_cost_recovery real, penalty_collected real,
  total_penalty_assessed real, n_law_sections integer, primary_statute text,
  referred_doj_date text, complaint_filed_date text, concluded_date text);
create table if not exists epa_law_section_crosswalk(
  statute_code text, law_section_code text, law_section_desc text, usc_title text, usc_section text, usc_sub text,
  statute_id text, statute_method text, crosswalk_rule text, n integer,
  primary key(statute_code, law_section_code));
create table if not exists charge_count(
  source text, cfr_raw text, cfr_part text, rule_node_id text, cfr_method text, year integer, n_violations integer, n_out_of_service integer,
  primary key(source, cfr_raw, year));
