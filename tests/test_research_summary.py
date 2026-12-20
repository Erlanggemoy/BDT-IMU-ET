from bdt.research.summary import (eye_active, eye_summary, goal_pattern, imu_summary,
                                  sequence_lines, status_text)

TRIAL_5B = {"index": 1, "level": 5, "variant": "5b", "limit_s": 90.0, "status": "selesai", "time_s": 10.7}
TRIAL_BELUM = {"index": 1, "level": 5, "variant": "5b", "limit_s": 90.0, "status": "", "time_s": None}


def _ev(seq, t_ms, block, a, b, kind="flip", rot_deg=0, phase="soal", level=5, self_loop=False):
    return {"level": level, "phase": phase, "seq": seq, "t_ms": t_ms, "block": block, "from_state": a,
            "to_state": b, "kind": kind, "rot_deg": rot_deg, "self_loop": self_loop}


def _pat(seq, pattern, phase="soal", level=5):
    return {"level": level, "phase": phase, "seq": seq,
            "blocks": {k: (None if v == "-" else int(v)) for k, v in zip("ABCD", pattern)}}


IMU = {"block_keys": ["A", "B", "C", "D"],
       "events": [_ev(1, 3309, "A", 1, 5), _ev(2, 5047, "B", 1, 6), _ev(3, 6000, "B", 6, 4, "rotate", 180),
                  _ev(4, 7399, "C", 1, 4), _ev(5, 9000, "B", 4, 6, "rotate", -90),
                  _ev(6, 10675, "D", 1, 3),
                  _ev(1, 500, "A", 5, 1, phase="reset")],            # fase reset tidak ikut
       "patterns": [_pat(0, "1111"), _pat(0, "1111"),                   # seq 0 kembar (data lama)
                    _pat(1, "5111"), _pat(2, "5611"), _pat(3, "5411"), _pat(4, "5441"),
                    _pat(5, "5641"), _pat(6, "5643"), _pat(0, "5643", phase="reset")]}


def test_goal_dari_kunci_jawaban():
    assert goal_pattern("5b") in ("5643", "6354")      # bergantung NORMAL_PATTERN
    assert goal_pattern("9z") == ""


def test_imu_per_blok_dan_runtutan():
    s = imu_summary(TRIAL_5B, IMU)
    assert s["blocks"]["B"] == {"flips": 1, "rots": 3, "deg": 270}   # rotasi 180 = 2 kali
    assert s["blocks"]["A"] == {"flips": 1, "rots": 0, "deg": 0}
    assert (s["flips"], s["rots"], s["deg"]) == (4, 3, 270)
    assert [st["pattern"] for st in s["steps"]] == ["5111", "5611", "5411", "5441", "5641", "5643"]
    assert s["steps"][2]["from_node"] == "B6" and s["steps"][2]["to_node"] == "B4"
    assert s["start"] == "1111" and s["end"] == "5643"
    assert s["reached"] == (s["goal"] == "5643") and s["steps"][-1]["goal"] == s["reached"]


def test_imu_baris_runtutan():
    lines = sequence_lines(imu_summary(TRIAL_5B, IMU))
    assert "pola awal" in lines[1] and lines[1].rstrip().endswith("1111")
    assert "rotasi +180°" in lines[4] and "B6 → B4" in lines[4]
    assert "rotasi -90°" in lines[6]
    assert len(lines) == 2 + 6


def test_imu_tanpa_langkah_dan_belum_dikerjakan():
    s = imu_summary(TRIAL_5B, {"block_keys": ["A", "B", "C", "D"], "events": [],
                               "patterns": [_pat(0, "1111")]})
    assert s["steps"] == [] and s["start"] == s["end"] == "1111" and s["flips"] == 0
    assert "tidak ada flip" in sequence_lines(s)[-1]
    assert imu_summary(TRIAL_BELUM, IMU) is None and imu_summary(TRIAL_5B, None) is None


def test_eye_per_soal_pakai_nama_timer_soal_a_sampai_d():
    a = {"AOI1": 1.2, "AOI2": 6.4, "B1": 1.0, "B2": 2.0, "B3": 3.0, "B4": 0.4}
    s = eye_summary(TRIAL_5B, a)
    assert (s["timer"], s["soal"], s["balok"]) == (1.2, 6.4, 3.1)      # 10.7 - 1.2 - 6.4
    assert s["zones"] == {"A": 1.0, "B": 2.0, "C": 3.0, "D": 0.4}
    assert eye_summary(TRIAL_5B, a, active=False) is None
    assert eye_summary(TRIAL_BELUM, a) is None


def test_eye_aktif_dan_teks_status():
    assert eye_active({1: {"AOI1": 0.0, "AOI2": 0.5}}) and not eye_active({1: {"AOI1": 0, "AOI2": 0}})
    assert not eye_active(None)
    assert status_text(TRIAL_5B) == "selesai · 10.70 dtk dari 90 dtk"
    assert status_text(TRIAL_BELUM) == "belum dikerjakan"
