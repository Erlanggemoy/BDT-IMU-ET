"""Penyimpanan hasil sesi dan perhitungan leaderboard (tanpa GUI, mudah dites).

Satu sesi yang selesai = satu baris di data/sessions.csv. Hanya angka mentah yang disimpan; total
turunan (rata-rata, waktu melihat balok) dihitung saat leaderboard atau Excel dibuat. Sel kosong
berarti "tidak ada data" (level tidak dimainkan, IMU atau eye tracker tidak aktif), bukan 0.
"""
import csv
import datetime
import os

from bdt.config import BASE_DIR

SESSIONS_PATH = os.path.join(BASE_DIR, "data", "sessions.csv")
MAX_LEVELS = 8


def _lv(prefix):
    return [f"{prefix}{i}" for i in range(1, MAX_LEVELS + 1)]


FIELDS = (["session_id", "timestamp", "name", "age", "gender", "n_levels", "skipped", "total_time"]
          + _lv("t") + ["aoi1_time", "aoi2_time"] + _lv("aoi2_l") + ["b1", "b2", "b3", "b4"]
          + ["flips", "rots"] + _lv("flips_l") + _lv("rots_l"))


def _r(v):
    return round(float(v), 2)


def make_session_row(data, gender, now=None):
    """Bangun satu baris dari dict hasil end_test().

    Kunci data: name, age_real, levels (waktu per level), skipped (level yang dilewati), total_time,
    aoi (total AOI1/AOI2/B1-B4), aoi_levels ({level: {AOI: detik}}), imu (None bila IMU tidak aktif).
    """
    now = now or datetime.datetime.now()
    n = len(data["levels"])
    aoi, aoi_levels = data["aoi"], data.get("aoi_levels") or {}
    eye_ok = (aoi["AOI1"] + aoi["AOI2"]) > 0          # tanpa tatapan sama sekali = eye tracker tidak aktif
    imu = data.get("imu")
    row = {
        "session_id": now.strftime("%Y%m%d-%H%M%S"),
        "timestamp": now.isoformat(timespec="seconds"),
        "name": data["name"], "age": data["age_real"], "gender": gender, "n_levels": n,
        "skipped": ";".join(str(x) for x in sorted(data.get("skipped") or [])),
        "total_time": _r(data["total_time"]),
        "aoi1_time": _r(aoi["AOI1"]) if eye_ok else "",
        "aoi2_time": _r(aoi["AOI2"]) if eye_ok else "",
        "flips": imu["total"]["flips"] if imu else "",
        "rots": imu["total"]["rots"] if imu else "",
    }
    for k in ("b1", "b2", "b3", "b4"):
        row[k] = _r(aoi[k.upper()]) if eye_ok else ""
    for i in range(1, MAX_LEVELS + 1):
        played = i <= n
        row[f"t{i}"] = _r(data["levels"][i - 1]) if played else ""
        row[f"aoi2_l{i}"] = _r(aoi_levels.get(i, {}).get("AOI2", 0.0)) if played and eye_ok else ""
        lv = imu["levels"].get(i, {}) if imu else {}
        row[f"flips_l{i}"] = lv.get("flips", 0) if played and imu else ""
        row[f"rots_l{i}"] = lv.get("rots", 0) if played and imu else ""
    return row


def append_session(row, path=SESSIONS_PATH):
    """Tambahkan satu baris ke CSV (header ditulis bila file baru atau kosong)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new_file = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})


def _num(text, cast):
    return cast(text) if text not in ("", None) else None


def _levels(r, prefix, cast=float):
    return [_num(r[f"{prefix}{i}"], cast) for i in range(1, MAX_LEVELS + 1)]


def load_sessions(path=SESSIONS_PATH):
    """Baca semua sesi sebagai dict bertipe. Baris rusak dilewati; file belum ada = daftar kosong."""
    if not os.path.exists(path):
        return []
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                out.append({
                    "session_id": r["session_id"], "timestamp": r["timestamp"], "name": r["name"],
                    "age": int(r["age"]), "gender": r["gender"], "n_levels": int(r["n_levels"]),
                    "skipped": [int(x) for x in r["skipped"].split(";") if x],
                    "total_time": float(r["total_time"]),
                    "level_times": _levels(r, "t"),
                    "aoi1_time": _num(r["aoi1_time"], float), "aoi2_time": _num(r["aoi2_time"], float),
                    "aoi2_levels": _levels(r, "aoi2_l"),
                    "b": [_num(r[k], float) for k in ("b1", "b2", "b3", "b4")],
                    "flips": _num(r["flips"], int), "rots": _num(r["rots"], int),
                    "flips_levels": _levels(r, "flips_l", int), "rots_levels": _levels(r, "rots_l", int),
                })
            except (KeyError, ValueError, TypeError):
                continue
    return out


def player_key(name, age, gender):
    return (str(name).strip().lower(), int(age), gender)


def available_level_counts(sessions):
    return sorted({s["n_levels"] for s in sessions})


def build_leaderboard(sessions, n_levels, limit=10):
    """Peringkat untuk sesi dengan n_levels level: satu baris per pemain (sesi tercepat), urut waktu naik.

    Rata-rata per level = nilai sesi itu dibagi n_levels; None bila datanya tidak ada (IMU/eye tracker mati).
    """
    best = {}
    for s in sessions:
        if s["n_levels"] != n_levels or n_levels <= 0:
            continue
        k = player_key(s["name"], s["age"], s["gender"])
        cur = best.get(k)
        if cur is None or (s["total_time"], s["timestamp"]) < (cur["total_time"], cur["timestamp"]):
            best[k] = s

    def per_level(v):
        return None if v is None else v / n_levels

    rows = []
    for k, s in sorted(best.items(), key=lambda kv: (kv[1]["total_time"], kv[1]["timestamp"])):
        rows.append({
            "key": k, "name": s["name"], "age": s["age"], "gender": s["gender"],
            "total_time": s["total_time"],
            "avg_aoi2": per_level(s["aoi2_time"]),
            "avg_flips": per_level(s["flips"]),
            "avg_rots": per_level(s["rots"]),
            "timestamp": s["timestamp"],
        })
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows[:limit] if limit else rows
