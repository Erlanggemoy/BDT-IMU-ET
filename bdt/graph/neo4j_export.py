"""Data sequence mode riset -> graph Neo4j (tanpa koneksi, mudah dites).

Sumber (folder data/research): sessions*.csv, imu_events.csv, imu_patterns.csv.
Satu graph per peserta per soal (level); fase reset hanya ikut bila include_reset=True.

Model:
  (:Peserta {session_id, nama, umur, gender, timestamp, normal_pattern})
    -[:MENGERJAKAN {urutan}]-> (:Soal {key, session_id, level, variant, fase, status, time_s, ...})

  Graph per blok   : (:State {key, block, state, node:"A1"}) -[:TRANSISI {seq, t_ms, kind, ...}]-> (:State)
                     (:Soal)-[:AWAL]->(:State)   state tiap blok saat soal mulai
                     self-loop (flip putih ke putih) = edge TRANSISI dari node ke dirinya sendiri
  Graph pola papan : (:Pola {key, pattern:"5611", A..D, awal, akhir, goal, kunjungan})
                     -[:LANGKAH {seq, t_ms, block, from_node, to_node, kind}]-> (:Pola)
                     (:Soal)-[:POLA_AWAL]->(:Pola)

Semua node memakai kunci unik (key) dan semua edge di-MERGE dengan seq, sehingga impor ulang
tidak membuat data dobel.
"""
import csv
import glob
import json
import os

BLOCKS = ("A", "B", "C", "D")
PHASE_TASK = "soal"
PHASE_RESET = "reset"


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


def build_graph(sessions, events, patterns, include_reset=False, only_sessions=None):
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

    g = {k: [] for k in ("peserta", "soal", "state", "awal", "transisi", "pola", "pola_awal",
                         "langkah")}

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
        g["soal"].append({"key": key, "session_id": sid, "level": lvl, "fase": phase,
                          "variant": info.get("variant") or t["variant"],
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
