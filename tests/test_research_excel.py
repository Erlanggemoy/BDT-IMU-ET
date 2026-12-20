from bdt.data import research_excel as rx
from bdt.data.research_results import make_research_row

SETTINGS = {"levels": ["1b", "5b"], "time_limits": [30, 90], "reset_hold_s": 1.0, "orient_tol_deg": 45}


def _session(sid, name="Budi", age=20, gender="male", status2="selesai", **kw):
    res = [{"index": 0, "level": 1, "variant": "1b", "limit_s": 30.0, "status": "selesai", "time_s": 4.0,
            "reset_before_s": None, "reset_manual": False},
           {"index": 1, "level": 5, "variant": "5b", "limit_s": 90.0, "status": status2, "time_s": 10.0,
            "reset_before_s": 5.0, "reset_manual": False}]
    imu = {"levels": {1: {"flips": 2, "rots": 0, "deg": 0}, 5: {"flips": 1, "rots": 2, "deg": 180}}}
    aoi = {1: {"AOI1": 0.5, "AOI2": 1.5, "B1": 1.0, "B2": 0.5}, 5: {"AOI1": 0, "AOI2": 2.0, "B4": 2.0}}
    row = make_research_row(session_id=sid, name=name, age=age, gender=gender, normal_pattern=rx.NORMAL_PATTERN,
                            results=res, settings=SETTINGS, imu=imu, aoi_levels=aoi, **kw)
    return {k: "" if v is None else str(v) for k, v in row.items()}       # seperti hasil baca CSV


def _ev(sid, level, seq, t, block, a, b, kind="flip", rot=0, phase="soal"):
    return {"session_id": sid, "level": str(level), "phase": phase, "seq": str(seq), "t_ms": str(t),
            "block": block, "from_node": f"{block}{a}", "to_node": f"{block}{b}", "kind": kind, "rot_deg": str(rot)}


def _pat(sid, level, seq, pattern, phase="soal"):
    return {"session_id": sid, "level": str(level), "phase": phase, "seq": str(seq), "pattern": pattern}


def _aoi(sid, level, seq, t, dur, zone):
    return {"session_id": sid, "level": str(level), "seq": str(seq), "t_ms": str(t), "dur_ms": str(dur), "zone": zone}


S = "20270101-100000"
EVENTS = [_ev(S, 1, 1, 2200, "C", 1, 2), _ev(S, 1, 2, 3500, "B", 1, 2),
          _ev(S, 5, 1, 900, "C", 2, 1, phase="reset"),
          _ev(S, 5, 1, 3000, "D", 1, 5), _ev(S, 5, 2, 5000, "D", 5, 3, "rotate", 180)]
PATTERNS = [_pat(S, 1, 0, "1111"), _pat(S, 1, 1, "1121"), _pat(S, 1, 2, "1221"),
            _pat(S, 5, 0, "1221", "reset"), _pat(S, 5, 0, "1111"), _pat(S, 5, 1, "1115"), _pat(S, 5, 2, "1113")]
VISITS = [_aoi(S, 1, 1, 200, 1000, "A"), _aoi(S, 1, 2, 1201, 799, "B"), _aoi(S, 5, 1, 0, 2000, "D")]


def _data():
    people, _ = rx.pick_participants([_session(S)])
    return rx.participant_data(people[0], EVENTS, PATTERNS, VISITS)


def test_nama_sama_memakai_sesi_terbaru():
    people, warn = rx.pick_participants([
        _session("20270103-100000", " budi  "), _session(S), _session("20270102-100000", "Sari", 21, "female")])
    assert [(p["id"], p["session"]["session_id"]) for p in people] == [
        ("P01", "20270103-100000"), ("P02", "20270102-100000")]
    assert warn == []


def test_nama_sama_usia_beda_tidak_ditimpa():
    people, warn = rx.pick_participants([_session(S), _session("20270102-100000", age=35)])
    assert len(people) == 2 and len(warn) == 1 and "Budi" in warn[0]


def test_jeda_di_luar_monitor_masuk_urutan():
    t = _data()["trials"][0]
    assert [(r["t_ms"], r["dur_ms"], r["area"]) for r in t["timeline"]] == [
        (0, 200, rx.OFF_MONITOR), (200, 1000, "A"), (1201, 799, "B"),       # jeda 1 ms = pembulatan
        (2000, 2000, rx.OFF_MONITOR)]


def test_mata_saat_itu_memperhitungkan_keterlambatan_imu():
    d = _data()
    # flip C tercatat 2,2 dtk (di luar monitor) tetapi terjadi sekitar 1,9 dtk, saat melihat B
    assert [m["area"] for m in d["trials"][0]["moves"]] == ["B", rx.OFF_MONITOR]
    assert d["trials"][0]["off_share"] == 0.5 and d["trials"][1]["off_share"] == 1.0


