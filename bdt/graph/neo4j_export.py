"""Data sequence mode riset -> graph Neo4j (tanpa koneksi, mudah dites).

Sumber (folder data/research): sessions*.csv, imu_events.csv, imu_patterns.csv.
Satu graph per peserta per soal (level); fase reset hanya ikut bila include_reset=True.

Model:
  (:Peserta {session_id, nama, umur, gender, timestamp, normal_pattern})
    -[:MENGERJAKAN {urutan}]-> (:Soal {key, session_id, level, variant, pola_goal, fase, status, ...})

  Graph per blok   : (:State {key, block, state, node:"A1"}) -[:TRANSISI {seq, t_ms, kind, ...}]-> (:State)
                     (:Soal)-[:AWAL]->(:State)   state tiap blok saat soal mulai
                     (:Soal)-[:BLOK]->(:Blok {nama:"Block"})-[:AWAL]->(:State)   pusat graph, ke A1..D1
                     self-loop (flip putih ke putih) = edge TRANSISI dari node ke dirinya sendiri
  Graph pola papan : (:Pola {key, pattern:"5611", A..D, awal, akhir, goal, kunjungan})
                     -[:LANGKAH {seq, t_ms, block, from_node, to_node, kind}]-> (:Pola)
                     (:Soal)-[:POLA_AWAL]->(:Pola)
   Graph tatapan    : (:Zona {key, zona:"Timer"|"A".."D", posisi, total_ms, kunjungan, awal, akhir})
                     -[:PINDAH {seq, t_ms, dur_ms}]-> (:Zona)      sumber: aoi_events.csv
                     (:Soal)-[:ZONA_AWAL]->(:Zona)
                     Hierarki: (:Soal)-[:MONITOR]->(:Area Monitor)-[:MEMUAT]->(:Zona Timer)
                               (:Area Monitor)-[:MEMUAT]->(:Area Soal)-[:MEMUAT]->(:Zona A..D)
                     Area Soal = AOI2; berbeda dari node :Soal (soal tes).

Semua node memakai kunci unik (key) dan semua edge di-MERGE dengan seq, sehingga impor ulang
tidak membuat data dobel.
"""
import csv
import glob
import json
import os

from bdt.config import LEVEL_ANSWERS, NORMAL_PATTERN

BLOCKS = ("A", "B", "C", "D")
PHASE_TASK = "soal"
PHASE_RESET = "reset"
ZONE_POS = {"Timer": "stopwatch (AOI1)", "A": "kiri-atas", "B": "kanan-atas", "C": "kiri-bawah", "D": "kanan-bawah"}
SOAL_ZONES = ("A", "B", "C", "D")         # bagian dari area Soal (AOI2)
MIN_VISIT_MS = 100      # kunjungan lebih singkat = lirikan sekilas / tatapan melompat di batas AOI


# ---------------------------------------------------------------- baca CSV

def _read(path):
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_dir(folder):
    """Baca semua CSV riset di folder. sessions.csv dan sessions_<n>soal.csv digabung."""
    sessions = []
    for p in sorted(glob.glob(os.path.join(folder, "sessions*.csv"))):
        sessions += _read(p)
    return (sessions, _read(os.path.join(folder, "imu_events.csv")),
            _read(os.path.join(folder, "imu_patterns.csv")))
    
def load_aoi(folder):
    """Baca aoi_events.csv (daftar kosong bila belum ada)."""
    return _read(os.path.join(folder, "aoi_events.csv"))


def clean_visits(rows, min_ms=MIN_VISIT_MS):
    """Baris aoi_events.csv satu soal -> urutan kunjungan bersih.

    Kunjungan < min_ms dibuang, lalu kunjungan berurutan di zona yang sama digabung
    (A, lirikan 40 ms ke B, A  ->  satu kunjungan A).
    """
    out = []
    for r in sorted(rows, key=lambda r: int(r["seq"])):
        dur = int(r["dur_ms"])
        if dur < min_ms or r["zone"] not in ZONE_POS:
            continue
        if out and out[-1]["zone"] == r["zone"]:
            out[-1]["dur_ms"] += dur
        else:
            out.append({"zone": r["zone"], "t_ms": int(r["t_ms"]), "dur_ms": dur})
    return out


