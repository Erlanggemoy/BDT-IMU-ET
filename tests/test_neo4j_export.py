import csv

from bdt.graph import neo4j_export
from bdt.graph.neo4j_export import CONSTRAINTS, build_graph, clean_visits, literal, load_dir, statements, to_cypher_text

SID = "20261204-091418"
SESSION = {"session_id": SID, "timestamp": "2026-12-04T09:14:18", "name": "Bintang", "age": "20",
           "gender": "male", "normal_pattern": "1", "diag_uncalibrated": "",
           "s1_level": "1", "s1_variant": "1b", "s1_limit_s": "30.0", "s1_status": "selesai",
           "s1_time_s": "4.69", "s1_reset_before_s": "", "s1_reset_manual": "", "s1_flips": "2",
           "s1_rots": "0", "s1_rot_deg": "0",
           "s2_level": "5", "s2_variant": "5b", "s2_limit_s": "90.0", "s2_status": "selesai",
           "s2_time_s": "10.7", "s2_reset_before_s": "6.53", "s2_reset_manual": "0", "s2_flips": "4",
           "s2_rots": "0", "s2_rot_deg": "0"}


def _pat(level, phase, seq, t, pattern):
    return {"session_id": SID, "level": str(level), "variant": "1b" if level == 1 else "5b",
            "phase": phase, "seq": str(seq), "t_ms": str(t), "time": "",
            **dict(zip("ABCD", pattern)), "pattern": pattern}


def _ev(level, phase, seq, t, block, a, b, self_loop="0", kind="flip"):
    return {"session_id": SID, "level": str(level), "variant": "1b" if level == 1 else "5b",
            "phase": phase, "seq": str(seq), "t_ms": str(t), "time": "", "block": block,
            "from_state": a, "to_state": b, "from_face": "+Z", "to_face": "-X", "kind": kind,
            "rot_deg": "0", "self_loop": self_loop, "from_node": block + a, "to_node": block + b}


PATTERNS = [_pat(1, "soal", 0, 0, "1111"), _pat(1, "soal", 0, 0, "1111"),     # seq 0 kembar (data lama)
            _pat(1, "soal", 1, 2424, "1121"), _pat(1, "soal", 2, 4266, "1221"),
            _pat(5, "reset", 0, 0, "1221"), _pat(5, "reset", 1, 3266, "1211"),
            _pat(5, "reset", 2, 5313, "1111"),
            _pat(5, "soal", 0, 0, "1111"), _pat(5, "soal", 1, 3309, "5111"),
            _pat(5, "soal", 2, 5047, "5611"), _pat(5, "soal", 3, 7399, "5641"),
            _pat(5, "soal", 4, 10675, "5643")]
EVENTS = [_ev(1, "soal", 1, 2424, "C", "1", "2"), _ev(1, "soal", 2, 4266, "B", "1", "2"),
          _ev(5, "reset", 1, 3266, "C", "2", "1"), _ev(5, "reset", 2, 5313, "B", "2", "1"),
          _ev(5, "soal", 1, 3309, "A", "1", "5"), _ev(5, "soal", 2, 5047, "B", "1", "6"),
          _ev(5, "soal", 3, 7399, "C", "1", "4"), _ev(5, "soal", 4, 10675, "D", "1", "3")]


def graph(**kw):
    return build_graph([SESSION], EVENTS, PATTERNS, **kw)


def by(rows, **kv):
    return [r for r in rows if all(r[k] == v for k, v in kv.items())]


def test_peserta_dan_soal():
    g = graph()
    assert g["peserta"] == [{"session_id": SID, "nama": "Bintang", "umur": 20, "gender": "male",
                             "timestamp": "2026-12-04T09:14:18", "normal_pattern": 1,
                             "diag_uncalibrated": ""}]
    assert [s["key"] for s in g["soal"]] == [f"{SID}|1", f"{SID}|5"]       # reset tidak ikut
    s5 = g["soal"][1]
    assert (s5["variant"], s5["urutan"], s5["status"], s5["time_s"], s5["flips"]) == ("5b", 2, "selesai", 10.7, 4)
    assert s5["reset_before_s"] == 6.53 and s5["reset_manual"] == 0


def test_pola_goal_di_node_soal(monkeypatch):
    monkeypatch.setattr(neo4j_export, "LEVEL_ANSWERS", {"1b": [1, 2, 2, 1], "5b": [5, 6, 4, 3]})
    monkeypatch.setattr(neo4j_export, "NORMAL_PATTERN", True)
    assert {s["variant"]: s["pola_goal"] for s in graph()["soal"]} == {"1b": "1221", "5b": "5643"}
    assert neo4j_export._goal("9z", 1) == ""
    # sesi direkam dengan gambar soal yang lain: jangan menebak
    monkeypatch.setattr(neo4j_export, "NORMAL_PATTERN", False)
    assert {s["pola_goal"] for s in graph()["soal"]} == {""}


