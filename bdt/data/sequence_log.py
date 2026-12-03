"""Log urutan langkah IMU per sesi: dua CSV untuk database dan graph per peserta per level.

imu_events.csv   : satu baris per perubahan state blok (flip / rotasi), urut per level dan fase.
imu_patterns.csv : pola keempat blok A B C D sesudah tiap event; seq 0 = pola saat level/fase mulai.

Kode state sama dengan firmware dan State Labelling: 1 putih, 2 merah, 3-6 diagonal (segitiga merah
kanan-atas=3, kanan-bawah=4, kiri-bawah=5, kiri-atas=6). Sel kosong = state blok belum terbaca.
Kolom session_id sama dengan data/sessions.csv sehingga ketiga file bisa digabung.
"""
import csv
import datetime
import os

from bdt.config import BASE_DIR
from bdt.sensors.imu_receiver import face_name

DATA_DIR = os.path.join(BASE_DIR, "data")
EVENTS_FILE = "imu_events.csv"
PATTERNS_FILE = "imu_patterns.csv"

EVENT_FIELDS = ["session_id", "level", "variant", "phase", "seq", "t_ms", "time", "block",
                "from_state", "to_state", "from_face", "to_face", "kind", "rot_deg", "self_loop",
                "from_node", "to_node"]
BASE_PATTERN_FIELDS = ["session_id", "level", "variant", "phase", "seq", "t_ms", "time"]


def _iso(t):
    return datetime.datetime.fromtimestamp(t).isoformat(timespec="milliseconds")


def _state(v):
    return "" if v is None else v


def _node(block, state):
    """Nama node graph: blok + state, misalnya 'A1' (blok A putih)."""
    return f"{block}{state}"


def event_rows(session_id, sequence, variants=None):
    variants = variants or {}
    for e in sequence["events"]:
        yield {
            "session_id": session_id, "level": e["level"], "variant": variants.get(e["level"], ""),
            "phase": e["phase"], "seq": e["seq"], "t_ms": e["t_ms"], "time": _iso(e["t"]),
            "block": e["block"], "from_state": e["from_state"], "to_state": e["to_state"],
            "from_face": face_name(e["from_face"]), "to_face": face_name(e["to_face"]),
            "kind": e["kind"], "rot_deg": e["rot_deg"], "self_loop": int(e["self_loop"]),
            "from_node": _node(e["block"], e["from_state"]),
            "to_node": _node(e["block"], e["to_state"]),
        }


def pattern_fields(block_keys):
    return BASE_PATTERN_FIELDS + list(block_keys) + ["pattern"]


def pattern_rows(session_id, sequence, variants=None):
    variants = variants or {}
    keys = sequence["block_keys"]
    for p in sequence["patterns"]:
        row = {"session_id": session_id, "level": p["level"],
               "variant": variants.get(p["level"], ""), "phase": p["phase"], "seq": p["seq"],
               "t_ms": p["t_ms"], "time": _iso(p["t"])}
        for k in keys:
            row[k] = _state(p["blocks"].get(k))
        # ringkasan satu kolom, misalnya "1221"; blok belum terbaca ditulis "-"
        row["pattern"] = "".join("-" if p["blocks"].get(k) is None else str(p["blocks"][k])
                                 for k in keys)
        yield row


def _append(path, fields, rows):
    rows = list(rows)
    if not rows:
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new_file = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new_file:
            w.writeheader()
        w.writerows({k: r.get(k, "") for k in fields} for r in rows)
    return len(rows)


def write_sequence(session_id, sequence, variants=None, out_dir=DATA_DIR):
    """Tambahkan log urutan satu sesi ke imu_events.csv dan imu_patterns.csv di out_dir.

    sequence: hasil ImuTracker.sequence() (atau summary/finish, yang memuat kunci yang sama).
    variants: {level: varian soal}, misalnya {1: "1b", 5: "5b"}.
    Mengembalikan (jumlah baris event, jumlah baris pola).
    """
    n_ev = _append(os.path.join(out_dir, EVENTS_FILE), EVENT_FIELDS,
                   event_rows(session_id, sequence, variants))
    n_pat = _append(os.path.join(out_dir, PATTERNS_FILE), pattern_fields(sequence["block_keys"]),
                    pattern_rows(session_id, sequence, variants))
    return n_ev, n_pat
