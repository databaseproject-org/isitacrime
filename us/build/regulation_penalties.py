"""Find penalty terms stated in CFR text and write their structured values."""


def load(con, csv_path):
    con.execute("drop table if exists regulation_stated_penalties")
    con.execute("""create table regulation_stated_penalties as
        select cfr_section_id, string_split(cfr_node_ids, '|') as cfr_node_ids, try_cast(max_term_days as integer) as max_term_days,
               fine_printed, quote, authority_printed, is_authority_text_read = 'true' as is_authority_text_read,
               nullif(penalty_statute_id, '') as penalty_statute_id, decision_file,
               nullif(mental_state, '') as mental_state, nullif(mental_state_quote, '') as mental_state_quote
        from read_csv(?, header = true, all_varchar = true)""", [str(csv_path)])
    return con.execute("select count(*) from regulation_stated_penalties").fetchone()[0]
