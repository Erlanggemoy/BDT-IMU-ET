"""Ringkasan hasil per soal mode riset untuk halaman hasil (tanpa GUI, mudah dites).

Nama area mengikuti graph tatapan: Timer (AOI 1), Soal (AOI 2), dan A-D (kuadran B1-B4, dinamai
sama dengan blok di posisi yang sama: A kiri-atas, B kanan-atas, C kiri-bawah, D kanan-bawah).
"""
from bdt.config import LEVEL_ANSWERS

PHASE_TASK = "soal"
ZONE_OF_QUADRANT = {"B1": "A", "B2": "B", "B3": "C", "B4": "D"}


def _r(x):
    return round(x, 2)


def status_text(trial):
    """'selesai · 4.69 dtk dari 30 dtk' / 'timeout · ...' / 'belum dikerjakan'."""
    if not trial["status"]:
        return "belum dikerjakan"
    return f"{trial['status']} · {trial['time_s']:.2f} dtk dari {trial['limit_s']:g} dtk"


def device_problems(imu):
    """Masalah blok selama sesi yang bisa membuat hasil tidak sah, mis. ["sensor blok C macet"]."""
    imu = imu or {}
    out = []
    if imu.get("stuck"):
        out.append(f"sensor blok {', '.join(imu['stuck'])} macet saat soal")
    if imu.get("dropped"):
        out.append(f"blok {', '.join(imu['dropped'])} sempat terputus atau restart")
    return out


# ---------------------------------------------------------------- eye tracker

def eye_active(aoi_levels):
    """True bila ada tatapan tercatat di salah satu soal (eye tracker aktif)."""
    return any(v.get("AOI1", 0) + v.get("AOI2", 0) > 0 for v in (aoi_levels or {}).values())


def eye_summary(trial, aoi_level, active=True):
    """Detik melihat Timer, Soal, balok fisik, dan zona A-D untuk satu soal.

    None bila soal belum dikerjakan atau eye tracker tidak aktif. 'balok' = waktu soal - Timer - Soal,
    sama dengan kolom block_time di sessions.csv.
    """
    if not trial["status"] or not active:
        return None
    a = aoi_level or {}
    t = trial["time_s"] or 0.0
    timer, soal = a.get("AOI1", 0.0), a.get("AOI2", 0.0)
    return {"time_s": t, "timer": _r(timer), "soal": _r(soal),
            "balok": _r(max(t - timer - soal, 0.0)),
            "zones": {z: _r(a.get(q, 0.0)) for q, z in ZONE_OF_QUADRANT.items()}}


# ---------------------------------------------------------------- IMU

def pattern_text(blocks, keys):
    """{A: 1, B: 2, ...} -> '12..'; blok yang belum terbaca ditulis '-'."""
    return "".join("-" if blocks.get(k) is None else str(blocks[k]) for k in keys)


def goal_pattern(variant):
    """Pola goal dari kunci jawaban, mis. '5b' -> '5643'. Kosong bila varian tidak dikenal."""
    ans = LEVEL_ANSWERS.get(variant)
    return "".join(str(v) for v in ans) if ans else ""


def _node(block, state):
    return f"{block}{'?' if state is None else state}"


def imu_summary(trial, imu):
    """Flip/rotasi per blok dan runtutan pola dari awal sampai akhir untuk satu soal (fase soal saja).

    Rotasi dihitung per 90 derajat (rotasi 180 derajat = 2 kali), sama dengan kolom s*_rots di
    sessions.csv; total derajat ada di 'deg'.
    None bila IMU tidak aktif atau soal belum dikerjakan.
    """
    if imu is None or not trial["status"]:
        return None
    keys = list(imu.get("block_keys") or ("A", "B", "C", "D"))
    lvl = trial["level"]
    events = sorted((e for e in imu.get("events", []) if e["level"] == lvl and e["phase"] == PHASE_TASK),
                    key=lambda e: e["seq"])
    patterns = {}
    for p in imu.get("patterns", []):
        if p["level"] == lvl and p["phase"] == PHASE_TASK:
            patterns.setdefault(p["seq"], p)

    blocks = {k: {"flips": 0, "rots": 0, "deg": 0} for k in keys}
    goal = goal_pattern(trial["variant"])
    steps = []
    for e in events:
        b = blocks.setdefault(e["block"], {"flips": 0, "rots": 0, "deg": 0})
        if e["kind"] == "flip":
            b["flips"] += 1
        else:
            deg = abs(e["rot_deg"] or 0)
            b["rots"] += deg // 90
            b["deg"] += deg
        p = patterns.get(e["seq"])
        pat = pattern_text(p["blocks"], keys) if p else ""
        steps.append({"seq": e["seq"], "t_s": round(e["t_ms"] / 1000, 1), "block": e["block"],
                      "kind": e["kind"], "rot_deg": e["rot_deg"], "self_loop": bool(e.get("self_loop")),
                      "from_node": _node(e["block"], e["from_state"]),
                      "to_node": _node(e["block"], e["to_state"]),
                      "pattern": pat, "goal": bool(goal) and pat == goal})
    start = patterns.get(0)
    start_pat = pattern_text(start["blocks"], keys) if start else ""
    end_pat = steps[-1]["pattern"] if steps else start_pat
    return {"blocks": blocks, "flips": sum(b["flips"] for b in blocks.values()),
            "rots": sum(b["rots"] for b in blocks.values()), "deg": sum(b["deg"] for b in blocks.values()),
            "steps": steps, "start": start_pat, "end": end_pat, "goal": goal,
            "reached": bool(goal) and end_pat == goal}


def _move_text(s):
    if s["kind"] == "flip":
        return "flip (self-loop)" if s["self_loop"] else "flip"
    return f"rotasi {int(s['rot_deg'] or 0):+d}°"


def sequence_lines(s):
    """Baris teks runtutan (font monospace) dari pola awal sampai langkah terakhir."""
    lines = [f"{'#':>3}  {'waktu':>7}  {'blok':<4}  {'gerakan':<16}  {'state':<9}  pola",
             f"{'':>3}  {'0.0 s':>7}  {'':<4}  {'pola awal':<16}  {'':<9}  {s['start'] or '-'}"]
    for st in s["steps"]:
        lines.append(f"{st['seq']:>3}  {st['t_s']:>5.1f} s  {st['block']:<4}  {_move_text(st):<16}  "
                     f"{st['from_node'] + ' → ' + st['to_node']:<9}  {st['pattern'] or '-'}"
                     + ("   ✓ goal" if st["goal"] else ""))
    if not s["steps"]:
        lines.append("     (tidak ada flip atau rotasi tercatat)")
    return lines
