create table if not exists bis_detail(
  action_id text primary key,
  case_id text,
  order_date_raw text,
  pdf_url text,
  order_kind text,
  text_status text,
  penalty_in_text real,
  n_cfr_cites integer, n_statute_cites integer);
