import datetime

from bdt.data.sql_export import build_participant_sql, write_participant_sql

FIELDS = dict(name="Bintang", real_age=23, gender="male", estimated_age=31, fitness=88,
              avg_time_all=12.345, level_times=[10.5, 14.2])


def test_values_and_null_for_missing_levels():
    sql = build_participant_sql(generated_at="T", **FIELDS)
    assert "-- Generated at: T" in sql
    assert "avg_time_1 = 10.5," in sql
    assert "avg_time_2 = 14.2," in sql
    assert "avg_time_3 = NULL," in sql and "avg_time_8 = NULL," in sql
    assert "cognitive_fitness = '88%'" in sql
    assert "AND real_age = 23" in sql and "AND gender = 'male'" in sql


def test_single_quote_in_name_is_escaped():
    sql = build_participant_sql(generated_at="T", **{**FIELDS, "name": "O'Neil"})
    assert "LOWER('O''Neil')" in sql
    assert "'O'Neil'" not in sql


def test_write_creates_timestamped_file(tmp_path):
    now = datetime.datetime(2026, 11, 29, 10, 0, 0, 123456)
    path = write_participant_sql(sql_dir=tmp_path / "sql", now=now, **FIELDS)
    assert path.name == "participant_20261129_100000_123456.sql"
    assert path.read_text(encoding="utf-8") == build_participant_sql(generated_at=now.isoformat(), **FIELDS)
