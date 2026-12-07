create table if not exists ofac_detail(
  action_id text primary key,
  media_id text,
  release_date_raw text,
  n_penalties integer,
  amount_usd real,
  release_kind text,
  pdf_rows_sharing integer,
  text_status text,
  n_cfr_cites integer, n_statute_cites integer);
