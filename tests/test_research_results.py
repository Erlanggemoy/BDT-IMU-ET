import csv
import datetime
import json

from bdt.data.research_results import append_research_row, fields, make_research_row

NOW = datetime.datetime(2026, 12, 4, 10, 15, 0)
SETTINGS = {"levels": ("1b", "5b"), "time_limits": (30.0, 90.0), "reset_hold_s": 1.0,
            "orient_tol_deg": 45.0}
RESULTS = [
    {"index": 0, "level": 1, "variant": "1b", "limit_s": 30.0, "status": "selesai", "time_s": 12.5,
     "t_start": 0, "t_end": 12.5, "reset_before_s": None, "reset_manual": False},
    {"index": 1, "level": 5, "variant": "5b", "limit_s": 90.0, "status": "timeout", "time_s": 90.0,
     "t_start": 20, "t_end": 110, "reset_before_s": 4.25, "reset_manual": True},
]
IMU = {"levels": {1: {"flips": 3, "rots": 0, "deg": 0}, 5: {"flips": 7, "rots": 4, "deg": 450}},
       "dropped": ["C"], "uncalibrated": ["C:+Z", "D:-Z"]}
AOI = {1: {"AOI1": 2.0, "AOI2": 6.5, "B1": 1.0, "B2": 2.0, "B3": 1.5, "B4": 2.0},
       5: {"AOI1": 10.0, "AOI2": 50.0, "B1": 10.0, "B2": 20.0, "B3": 10.0, "B4": 10.0}}
REF = {"A": {"face": 3, "code": 1, "euler": [1.1, -0.1, 91.0]}}


def row(**kw):
    args = dict(session_id="20261204-101500", name="Budi", age=21, gender="L", normal_pattern=True,
                results=RESULTS, settings=SETTINGS, imu=IMU, aoi_levels=AOI,
                reference_log=[(1.0, {"A": {}}), (2.0, REF)],
                start_angles={1: {"A": 2.1, "B": 0.5, "C": 1.0, "D": None}}, now=NOW)
    args.update(kw)
    return make_research_row(**args)


def test_kolom_sesi():
    r = row()
    assert (r["session_id"], r["timestamp"], r["age"], r["normal_pattern"]) == (
        "20261204-101500", "2026-12-04T10:15:00", 21, 1)
    assert (r["levels"], r["time_limits"], r["n_trials"], r["n_solved"]) == ("1b,5b", "30,90", 2, 1)
    assert r["total_time"] == 102.5 and r["imu_dropped"] == "C"
    assert r["diag_uncalibrated"] == "C:+Z;D:-Z"
    assert r["reference_saves"] == 2 and json.loads(r["reference"]) == REF   # acuan terakhir


def test_kolom_per_soal():
    r = row()
    assert (r["s1_variant"], r["s1_status"], r["s1_time_s"], r["s1_reset_before_s"]) == (
        "1b", "selesai", 12.5, "")
    assert (r["s2_level"], r["s2_status"], r["s2_reset_before_s"], r["s2_reset_manual"]) == (
        5, "timeout", 4.25, 1)
    assert (r["s1_flips"], r["s2_flips"], r["s2_rots"], r["s2_rot_deg"]) == (3, 7, 4, 450)
    assert (r["s1_aoi1"], r["s1_aoi2"], r["s1_b2"]) == (2.0, 6.5, 2.0)
    assert r["s1_block_time"] == 4.0 and r["s2_block_time"] == 30.0    # waktu - AOI1 - AOI2
    assert (r["s1_start_ang_A"], r["s1_start_ang_D"], r["s2_start_ang_A"]) == (2.1, "", "")


def test_tanpa_imu_dan_tanpa_eye_tracker_kosong():
    r = row(imu=None, aoi_levels={})
    assert r["s1_flips"] == "" and r["imu_dropped"] == "" and r["diag_uncalibrated"] == ""
    assert r["s1_aoi1"] == "" and r["s1_block_time"] == ""


def test_soal_belum_dimainkan_kosong():
    res = [RESULTS[0], dict(RESULTS[1], status="", time_s=None, reset_before_s=None, reset_manual=False)]
    r = row(results=res)
    assert r["n_solved"] == 1 and r["total_time"] == 12.5
    assert (r["s2_status"], r["s2_time_s"], r["s2_flips"], r["s2_aoi2"], r["s2_reset_manual"]) == (
        "", "", "", "", "")


def test_tulis_csv_dan_header_berbeda_ke_file_lain(tmp_path):
    p1 = append_research_row(row(), 2, out_dir=tmp_path)
    p2 = append_research_row(row(session_id="s2"), 2, out_dir=tmp_path)
    assert p1 == p2 and p1.endswith("sessions.csv")
    with open(p1, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [r["session_id"] for r in rows] == ["20261204-101500", "s2"]
    assert list(rows[0]) == fields(2)
    assert rows[0]["s2_status"] == "timeout"

    res3 = RESULTS + [dict(RESULTS[1], index=2, level=8, variant="8a")]
    p3 = append_research_row(row(results=res3), 3, out_dir=tmp_path)
    assert p3.endswith("sessions_3soal.csv")                  # file lama tidak rusak
    with open(p1, newline="", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 2


def test_header_berbeda_tidak_ditulis_ke_file_2soal_yang_lama(tmp_path):
    for name in ("sessions.csv", "sessions_2soal.csv"):
        (tmp_path / name).write_text("session_id,kolom_lama\nx,1\n", encoding="utf-8")
    from bdt.data.research_results import append_research_row
    paths = [append_research_row({"session_id": i}, 2, out_dir=str(tmp_path)) for i in ("a", "b")]
    assert [p.replace("\\", "/").rsplit("/", 1)[1] for p in paths] == ["sessions_2soal_2.csv"] * 2
    assert (tmp_path / "sessions_2soal.csv").read_text(encoding="utf-8").count("\n") == 2
    assert (tmp_path / "sessions_2soal_2.csv").read_text(encoding="utf-8").count("session_id") == 1
