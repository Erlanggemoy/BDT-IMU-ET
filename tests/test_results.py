import datetime

from bdt.data.results import (FIELDS, append_session, available_level_counts, build_leaderboard,
                     load_sessions, make_session_row, player_key)

NOW = datetime.datetime(2026, 11, 17, 10, 30, 5)


def data(name="Budi", n=2, total=60.0, aoi1=5.0, aoi2=20.0, imu=True, age=20, skipped=(), eye=True):
    return {
        "name": name, "age_real": age, "total_time": total, "skipped": list(skipped),
        "levels": [round(total / n, 2)] * n,
        "aoi": {"AOI1": aoi1 if eye else 0.0, "AOI2": aoi2 if eye else 0.0,
                "B1": 1.0, "B2": 2.0, "B3": 3.0, "B4": 4.0} if eye else
               {"AOI1": 0.0, "AOI2": 0.0, "B1": 0.0, "B2": 0.0, "B3": 0.0, "B4": 0.0},
        "aoi_levels": {i: {"AOI2": aoi2 / n} for i in range(1, n + 1)},
        "imu": {"total": {"flips": 6, "rots": 4, "deg": 360},
                "levels": {1: {"flips": 5, "rots": 1, "deg": 90}}} if imu else None,
    }


def sess(name="Budi", total=60.0, n=2, aoi2=20.0, flips=6, rots=4, age=20, gender="male", ts="2026-11-17T10:00:00"):
    return {"timestamp": ts, "name": name, "age": age, "gender": gender, "n_levels": n,
            "total_time": total, "aoi2_time": aoi2, "flips": flips, "rots": rots}


# ---------------------------------------------------------------- baris sesi
def test_make_session_row_lengkap():
    row = make_session_row(data(skipped=[2]), "male", now=NOW)
    assert set(row) == set(FIELDS)
    assert row["session_id"] == "20261117-103005" and row["timestamp"] == "2026-11-17T10:30:05"
    assert (row["n_levels"], row["skipped"], row["total_time"]) == (2, "2", 60.0)
    assert (row["t1"], row["t2"]) == (30.0, 30.0)
    assert (row["aoi1_time"], row["aoi2_time"], row["b3"]) == (5.0, 20.0, 3.0)
    assert (row["aoi2_l1"], row["aoi2_l2"]) == (10.0, 10.0)
    assert (row["flips"], row["rots"]) == (6, 4)
    assert (row["flips_l1"], row["rots_l1"]) == (5, 1)


def test_level_tidak_dimainkan_kosong_dan_level_tanpa_kejadian_imu_nol():
    row = make_session_row(data(n=2), "male", now=NOW)
    for k in ("t3", "t8", "aoi2_l3", "flips_l3", "rots_l8"):
        assert row[k] == ""                      # tidak dimainkan: kosong
    assert (row["flips_l2"], row["rots_l2"]) == (0, 0)   # dimainkan, IMU aktif, tanpa kejadian: 0


def test_tanpa_imu_kolom_kosong():
    row = make_session_row(data(imu=False), "male", now=NOW)
    for k in ("flips", "rots", "flips_l1", "rots_l2"):
        assert row[k] == ""
    assert row["aoi2_time"] == 20.0              # eye tracker tetap terisi


def test_tanpa_eye_tracker_kolom_kosong():
    row = make_session_row(data(eye=False), "male", now=NOW)
    for k in ("aoi1_time", "aoi2_time", "aoi2_l1", "b1", "b4"):
        assert row[k] == ""
    assert row["flips"] == 6                     # IMU tetap terisi


def test_skipped_beberapa_level_diurutkan():
    assert make_session_row(data(n=5, skipped=[5, 2]), "male", now=NOW)["skipped"] == "2;5"
    assert make_session_row(data(), "male", now=NOW)["skipped"] == ""


# ---------------------------------------------------------------- simpan dan baca
def test_append_dan_load_bolak_balik(tmp_path):
    path = str(tmp_path / "data" / "s.csv")      # folder belum ada
    append_session(make_session_row(data("Budi", skipped=[2]), "male", now=NOW), path)
    append_session(make_session_row(data("Sari, S.", imu=False, age=30, eye=False), "female", now=NOW), path)
    rows = load_sessions(path)
    assert [r["name"] for r in rows] == ["Budi", "Sari, S."]            # koma di nama aman
    a, b = rows
    assert a["skipped"] == [2] and a["level_times"][:3] == [30.0, 30.0, None]
    assert a["aoi2_levels"][:2] == [10.0, 10.0] and a["b"] == [1.0, 2.0, 3.0, 4.0]
    assert a["flips_levels"][:3] == [5, 0, None] and a["flips"] == 6
    assert b["flips"] is None and b["aoi2_time"] is None and b["b"] == [None] * 4 and b["skipped"] == []
    assert open(path, encoding="utf-8").read().count("session_id") == 1   # header sekali


def test_load_file_belum_ada_dan_baris_rusak(tmp_path):
    assert load_sessions(str(tmp_path / "tidak_ada.csv")) == []
    path = str(tmp_path / "s.csv")
    append_session(make_session_row(data(), "male", now=NOW), path)
    with open(path, "a", encoding="utf-8") as f:
        f.write("x,y,Rusak,abc\n")               # kolom kurang dan usia bukan angka
    assert len(load_sessions(path)) == 1


# ---------------------------------------------------------------- leaderboard
def test_urut_waktu_tercepat_dan_peringkat():
    rows = build_leaderboard([sess("A", 90), sess("B", 50), sess("C", 70)], 2)
    assert [(r["rank"], r["name"]) for r in rows] == [(1, "B"), (2, "C"), (3, "A")]


def test_satu_baris_per_pemain_sesi_tercepat():
    rows = build_leaderboard([sess("A", 90, ts="1"), sess("A", 55, ts="2"), sess("A", 70, ts="3")], 2)
    assert len(rows) == 1 and rows[0]["total_time"] == 55


def test_nama_beda_kapital_dianggap_pemain_sama_tapi_usia_beda_tidak():
    rows = build_leaderboard([sess("budi", 80), sess("BUDI ", 60), sess("Budi", 70, age=21)], 2)
    assert len(rows) == 2


def test_dikelompokkan_per_jumlah_level():
    ss = [sess("A", 40, n=1), sess("B", 100, n=2)]
    assert [r["name"] for r in build_leaderboard(ss, 2)] == ["B"]
    assert available_level_counts(ss) == [1, 2]


def test_rata_rata_per_level():
    r = build_leaderboard([sess("A", 80, n=4, aoi2=20, flips=8, rots=2)], 4)[0]
    assert (r["avg_aoi2"], r["avg_flips"], r["avg_rots"]) == (5.0, 2.0, 0.5)


def test_tanpa_data_rata_rata_none():
    r = build_leaderboard([sess("A", aoi2=None, flips=None, rots=None)], 2)[0]
    assert r["avg_aoi2"] is None and r["avg_flips"] is None and r["avg_rots"] is None


def test_limit_dan_kosong():
    ss = [sess(f"P{i}", 50 + i) for i in range(15)]
    assert len(build_leaderboard(ss, 2, limit=10)) == 10
    assert len(build_leaderboard(ss, 2, limit=None)) == 15
    assert build_leaderboard([], 2) == []


def test_player_key():
    assert player_key(" Budi ", "20", "male") == ("budi", 20, "male")
