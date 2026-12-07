create table if not exists cpsc_nov_detail(
  action_id text primary key,
  sheet_row integer,
  nov_date_raw text, nov_date_kind text,
  product_name text, model_no text,
  violation_desc text,
  violation_cite_raw text,
  action_requested text,
  firm_country text);
