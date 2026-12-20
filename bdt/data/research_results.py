"""Hasil sesi mode riset: satu baris per sesi di data/research/sessions.csv (tanpa GUI, mudah dites).

Kolom sesi : identitas peserta, skenario (soal, batas waktu, NORMAL_PATTERN, toleransi), acuan initial
             pattern, dan ringkasan.
Kolom soal : berawalan s1_, s2_, ... sesuai urutan soal (bukan nomor level), sehingga skenario
             1b -> 5b tetap rapi. Sel kosong = tidak ada data (IMU / eye tracker mati, soal tidak
             dimainkan), bukan 0.

Bersama imu_events.csv dan imu_patterns.csv di folder yang sama (kolom session_id sama).
"""
import csv
import datetime
import json
import os

from bdt.config import BASE_DIR

RESEARCH_DIR = os.path.join(BASE_DIR, "data", "research")
SESSIONS_FILE = "sessions.csv"

SESSION_FIELDS = ["session_id", "timestamp", "name", "age", "gender", "normal_pattern", "levels",
                  "time_limits", "reset_hold_s", "orient_tol_deg", "n_trials", "n_solved",
                  "total_time", "solved_by", "imu_dropped", "imu_stuck", "diag_uncalibrated", "reference_saves", "reference"]
TRIAL_KEYS = ["level", "variant", "limit_s", "status", "time_s", "reset_before_s", "reset_manual",
              "flips", "rots", "rot_deg", "aoi1", "aoi2", "b1", "b2", "b3", "b4", "block_time"]


def _r(v):
    return round(float(v), 2)


def fields(n_trials, block_keys=("A", "B", "C", "D")):
    out = list(SESSION_FIELDS)
    for i in range(1, n_trials + 1):
        out += [f"s{i}_{k}" for k in TRIAL_KEYS]
        out += [f"s{i}_start_ang_{b}" for b in block_keys]   # selisih arah thd acuan saat soal mulai
    return out


def make_research_row(*, session_id, name, age, gender, normal_pattern, results, settings,
                      imu=None, aoi_levels=None, reference_log=None, start_angles=None,
                      block_keys=("A", "B", "C", "D"), now=None):
    """Bangun satu baris sesi riset.

    results       : ResearchSession.results() (urut soal)
    settings      : {"levels", "time_limits", "reset_hold_s", "orient_tol_deg"}
    imu           : ImuTracker.finish() atau None (IMU mati)
    aoi_levels    : {level: {AOI1, AOI2, B1..B4}} (hanya fase soal; reset tidak dihitung)
    reference_log : [(waktu, {blok: {face, code, euler}})] setiap kali acuan disimpan
    start_angles  : {level: {blok: sudut atau None}} saat soal dimulai
    """
    now = now or datetime.datetime.now()
    aoi_levels = aoi_levels or {}
    reference_log = reference_log or []
    start_angles = start_angles or {}
    eye_ok = any(v.get("AOI1", 0) + v.get("AOI2", 0) > 0 for v in aoi_levels.values())
    played = [r for r in results if r["status"]]
    ref = reference_log[-1][1] if reference_log else None
    row = {
        "session_id": session_id, "timestamp": now.isoformat(timespec="seconds"),
        "name": name, "age": age, "gender": gender, "normal_pattern": int(bool(normal_pattern)),
        "levels": ",".join(settings["levels"]),
        "time_limits": ",".join(f"{t:g}" for t in settings["time_limits"]),
        "reset_hold_s": settings["reset_hold_s"], "orient_tol_deg": settings["orient_tol_deg"],
        "n_trials": len(results), "n_solved": sum(r["status"] == "selesai" for r in results),
        "total_time": _r(sum(r["time_s"] for r in played)) if played else "",
        "solved_by": "imu",         # penentu selesai; sesi lama tanpa kolom ini ditentukan kamera
        "imu_dropped": ";".join(imu.get("dropped", [])) if imu else "",
        "imu_stuck": ";".join(imu.get("stuck", [])) if imu else "",
        # sisi diagonal yang belum dikalibrasi tapi sempat dipakai (state 0): sesi perlu dicek
        "diag_uncalibrated": ";".join(imu.get("uncalibrated", [])) if imu else "",
        "reference_saves": len(reference_log),
        "reference": json.dumps(ref, separators=(",", ":")) if ref else "",
    }
    for i, r in enumerate(results, start=1):
        p = f"s{i}_"
        lvl = r["level"]
        done = bool(r["status"])
        row.update({p + "level": lvl, p + "variant": r["variant"], p + "limit_s": r["limit_s"],
                    p + "status": r["status"], p + "time_s": r["time_s"] if done else "",
                    p + "reset_before_s": "" if r["reset_before_s"] is None else r["reset_before_s"],
                    p + "reset_manual": int(r["reset_manual"]) if r["reset_before_s"] is not None else ""})
        lv = (imu or {}).get("levels", {}).get(lvl, {"flips": 0, "rots": 0, "deg": 0})
        row[p + "flips"] = lv["flips"] if imu and done else ""
        row[p + "rots"] = lv["rots"] if imu and done else ""
        row[p + "rot_deg"] = lv["deg"] if imu and done else ""
        a = aoi_levels.get(lvl, {})
        for k in ("AOI1", "AOI2", "B1", "B2", "B3", "B4"):
            row[p + k.lower()] = _r(a.get(k, 0.0)) if eye_ok and done else ""
        if eye_ok and done:
            row[p + "block_time"] = _r(max(r["time_s"] - a.get("AOI1", 0.0) - a.get("AOI2", 0.0), 0.0))
        else:
            row[p + "block_time"] = ""
        angs = start_angles.get(lvl, {})
        for b in block_keys:
            v = angs.get(b)
            row[f"{p}start_ang_{b}"] = "" if v is None else v
    return row


def _header(path):
    """Baris judul CSV; None bila file belum ada atau kosong."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    with open(path, newline="", encoding="utf-8") as f:
        return next(csv.reader(f), [])


def append_research_row(row, n_trials, block_keys=("A", "B", "C", "D"), out_dir=RESEARCH_DIR):
    """Tambahkan baris ke out_dir/sessions.csv. Bila header file lama berbeda (jumlah soal atau kolom
    berubah), dipakai file lain yang cocok: sessions_<n>soal.csv, sessions_<n>soal_2.csv, dan
    seterusnya, agar kolom tidak tergeser. Mengembalikan path."""
    names = fields(n_trials, block_keys)
    os.makedirs(out_dir, exist_ok=True)
    path, k = os.path.join(out_dir, SESSIONS_FILE), 1
    while _header(path) not in (None, names):
        path = os.path.join(out_dir, f"sessions_{n_trials}soal{f'_{k}' if k > 1 else ''}.csv")
        k += 1
    new_file = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=names)
        if new_file:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in names})
    return path