def _num(v):
    """'12.5' -> 12.5, '3' -> 3, '' -> None."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except ValueError:
        return v
    return int(f) if f.is_integer() and "." not in str(v) else f


# ---------------------------------------------------------------- bangun graph

def _trial_key(sid, level, phase):
    return f"{sid}|{level}" if phase == PHASE_TASK else f"{sid}|{level}|{phase}"


def _session_trials(row):
    """{level: info soal} dari kolom s1_, s2_, ... satu baris sessions.csv."""
    out = {}
    i = 1
    while f"s{i}_level" in row:
        p = f"s{i}_"
        lvl = _num(row.get(p + "level"))
        if lvl is not None:
            out[lvl] = {"urutan": i,
                        **{k: _num(row.get(p + k)) for k in
                           ("limit_s", "time_s", "reset_before_s", "flips", "rots", "rot_deg")},
                        "variant": row.get(p + "variant", ""), "status": row.get(p + "status", ""),
                        "reset_manual": _num(row.get(p + "reset_manual"))}
        i += 1
    return out


def _goal(variant, normal_pattern):
    """Pola gambar soal dari kunci jawaban, mis. '5b' -> '5643'.

    Kosong bila varian tidak dikenal, atau sesi direkam dengan NORMAL_PATTERN yang berbeda dari
    config sekarang (gambar soal dan kuncinya lain).
    """
    if normal_pattern is not None and bool(normal_pattern) != bool(NORMAL_PATTERN):
        return ""
    return "".join(str(s) for s in LEVEL_ANSWERS.get(variant, ()))


def build_graph(sessions, events, patterns, include_reset=False, only_sessions=None, aoi=None, min_visit_ms=MIN_VISIT_MS):
    """Kembalikan dict daftar baris untuk tiap jenis node/edge (siap untuk UNWIND)."""
    phases = {PHASE_TASK, PHASE_RESET} if include_reset else {PHASE_TASK}
    keep = (lambda sid: sid in only_sessions) if only_sessions else (lambda sid: True)

    sess = {r["session_id"]: r for r in sessions if keep(r["session_id"])}

    # pola: buang baris kembar (data lama: seq 0 tercatat dua kali), urutkan per soal
    trials = {}
    seen = set()
    for p in patterns:
        sid, phase = p["session_id"], p["phase"]
        if not keep(sid) or phase not in phases:
            continue
        lvl, seq = int(p["level"]), int(p["seq"])
        if (sid, lvl, phase, seq) in seen:
            continue
        seen.add((sid, lvl, phase, seq))
        t = trials.setdefault((sid, lvl, phase), {"variant": p.get("variant", ""), "patterns": [],
                                                  "events": {}})
        t["patterns"].append(p)
    for e in events:
        sid, phase = e["session_id"], e["phase"]
        if not keep(sid) or phase not in phases:
            continue
        t = trials.setdefault((sid, int(e["level"]), phase),
                              {"variant": e.get("variant", ""), "patterns": [], "events": {}})
        t["events"].setdefault(int(e["seq"]), e)
    for a in aoi or []:                 # tatapan hanya tercatat di fase soal
        sid = a["session_id"]
        if not keep(sid):
                continue
        t = trials.setdefault((sid, int(a["level"]), PHASE_TASK),
                              {"variant": a.get("variant", ""), "patterns": [], "events": {}})
        t.setdefault("aoi", []).append(a)

    g = {k: [] for k in ("peserta", "soal", "state", "awal", "transisi", "pola", "pola_awal",
                         "langkah", "zona", "zona_awal", "pindah", "area", "monitor", "memuat_area", "memuat_zona",
                         "blok", "blok_awal")}

    for sid in sorted({k[0] for k in trials} | set(sess)):
        r = sess.get(sid, {})
        g["peserta"].append({"session_id": sid, "nama": r.get("name", ""), "umur": _num(r.get("age")),
                             "gender": r.get("gender", ""), "timestamp": r.get("timestamp", ""),
                             "normal_pattern": _num(r.get("normal_pattern")),
                             "diag_uncalibrated": r.get("diag_uncalibrated", "")})

    info_by_sid = {sid: _session_trials(r) for sid, r in sess.items()}

    for (sid, lvl, phase), t in sorted(trials.items()):
        key = _trial_key(sid, lvl, phase)
        info = info_by_sid.get(sid, {}).get(lvl, {}) if phase == PHASE_TASK else {}
        variant = info.get("variant") or t["variant"]
        g["soal"].append({"key": key, "session_id": sid, "level": lvl, "fase": phase,
                          "variant": variant,
                          "pola_goal": _goal(variant, _num(sess.get(sid, {}).get("normal_pattern"))),
                          "urutan": info.get("urutan"), "status": info.get("status", ""),
                          **{k: info.get(k) for k in ("limit_s", "time_s", "reset_before_s",
                                                      "reset_manual", "flips", "rots", "rot_deg")}})

        pats = sorted(t["patterns"], key=lambda p: int(p["seq"]))
        evs = [t["events"][s] for s in sorted(t["events"])]

        # ---- graph per blok
        states = {}

        def state(block, st):
            node = f"{block}{st}"
            k = f"{key}|{node}"
            if k not in states:
                states[k] = {"key": k, "soal": key, "session_id": sid, "level": lvl, "fase": phase,
                             "block": block, "state": _num(st), "node": node}
            return k

        if pats:
            for b in BLOCKS:
                st = pats[0].get(b, "")
                if st not in ("", "-"):
                    g["awal"].append({"soal": key, "state": state(b, st)})
        for e in evs:
            g["transisi"].append({
                "src": state(e["block"], e["from_state"]), "dst": state(e["block"], e["to_state"]),
                "seq": int(e["seq"]), "t_ms": _num(e["t_ms"]), "time": e.get("time", ""),
                "kind": e["kind"], "rot_deg": _num(e["rot_deg"]), "self_loop": e["self_loop"] == "1",
                "from_face": e.get("from_face", ""), "to_face": e.get("to_face", "")})
        g["state"] += states.values()

        # node Block -> state awal tiap blok (pola seq 0, normalnya A1..D1)
        if states:
            root = f"{key}|Block"
            g["blok"].append({"key": root, "soal": key, "session_id": sid, "level": lvl, "fase": phase,
                              "nama": "Block", "perpindahan": len(evs)})
            for b in BLOCKS:
                st = pats[0].get(b, "") if pats else ""
                if st not in ("", "-"):
                    g["blok_awal"].append({"src": root, "dst": state(b, st)})

        # ---- graph tatapan (Timer + zona A-D)
        gaze = clean_visits(t.get("aoi", []), min_visit_ms)
        if gaze:
            base = {"soal": key, "session_id": sid, "level": lvl, "fase": phase}
            # kelima zona selalu dibuat; zona yang tidak pernah dilihat = 0 ms
            zonas = {zn: {**base, "key": f"{key}|{zn}", "zona": zn, "posisi": pos, "total_ms": 0,
                          "kunjungan": 0, "awal": False, "akhir": False}
                     for zn, pos in ZONE_POS.items()}
            for v in gaze:
                zonas[v["zone"]]["total_ms"] += v["dur_ms"]
                zonas[v["zone"]]["kunjungan"] += 1
            zonas[gaze[0]["zone"]]["awal"] = True
            zonas[gaze[-1]["zone"]]["akhir"] = True
            g["zona"] += zonas.values()
            g["zona_awal"].append({"soal": key, "zona": f"{key}|{gaze[0]['zone']}"})
            for i, (v1, v2) in enumerate(zip(gaze, gaze[1:]), start=1):
                g["pindah"].append({"src": f"{key}|{v1['zone']}", "dst": f"{key}|{v2['zone']}",
                                    "seq": i, "t_ms": v2["t_ms"], "dur_ms": v1["dur_ms"]})

            # hierarki: Monitor -> Timer, Monitor -> Soal (AOI2) -> A..D
            in_soal = [v["zone"] in SOAL_ZONES for v in gaze]
            soal_ms = sum(zonas[zn]["total_ms"] for zn in SOAL_ZONES)
            mon, soal = f"{key}|Monitor", f"{key}|Soal"
            g["area"] += [
                {**base, "key": mon, "nama": "Monitor", "total_ms": soal_ms + zonas["Timer"]["total_ms"],
                 "pindah": len(gaze) - 1, "zona_dilihat": sum(1 for z in zonas.values() if z["kunjungan"])},
                {**base, "key": soal, "nama": "Soal", "total_ms": soal_ms,
                 # berapa kali tatapan masuk ke area soal (dari Timer atau di awal)
                 "kunjungan": sum(1 for i, s in enumerate(in_soal) if s and (i == 0 or not in_soal[i - 1]))}]
            g["monitor"].append({"soal": key, "area": mon})
            g["memuat_area"].append({"src": mon, "dst": soal})
            g["memuat_zona"] += [{"src": mon, "dst": f"{key}|Timer"}] + \
                                [{"src": soal, "dst": f"{key}|{zn}"} for zn in SOAL_ZONES]

        # ---- graph pola papan
        if not pats:
            continue
        visits = {}
        for p in pats:
            visits[p["pattern"]] = visits.get(p["pattern"], 0) + 1
        first, last = pats[0]["pattern"], pats[-1]["pattern"]
        solved = info.get("status") == "selesai"
        for pat, n in visits.items():
            some = next(p for p in pats if p["pattern"] == pat)
            g["pola"].append({"key": f"{key}|{pat}", "soal": key, "session_id": sid, "level": lvl,
                              "fase": phase, "pattern": pat,
                              **{b: _num(some.get(b)) if some.get(b) != "-" else None for b in BLOCKS},
                              "awal": pat == first, "akhir": pat == last,
                              "goal": pat == last and solved, "kunjungan": n})
        g["pola_awal"].append({"soal": key, "pola": f"{key}|{first}"})
        ev_by_seq = t["events"]
        for prev, cur in zip(pats, pats[1:]):
            seq = int(cur["seq"])
            e = ev_by_seq.get(seq, {})
            g["langkah"].append({"src": f"{key}|{prev['pattern']}", "dst": f"{key}|{cur['pattern']}",
                                 "seq": seq, "t_ms": _num(cur["t_ms"]), "block": e.get("block", ""),
                                 "from_node": e.get("from_node", ""), "to_node": e.get("to_node", ""),
                                 "kind": e.get("kind", ""), "self_loop": e.get("self_loop") == "1"})
    return g


# ---------------------------------------------------------------- Cypher

CONSTRAINTS = [
    "CREATE CONSTRAINT peserta_id IF NOT EXISTS FOR (n:Peserta) REQUIRE n.session_id IS UNIQUE",
    "CREATE CONSTRAINT soal_key IF NOT EXISTS FOR (n:Soal) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT state_key IF NOT EXISTS FOR (n:State) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT pola_key IF NOT EXISTS FOR (n:Pola) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT zona_key IF NOT EXISTS FOR (n:Zona) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT area_key IF NOT EXISTS FOR (n:Area) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT blok_key IF NOT EXISTS FOR (n:Blok) REQUIRE n.key IS UNIQUE",
]

_QUERIES = [
    ("peserta", "UNWIND $rows AS r MERGE (n:Peserta {session_id: r.session_id}) SET n += r"),
    ("soal", "UNWIND $rows AS r MERGE (n:Soal {key: r.key}) SET n += r "
             "WITH n, r MATCH (p:Peserta {session_id: r.session_id}) "
             "MERGE (p)-[m:MENGERJAKAN]->(n) SET m.urutan = r.urutan"),
    ("state", "UNWIND $rows AS r MERGE (n:State {key: r.key}) SET n += r"),
    ("awal", "UNWIND $rows AS r MATCH (s:Soal {key: r.soal}), (n:State {key: r.state}) "
             "MERGE (s)-[:AWAL]->(n)"),
    ("transisi", "UNWIND $rows AS r MATCH (a:State {key: r.src}), (b:State {key: r.dst}) "
                 "MERGE (a)-[e:TRANSISI {seq: r.seq}]->(b) SET e += EDGE_PROPS"),
    ("pola", "UNWIND $rows AS r MERGE (n:Pola {key: r.key}) SET n += r"),
    ("pola_awal", "UNWIND $rows AS r MATCH (s:Soal {key: r.soal}), (n:Pola {key: r.pola}) "
                  "MERGE (s)-[:POLA_AWAL]->(n)"),
    ("langkah", "UNWIND $rows AS r MATCH (a:Pola {key: r.src}), (b:Pola {key: r.dst}) "
                "MERGE (a)-[e:LANGKAH {seq: r.seq}]->(b) SET e += EDGE_PROPS"),
        ("zona", "UNWIND $rows AS r MERGE (n:Zona {key: r.key}) SET n += r"),
    ("zona_awal", "UNWIND $rows AS r MATCH (s:Soal {key: r.soal}), (n:Zona {key: r.zona}) "
                  "MERGE (s)-[:ZONA_AWAL]->(n)"),
    ("pindah", "UNWIND $rows AS r MATCH (a:Zona {key: r.src}), (b:Zona {key: r.dst}) "
               "MERGE (a)-[e:PINDAH {seq: r.seq}]->(b) SET e += EDGE_PROPS"),
    ("area", "UNWIND $rows AS r MERGE (n:Area {key: r.key}) SET n += r"),
    ("monitor", "UNWIND $rows AS r MATCH (s:Soal {key: r.soal}), (n:Area {key: r.area}) "
                "MERGE (s)-[:MONITOR]->(n)"),
    ("memuat_area", "UNWIND $rows AS r MATCH (a:Area {key: r.src}), (b:Area {key: r.dst}) "
                    "MERGE (a)-[:MEMUAT]->(b)"),
    ("memuat_zona", "UNWIND $rows AS r MATCH (a:Area {key: r.src}), (b:Zona {key: r.dst}) "
                    "MERGE (a)-[:MEMUAT]->(b)"),
    ("blok", "UNWIND $rows AS r MERGE (n:Blok {key: r.key}) SET n += r "
             "WITH n, r MATCH (s:Soal {key: r.soal}) MERGE (s)-[:BLOK]->(n)"),
    ("blok_awal", "UNWIND $rows AS r MATCH (a:Blok {key: r.src}), (b:State {key: r.dst}) "
                  "MERGE (a)-[:AWAL]->(b)"),
]
# properti edge = semua kolom kecuali src/dst (kunci node), tanpa butuh plugin APOC
_EDGE_PROPS = "r {.*, src: null, dst: null}"


def statements(graph):
    """[(cypher, rows)] berurutan; constraint dulu, lalu node, lalu edge. Daftar kosong dilewati."""
    out = [(c, None) for c in CONSTRAINTS]
    for name, q in _QUERIES:
        rows = graph.get(name, [])
        if rows:
            out.append((q.replace("EDGE_PROPS", _EDGE_PROPS), rows))
    return out


def literal(v):
    """Nilai Python -> literal Cypher (untuk file .cypher)."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, dict):
        return "{" + ", ".join(f"`{k}`: {literal(x)}" for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(literal(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)   # string "..." ala JSON juga sah di Cypher


def to_cypher_text(stmts):
    """Gabungkan statement jadi satu skrip; $rows diganti literal agar bisa di-paste ke Neo4j Browser."""
    parts = ["// Dibuat oleh tools/export_neo4j.py. Aman dijalankan ulang (MERGE)."]
    for q, rows in stmts:
        if rows is not None:
            q = q.replace("UNWIND $rows AS r", "UNWIND " + literal(rows) + " AS r", 1)
        parts.append(q + ";")
    return "\n\n".join(parts) + "\n"


def summary(graph):
    """Ringkasan jumlah untuk dicetak CLI."""
    return {k: len(v) for k, v in graph.items()}