def test_graph_per_blok_level_5b():
    g = graph()
    k = f"{SID}|5"
    tr = [t for t in g["transisi"] if t["src"].startswith(k + "|")]
    assert [(t["src"].split("|")[-1], t["dst"].split("|")[-1], t["seq"]) for t in tr] == [
        ("A1", "A5", 1), ("B1", "B6", 2), ("C1", "C4", 3), ("D1", "D3", 4)]
    assert sorted(a["state"].split("|")[-1] for a in by(g["awal"], soal=k)) == ["A1", "B1", "C1", "D1"]
    nodes = sorted(s["node"] for s in by(g["state"], soal=k))
    assert nodes == ["A1", "A5", "B1", "B6", "C1", "C4", "D1", "D3"]
    a5 = by(g["state"], key=f"{k}|A5")[0]
    assert (a5["block"], a5["state"], a5["level"]) == ("A", 5, 5)


def test_state_terpisah_per_soal():
    keys = [s["key"] for s in graph()["state"]]
    assert f"{SID}|1|C1" in keys and f"{SID}|5|C1" in keys and len(keys) == len(set(keys))


def test_graph_pola_papan_dan_seq0_kembar_dibuang():
    g = graph()
    k = f"{SID}|1"
    pola = by(g["pola"], soal=k)
    assert [p["pattern"] for p in pola] == ["1111", "1121", "1221"]
    assert [p["kunjungan"] for p in pola] == [1, 1, 1]
    assert (pola[0]["awal"], pola[-1]["akhir"], pola[-1]["goal"], pola[0]["goal"]) == (True, True, True, False)
    assert (pola[1]["A"], pola[1]["C"]) == (1, 2)
    lk = [x for x in g["langkah"] if x["src"].startswith(k + "|")]
    assert [(x["src"][-4:], x["dst"][-4:], x["block"], x["to_node"]) for x in lk] == [
        ("1111", "1121", "C", "C2"), ("1121", "1221", "B", "B2")]
    assert by(g["pola_awal"], soal=k) == [{"soal": k, "pola": f"{k}|1111"}]


def test_pola_yang_dikunjungi_ulang_jadi_satu_node():
    pats = [_pat(1, "soal", 0, 0, "1111"), _pat(1, "soal", 1, 10, "1121"), _pat(1, "soal", 2, 20, "1111"),
            _pat(1, "soal", 3, 30, "1221")]
    evs = [_ev(1, "soal", 1, 10, "C", "1", "2"), _ev(1, "soal", 2, 20, "C", "2", "1"),
           _ev(1, "soal", 3, 30, "B", "1", "2")]
    g = build_graph([], evs, pats)
    assert {p["pattern"]: p["kunjungan"] for p in g["pola"]} == {"1111": 2, "1121": 1, "1221": 1}
    assert len(g["langkah"]) == 3
    assert g["soal"][0]["status"] == "" and g["pola"][-1]["goal"] is False   # tanpa sessions.csv
    assert g["peserta"][0]["nama"] == ""


def test_self_loop_jadi_edge_ke_node_sendiri():
    g = build_graph([], [_ev(1, "soal", 1, 10, "A", "1", "1", self_loop="1")],
                    [_pat(1, "soal", 0, 0, "1111"), _pat(1, "soal", 1, 10, "1111")])
    t = g["transisi"][0]
    assert t["src"] == t["dst"] == f"{SID}|1|A1" and t["self_loop"] is True
    assert len(by(g["state"], node="A1")) == 1
    assert g["langkah"][0]["src"] == g["langkah"][0]["dst"] and g["langkah"][0]["self_loop"] is True


def test_reset_ikut_bila_diminta_dengan_kunci_terpisah():
    g = graph(include_reset=True)
    assert f"{SID}|5|reset" in [s["key"] for s in g["soal"]]
    r = by(g["soal"], key=f"{SID}|5|reset")[0]
    assert r["fase"] == "reset" and r["status"] == ""
    assert f"{SID}|5|reset|C2" in [s["key"] for s in g["state"]]


def test_filter_sesi():
    g = build_graph([SESSION], EVENTS, PATTERNS, only_sessions={"lain"})
    assert g["soal"] == [] and g["peserta"] == []


def test_blok_tak_terbaca_tidak_punya_state_awal():
    g = build_graph([], [], [_pat(1, "soal", 0, 0, "11-1")])
    assert sorted(a["state"][-2:] for a in g["awal"]) == ["A1", "B1", "D1"]
    assert g["pola"][0]["C"] is None


def test_literal_cypher():
    assert literal(None) == "null" and literal(True) == "true" and literal(3) == "3" and literal(1.5) == "1.5"
    assert literal('a"b\\c') == '"a\\"b\\\\c"'
    assert literal({"x": [1, "y"]}) == '{`x`: [1, "y"]}'


def test_statements_dan_teks_cypher():
    g = graph()
    st = statements(g)
    n = len(CONSTRAINTS)
    assert all("IF NOT EXISTS" in q for q, rows in st[:n]) and all(rows is None for _, rows in st[:n])
    assert all(rows for _, rows in st[n:])
    assert all("$rows" in q for q, _ in st[n:])
    text = to_cypher_text(st)
    assert "$rows" not in text and "EDGE_PROPS" not in text
    assert "MERGE (a)-[e:TRANSISI {seq: r.seq}]->(b) SET e += r {.*, src: null, dst: null}" in text
    assert '"Bintang"' in text and text.count(";") == len(st)


