"""File SQL peserta untuk PostgreSQL (bdt.participant_data dan _history), dikirim oleh db_sync."""
import datetime
from pathlib import Path

from bdt.config import BASE_DIR

SQL_DIR = Path(BASE_DIR) / 'cron' / 'sql'
N_LEVEL_COLUMNS = 8     # kolom avg_time_1 .. avg_time_8


def build_participant_sql(name, real_age, gender, estimated_age, fitness, avg_time_all, level_times,
                          generated_at):
    """Teks SQL: perbarui peserta (nama+usia+gender sama) atau sisipkan baru, plus satu baris riwayat."""
    name = name.replace("'", "''")      # escape kutip tunggal
    cognitive_fitness = f"{fitness}%"
    t = [float(level_times[i]) if i < len(level_times) else 'NULL' for i in range(N_LEVEL_COLUMNS)]
    avg_time_1, avg_time_2, avg_time_3, avg_time_4, avg_time_5, avg_time_6, avg_time_7, avg_time_8 = t
    return f"""-- Auto-generated SQL for participant data
-- Generated at: {generated_at}

DO $$
DECLARE
    v_participant_id INTEGER;
    v_timestamp TIMESTAMP;
BEGIN
    -- Check if participant exists
    SELECT id INTO v_participant_id
    FROM bdt.participant_data
    WHERE LOWER(name) = LOWER('{name}')
    AND real_age = {real_age}
    AND gender = '{gender}'
    LIMIT 1;

    IF v_participant_id IS NOT NULL THEN
        -- Update existing participant
        UPDATE bdt.participant_data
        SET 
            estimated_cognitive_age = {estimated_age},
            cognitive_fitness = '{cognitive_fitness}',
            avg_time_all = {avg_time_all},
            avg_time_1 = {avg_time_1},
            avg_time_2 = {avg_time_2},
            avg_time_3 = {avg_time_3},
            avg_time_4 = {avg_time_4},
            avg_time_5 = {avg_time_5},
            avg_time_6 = {avg_time_6},
            avg_time_7 = {avg_time_7},
            avg_time_8 = {avg_time_8},
            updated_at = CURRENT_TIMESTAMP
        WHERE id = v_participant_id
        RETURNING updated_at INTO v_timestamp;

        -- Insert history record
        INSERT INTO bdt.participant_data_history (
            name, real_age, gender, estimated_cognitive_age,
            cognitive_fitness, avg_time_all, avg_time_1,
            avg_time_2, avg_time_3, avg_time_4, avg_time_5,
            avg_time_6, avg_time_7, avg_time_8, created_at
        ) VALUES (
            '{name}', {real_age}, '{gender}', {estimated_age},
            '{cognitive_fitness}', {avg_time_all}, {avg_time_1},
            {avg_time_2}, {avg_time_3}, {avg_time_4}, {avg_time_5},
            {avg_time_6}, {avg_time_7}, {avg_time_8}, v_timestamp
        );

        RAISE NOTICE 'Updated existing participant: %', '{name}';
    ELSE
        -- Insert new participant
        INSERT INTO bdt.participant_data (
            name, real_age, gender, estimated_cognitive_age,
            cognitive_fitness, avg_time_all, avg_time_1,
            avg_time_2, avg_time_3, avg_time_4, avg_time_5,
            avg_time_6, avg_time_7, avg_time_8, created_at
        ) VALUES (
            '{name}', {real_age}, '{gender}', {estimated_age},
            '{cognitive_fitness}', {avg_time_all}, {avg_time_1},
            {avg_time_2}, {avg_time_3}, {avg_time_4}, {avg_time_5},
            {avg_time_6}, {avg_time_7}, {avg_time_8}, CURRENT_TIMESTAMP
        )
        RETURNING created_at INTO v_timestamp;

        -- Insert initial history record
        INSERT INTO bdt.participant_data_history (
            name, real_age, gender, estimated_cognitive_age,
            cognitive_fitness, avg_time_all, avg_time_1,
            avg_time_2, avg_time_3, avg_time_4, avg_time_5,
            avg_time_6, avg_time_7, avg_time_8, created_at
        ) VALUES (
            '{name}', {real_age}, '{gender}', {estimated_age},
            '{cognitive_fitness}', {avg_time_all}, {avg_time_1},
            {avg_time_2}, {avg_time_3}, {avg_time_4}, {avg_time_5},
            {avg_time_6}, {avg_time_7}, {avg_time_8}, v_timestamp
        );

        RAISE NOTICE 'Inserted new participant: %', '{name}';
    END IF;
END $$;
"""


def write_participant_sql(sql_dir=SQL_DIR, now=None, **fields):
    """Tulis SQL peserta ke sql_dir/participant_<timestamp>.sql. Kembalikan path file."""
    now = now or datetime.datetime.now()
    sql_dir = Path(sql_dir)
    sql_dir.mkdir(parents=True, exist_ok=True)
    path = sql_dir / f"participant_{now.strftime('%Y%m%d_%H%M%S_%f')}.sql"
    path.write_text(build_participant_sql(generated_at=now.isoformat(), **fields), encoding='utf-8')
    return path
