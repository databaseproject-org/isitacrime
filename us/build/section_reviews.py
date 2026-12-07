"""Apply reviewed section classifications to the federal rules database."""


METHOD_DEPTH = ['statute read', 'hand check', 'correction', 'case documents', 'enforcement check', 'registry decision', 'answer key',
                'model read', 'other']


def load(con, csv_path, load_id):
    con.execute("drop view if exists deepest_section_reviews")
    con.execute("drop table if exists section_reviews")
    con.execute(f"""create table section_reviews as
        select row_number() over (order by review_date, subject_id, question)::bigint as review_id, subject_id, subject_printed, question,
               method, nullif(finding, '') as finding, nullif(regexp_replace(decision, '; +', '. ', 'g'), '') as decision,
               try_cast(nullif(applied_build_number, '') as integer) as applied_build_number, nullif(applied_note, '') as applied_note,
               nullif(gap_id, '') as gap_id, try_cast(review_date as date) as review_date,
               case is_still_current when 'true' then true when 'false' then false end as is_still_current,
               nullif(source_file, '') as source_file, nullif(notes, '') as notes,
               case when method in ('model read') then 'model read' else 'hand fix' end as provenance_kind, ? as load_id
        from read_csv(?, header = true, all_varchar = true)""", [load_id, str(csv_path)])

    con.execute("""update section_reviews set notes = coalesce(notes || '. ', '') || 'id as recorded: ' || subject_id || ' (not in the database)',
                     subject_id = null
                   where subject_id like 'us:%' and subject_id not like '%!%' and subject_id not in (select id from nodes)""")
    depth = ' '.join(f"when '{m}' then {i}" for i, m in enumerate(METHOD_DEPTH))
    con.execute(f"""create view deepest_section_reviews as
        select subject_id, arg_min(method, case method {depth} else 99 end) as deepest_method,
               arg_min(review_id, (case method {depth} else 99 end, -epoch(review_date))) as deepest_review_id,
               count(*) as n_reviews, max(review_date) as last_review_date,
               bool_or(coalesce(is_still_current, false)) as has_current_review
        from section_reviews where subject_id is not null group by subject_id""")
    return con.execute("select count(*) from section_reviews").fetchone()[0]