def test_persentase_waktu_dan_gerakan_di_luar_monitor():
    s, gagal = _session(S), _session("20270102-100000", "Sari")     # Sari: tanpa data tatapan dan gerakan
    gagal.update(s2_block_time="", s1_flips="", s2_flips="")
    wb, people, _ = rx.build_workbook([s, gagal], EVENTS, PATTERNS, VISITS)
    assert [t["off_time_share"] for t in people[0]["trials"]] == [0.5, 0.8]     # 2 dari 4 dtk, 8 dari 10 dtk
    ws = wb["Overall"]
    sel = lambda r: {ws.cell(3, c).value: ws.cell(r, c) for c in range(2, ws.max_column + 1)}
    budi, sari = sel(4), sel(5)
    assert budi[rx.OFF_TIME_HEAD].value == 10 / 14 and budi[rx.OFF_TIME_HEAD].number_format == "0%"
    assert budi[rx.OFF_MOVES_HEAD].value == 0.75
    assert budi[rx.OFF_MOVES_HEAD].number_format == '0%" (3 dari 4)"'
    assert sari[rx.OFF_TIME_HEAD].value is None and sari[rx.OFF_MOVES_HEAD].value is None
    raport = [[c.value for c in r] for r in wb["Raport Peserta 1"].iter_rows()]
    i = next(i for i, r in enumerate(raport) if rx.OFF_TIME_HEAD in r)
    k = raport[i].index(rx.OFF_TIME_HEAD)
    assert raport[i][k + 1] == rx.OFF_MOVES_HEAD and raport[i + 1][k:k + 2] == [0.5, 0.5]


def test_rotasi_180_dihitung_dua_dan_reset_tidak_ikut():
    t = _data()["trials"][1]
    assert t["flips"] == [0, 0, 0, 1] and t["rots"] == [0, 0, 0, 2]
    assert (sum(t["flips"]), sum(t["rots"])) == (t["n_flips"], t["n_rots"])
    assert [m["text"] for m in t["moves"]] == ["flip D1 → D5", "rotasi 180° D5 → D3"]
    assert t["sequence"] == "1111 → 1115 → 1113"        # belum goal


def test_catatan_tatapan_belum_sinkron_atau_tidak_ada():
    p = rx.pick_participants([_session(S)])[0][0]
    assert rx.participant_data(p, EVENTS, PATTERNS, VISITS)["notes"] == []
    lama = [_aoi(S, 1, 1, 0, 100, "A"), _aoi(S, 5, 1, 0, 100, "D")]
    assert rx.participant_data(p, EVENTS, PATTERNS, lama)["notes"] == [rx.NOTE_UNSYNCED]
    d = rx.participant_data(p, EVENTS, PATTERNS, [])
    assert d["notes"] == [rx.NOTE_NO_EYE]
    assert d["trials"][0]["timeline"] == [] and d["trials"][0]["moves"][0]["area"] is None
    assert d["trials"][0]["off_share"] is None


def test_workbook_lengkap():
    wb, people, warn = rx.build_workbook([_session(S), _session("20270102-100000", "=Sari", status2="timeout")],
                                         EVENTS, PATTERNS, VISITS)
    assert wb.sheetnames == ["Overall", "Raport Peserta 1", "Timestamp Peserta 1",
                             "Raport Peserta 2", "Timestamp Peserta 2"]
    ws = wb["Overall"]
    row = {ws.cell(3, c).value: ws.cell(4, c).value for c in range(2, ws.max_column + 1)}
    assert row["ID"] == "P01" and row["Waktu Penyelesaian Soal 2"] == 10 and row["Total Rotasi Soal 2"] == 2
    assert row["Total Waktu Melihat Soal"] == 3.5 and row["Total Waktu di Luar Monitor"] == 10.0
    assert "Rata-Rata Menyelesaikan Soal" not in row
    assert ws["C5"].value == "=Sari" and ws["C5"].data_type == "s"
    assert "timeout" in [c.value for c in ws[5]]
    ts = [[c.value for c in r] for r in wb["Timestamp Peserta 1"].iter_rows()]
    judul = [i for i, r in enumerate(ts) if str(r[1]).startswith("Soal ")]
    assert len(judul) == 2 and judul[1] - judul[0] > 5      # Soal 2 di bawah daftar Soal 1
    assert warn and "P02" in warn[0]


def test_catatan_alat_dan_sesi_lama_dari_kamera():
    s = _session(S)
    s.update(imu_stuck="C", imu_dropped="A", solved_by="")
    wb, people, _ = rx.build_workbook([s], EVENTS, PATTERNS, VISITS)
    assert "sensor blok C macet" in people[0]["notes"][0] and rx.NOTE_CAMERA in people[0]["notes"]
    ws = wb["Overall"]
    assert ws.cell(3, ws.max_column).value == "Catatan Alat" and "blok A" in ws.cell(4, ws.max_column).value


def test_urutan_tatapan_dipotong_di_waktu_selesai():
    visits = [_aoi(S, 1, 1, 0, 1000, "A"), _aoi(S, 1, 2, 1000, 900, "B"), _aoi(S, 1, 3, 1900, 50, "C")]
    t = rx.gaze_timeline(visits, 1500)
    assert [(r["t_ms"], r["dur_ms"], r["area"]) for r in t] == [(0, 1000, "A"), (1000, 500, "B")]