def test_statement_kosong_dilewati():
    st = statements(build_graph([], [], [_pat(1, "soal", 0, 0, "1111")]))
    names = " ".join(q for q, _ in st)
    assert "TRANSISI" not in names and "LANGKAH" not in names and "Pola" in names


def test_load_dir_gabung_sessions(tmp_path):
    def write(name, rows):
        with open(tmp_path / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    write("sessions.csv", [{"session_id": "lama", "name": "X"}])
    write("sessions_2soal.csv", [SESSION])
    write("imu_events.csv", EVENTS)
    write("imu_patterns.csv", PATTERNS)
    sessions, events, patterns = load_dir(str(tmp_path))
    assert [s["session_id"] for s in sessions] == ["lama", SID]
    assert len(events) == len(EVENTS) and len(patterns) == len(PATTERNS)
    assert load_dir(str(tmp_path / "kosong")) == ([], [], [])

# ---- graph tatapan

def _aoi(seq, zone, t_ms, dur_ms, level=1):
    return {"session_id": SID, "level": str(level), "variant": "1b", "seq": str(seq),
            "t_ms": str(t_ms), "dur_ms": str(dur_ms), "zone": zone}


def test_clean_visits_buang_lirikan_lalu_gabung():
    rows = [_aoi(1, "A", 0, 300), _aoi(2, "B", 300, 40), _aoi(3, "A", 340, 200),
            _aoi(4, "Timer", 540, 150)]
    assert clean_visits(rows) == [{"zone": "A", "t_ms": 0, "dur_ms": 500},
                                  {"zone": "Timer", "t_ms": 540, "dur_ms": 150}]


def test_graph_tatapan():
    aoi = [_aoi(1, "Timer", 0, 200), _aoi(2, "A", 200, 300), _aoi(3, "Timer", 500, 150),
           _aoi(4, "A", 650, 100), _aoi(5, "D", 750, 250)]
    g = graph(aoi=aoi)
    z = {r["zona"]: r for r in g["zona"]}
    assert set(z) == {"Timer", "A", "B", "C", "D"}            # zona tak dilihat tetap ada
    assert z["A"]["kunjungan"] == 2 and z["A"]["total_ms"] == 400 and z["A"]["posisi"] == "kiri-atas"
    assert z["B"]["total_ms"] == 0 and z["Timer"]["awal"] and z["D"]["akhir"]
    assert [(e["src"].rsplit("|", 1)[1], e["dst"].rsplit("|", 1)[1], e["seq"]) for e in g["pindah"]] \
        == [("Timer", "A", 1), ("A", "Timer", 2), ("Timer", "A", 3), ("A", "D", 4)]
    assert g["zona_awal"] == [{"soal": f"{SID}|1", "zona": f"{SID}|1|Timer"}]


def test_hierarki_monitor_timer_soal():
    g = graph(aoi=[_aoi(1, "Timer", 0, 200), _aoi(2, "A", 200, 300), _aoi(3, "Timer", 500, 150),
                   _aoi(4, "A", 650, 100), _aoi(5, "D", 750, 250)])
    a = {r["nama"]: r for r in g["area"]}
    assert a["Monitor"]["total_ms"] == 1000 and a["Monitor"]["pindah"] == 4
    assert a["Monitor"]["zona_dilihat"] == 3
    assert a["Soal"]["total_ms"] == 650 and a["Soal"]["kunjungan"] == 2     # A..D = AOI2
    k = f"{SID}|1"
    assert g["monitor"] == [{"soal": k, "area": f"{k}|Monitor"}]
    assert g["memuat_area"] == [{"src": f"{k}|Monitor", "dst": f"{k}|Soal"}]
    assert sorted((e["src"].rsplit("|", 1)[1], e["dst"].rsplit("|", 1)[1]) for e in g["memuat_zona"]) == \
        [("Monitor", "Timer"), ("Soal", "A"), ("Soal", "B"), ("Soal", "C"), ("Soal", "D")]


def test_tanpa_aoi_graph_tatapan_kosong():
    g = graph()
    assert g["zona"] == [] and g["pindah"] == [] and g["area"] == []


# ---- node Block

def test_node_block_ke_state_awal():
    g = graph()
    k = f"{SID}|5"
    n = {r["key"]: r for r in g["blok"]}
    assert n[f"{k}|Block"]["nama"] == "Block" and n[f"{k}|Block"]["perpindahan"] == 4
    assert [e for e in g["blok_awal"] if e["src"] == f"{k}|Block"] == \
        [{"src": f"{k}|Block", "dst": f"{k}|{b}1"} for b in "ABCD"]
    assert len(g["transisi"]) == 6                            # edge flip/rotasi tidak berubah


def test_node_block_tanpa_data_imu():
    g = build_graph([], [], [], aoi=[_aoi(1, "Timer", 0, 200)])
    assert g["blok"] == [] and g["blok_awal"] == []
