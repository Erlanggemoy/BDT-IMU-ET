from bdt.sensors.imu_receiver import ImuTracker, parse


def kbs5(bid, count, face, code, stable=1):
    return parse(f"KBS5\t{bid}\t{count}\t{face}\t{code}\t{stable}\tKBX")


def kbs4(count, motion=0):
    return parse(f"KBS4\t{count}\t{motion}\t1.0\t2.0\t3.0\t0.1\t0.2\t0.3\tKBX")


def kback(bid, result=0, face=0):
    return parse(f"KBACK\t{bid}\t{result}\t{face}\tKBX")


IP = "10.0.0.5"


class Feeder:
    """Menyuapkan paket KBS5 dengan counter yang naik terus."""

    def __init__(self, tracker, bid=1, ip=IP):
        self.t, self.bid, self.ip, self.n, self.now = tracker, bid, ip, 0, 100.0

    def send(self, face, code, dt=0.1):
        self.n += 1
        self.now += dt
        return self.t.feed(kbs5(self.bid, self.n, face, code), self.ip, self.now)


# ---------------------------------------------------------------- parse
def test_parse_kbs5_dengan_dan_tanpa_id():
    assert parse("KBS5\t2\t10\t0\t6\t1\tKBX") == {
        "type": "KBS5", "id": 2, "count": 10, "face": 0, "code": 6, "stable": 1}
    assert parse("KBS5\t10\t0\t6\t1\tKBX")["id"] is None


def test_parse_kbs4_kback():
    m = parse("KBS4\t5\t1\t1.5\t2.5\t3.5\t0.1\t0.2\t0.3\tKBX")
    assert m["type"] == "KBS4" and m["motion"] == 1 and m["euler"] == (1.5, 2.5, 3.5)
    assert parse("KBACK\t3\t0\t2\tKBX") == {"type": "KBACK", "id": 3, "result": 0, "face": 2}


def test_parse_tidak_valid():
    assert parse("") is None
    assert parse("HALO\tKBX") is None
    assert parse("KBS5\t1\tx\t0\t6\t1\tKBX") is None      # bukan angka
    assert parse("KBS5\t1\t2\t0\t6\t1") is None           # tanpa KBX


# ---------------------------------------------------------------- hitung flip / rotasi
def test_paket_pertama_tidak_dihitung():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    assert t.summary()["total"] == {"flips": 0, "rots": 0, "deg": 0}


def test_flip_saat_sisi_berubah():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    f.send(1, 6)
    assert t.summary()["levels"][1]["flips"] == 1


def test_rotasi_90_180_dan_minus90():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    f.send(0, 3)        # urutan [6,3,4,5]: +1 langkah = 90
    f.send(0, 5)        # 3 -> 5 = +2 langkah = 180
    f.send(0, 4)        # 5 -> 4 = -1 langkah (3 langkah) = 90
    lvl = t.summary()["levels"][1]
    assert (lvl["flips"], lvl["rots"], lvl["deg"]) == (0, 1 + 2 + 1, 90 + 180 + 90)


def test_perubahan_di_luar_diagonal_tidak_dihitung():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 1)
    f.send(0, 2)        # sisi sama, bukan diagonal
    assert t.summary()["total"] == {"flips": 0, "rots": 0, "deg": 0}


def test_state_sama_diulang_tidak_dihitung():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    for _ in range(5):
        f.send(0, 6)
    assert t.summary()["total"]["flips"] == 0


def test_sisi_tidak_valid_diabaikan():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    f.send(-1, 0)       # face < 0: tidak ada state baru
    f.send(0, 6)
    assert t.summary()["total"] == {"flips": 0, "rots": 0, "deg": 0}


# ---------------------------------------------------------------- per level
def test_hitungan_dipisah_per_level_dan_total():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    f.send(1, 6)                    # level 1: 1 flip
    t.set_level(2)
    f.send(0, 6)                    # level 2: 1 flip
    f.send(0, 3)                    # level 2: 1 rotasi
    s = t.summary()
    assert s["levels"][1]["flips"] == 1
    assert (s["levels"][2]["flips"], s["levels"][2]["rots"]) == (1, 1)
    assert s["total"] == {"flips": 2, "rots": 1, "deg": 90}
    assert s["levels"][2]["blocks"]["A"] == (1, 1, 90)


def test_level_nol_tidak_masuk_hitungan_per_level_tapi_masuk_total_blok():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    f.send(1, 6)                    # sebelum tes (level 0)
    assert t.summary()["levels"] == {}
    assert t.blocks["A"].flips == 1


def test_beberapa_blok_dijumlahkan():
    t = ImuTracker()
    a, b = Feeder(t, 1, "10.0.0.1"), Feeder(t, 2, "10.0.0.2")
    t.set_level(3)
    a.send(0, 6); a.send(1, 6)
    b.send(0, 6); b.send(1, 6)
    lvl = t.summary()["levels"][3]
    assert lvl["flips"] == 2 and set(lvl["blocks"]) == {"A", "B"}


def test_finish_menghentikan_hitungan_per_level():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    f.send(1, 6)
    t.finish()
    f.send(0, 6)
    assert t.summary()["levels"][1]["flips"] == 1
    assert t.level == 0


def test_reset_counts():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    f.send(1, 6)
    t.reset_counts()
    s = t.summary()
    assert s["levels"] == {} and s["total"]["flips"] == 0 and t.blocks["A"].flips == 0


# ---------------------------------------------------------------- kalibrasi dan restart
def test_kalibrasi_mengabaikan_perubahan_sesaat():
    t = ImuTracker()
    f = Feeder(t)
    t.set_level(1)
    f.send(0, 6)
    t.feed(kback(1), IP, f.now + 0.1)       # ignore sampai +1.0 dtk
    f.send(1, 6, dt=0.5)                    # +0.6 dtk: masih diabaikan
    assert t.summary()["total"]["flips"] == 0
    f.send(0, 6, dt=1.0)                    # sudah lewat: dihitung
    assert t.summary()["total"]["flips"] == 1


def test_calibration_targets_hanya_blok_ber_id():
    t = ImuTracker()
    Feeder(t, 1, "10.0.0.1").send(0, 6)
    Feeder(t, 2, "10.0.0.2").send(0, 6)
    t.feed(kbs4(1), "10.0.0.9", 100.0)      # tanpa ID: "IP 10.0.0.9"
    keys = [k for k, _ in t.calibration_targets(200.0)]
    assert keys == ["A", "B"]
    assert [k for k, _ in t.calibration_targets(200.0, only_id=2)] == ["B"]


def test_restart_blok_menghapus_state():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    f.n = -1                                 # counter turun ke 0: blok restart
    f.send(0, 3, dt=5.0)
    assert t.blocks["A"].restarts == 1
    assert t.status(f.now)["ready"] == 1     # state terbaca lagi dari paket baru


def test_paket_hilang_dihitung():
    t = ImuTracker()
    t.feed(kbs5(1, 1, 0, 6), IP, 1.0)
    t.feed(kbs5(1, 5, 0, 6), IP, 1.1)
    assert t.blocks["A"].lost == 3


def test_blok_tanpa_id_dipetakan_lewat_ip():
    t = ImuTracker()
    t.feed(kbs4(1), IP, 1.0)                 # dikenal hanya lewat IP
    assert "IP " + IP in t.blocks
    t.feed(kbs5(4, 1, 0, 6), IP, 1.1)        # kini ID diketahui
    assert "D" in t.blocks and "IP " + IP not in t.blocks


# ---------------------------------------------------------------- status dan blok offline
def test_status_online_offline_dan_siap():
    t = ImuTracker(expected_blocks=4)
    Feeder(t, 1, "10.0.0.1").send(0, 6)
    t.feed(kbs4(1), "10.0.0.2", 100.2)        # online tapi belum punya state
    st = t.status(101.0)
    assert (st["expected"], st["known"], st["online"], st["ready"]) == (4, 2, 2, 1)
    st = t.status(200.0)                      # semua diam > 3 dtk
    assert st["online"] == 0 and len(st["offline"]) == 2


def test_status_daftar_blok_aktif_dan_tidak_aktif():
    t = ImuTracker(expected_blocks=4)
    Feeder(t, 1, "10.0.0.1").send(0, 6)
    Feeder(t, 2, "10.0.0.2").send(0, 6)
    t.feed(kbs5(4, 1, -1, 0), "10.0.0.4", 100.2)     # online, sisi belum terbaca
    st = t.status(100.5)
    assert st["online_keys"] == ["A", "B", "D"]
    assert st["no_face_keys"] == ["D"]
    assert st["inactive_keys"] == ["C"]                 # tidak pernah terdeteksi
    st = t.status(200.0)                                 # semua offline
    assert st["online_keys"] == [] and st["inactive_keys"] == ["A", "B", "C", "D"]


def test_status_blok_di_luar_rentang_ikut_dilaporkan_bila_offline():
    t = ImuTracker(expected_blocks=2)
    Feeder(t, 7, "10.0.0.7").send(0, 6)
    st = t.status(200.0)
    assert st["inactive_keys"] == ["A", "B", "#7"]


def test_poll_mencatat_blok_offline_hanya_saat_tes():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    t.poll(500.0)                             # level 0: tidak dicatat
    assert t.summary()["dropped"] == []
    t.set_level(2)
    t.poll(501.0)
    t.poll(502.0)                             # tidak dobel
    assert t.summary()["dropped"] == ["A"]
    assert sum("OFFLINE" in n for n in t.drain_notices()) == 1
    assert t.drain_notices() == []


def test_summary_tanpa_data():
    s = ImuTracker(expected_blocks=4).summary()
    assert s["levels"] == {} and s["seen"] == 0 and s["expected"] == 4


# ---------------------------------------------------------------- snapshot (Detection Check)
def test_snapshot_blok_total_dan_kejadian():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    f.send(1, 6)                    # flip
    f.send(1, 3)                    # rotasi
    snap = t.snapshot(f.now)
    b = snap["blocks"][0]
    assert (b["key"], b["online"], b["face"], b["code"]) == ("A", True, 1, 3)
    assert (snap["flips"], snap["rots"]) == (1, 1)
    assert [m["kind"] for m in snap["moves"]] == ["flip", "rotate"]
    assert snap["moves"][0]["old"] == 0 and snap["moves"][0]["new"] == 1


def test_snapshot_dibatasi_dan_reset_menghapus_kejadian():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    for i in range(10):
        f.send((i + 1) % 2, 6)      # 10 flip
    assert len(t.snapshot(f.now)["moves"]) == 6
    t.reset_counts()
    snap = t.snapshot(f.now)
    assert snap["moves"] == [] and (snap["flips"], snap["rots"]) == (0, 0)


# ---------------------------------------------------------------- log urutan langkah
def board(t, now=100.0, states=(1, 1, 1, 1), faces=(3, 2, 0, 0)):
    """Empat blok A-D online dengan state awal (default putih semua, sisi seperti blok asli)."""
    feeders = []
    for i, (code, face) in enumerate(zip(states, faces), start=1):
        f = Feeder(t, i, f"10.0.0.{i}")
        f.now = now
        f.send(face, code, dt=0)
        feeders.append(f)
    return feeders


def test_nama_blok_a_sampai_d_dan_id_lain():
    t = ImuTracker()
    assert [t.key_for(i) for i in (1, 2, 3, 4, 7)] == ["A", "B", "C", "D", "#7"]
    t = ImuTracker(block_names="PQRS")
    assert t.key_for(2) == "Q"


def test_pola_awal_dicatat_saat_level_dimulai():
    t = ImuTracker()
    board(t)
    t.set_level(1, now=100.0)
    seq = t.sequence()
    assert seq["block_keys"] == ["A", "B", "C", "D"]
    assert seq["events"] == []
    p = seq["patterns"][0]
    assert (p["level"], p["phase"], p["seq"], p["t_ms"]) == (1, "soal", 0, 0)
    assert p["blocks"] == {"A": 1, "B": 1, "C": 1, "D": 1}


def test_blok_belum_terbaca_di_pola_bernilai_none():
    t = ImuTracker()
    Feeder(t, 1, "10.0.0.1").send(3, 1)
    t.set_level(1, now=100.0)
    assert t.sequence()["patterns"][0]["blocks"] == {"A": 1, "B": None, "C": None, "D": None}


def test_event_flip_dan_pola_sesudahnya():
    t = ImuTracker()
    a, b, c, d = board(t)
    t.set_level(1, now=100.0)
    c.now = 102.5
    c.send(1, 2, dt=0)                       # C: putih (+X) -> merah (-X)
    seq = t.sequence()
    e = seq["events"][0]
    assert (e["seq"], e["t_ms"], e["block"], e["kind"]) == (1, 2500, "C", "flip")
    assert (e["from_state"], e["to_state"], e["from_face"], e["to_face"]) == (1, 2, 0, 1)
    assert e["self_loop"] is False and e["rot_deg"] == 0
    assert seq["patterns"][1]["seq"] == 1
    assert seq["patterns"][1]["blocks"] == {"A": 1, "B": 1, "C": 2, "D": 1}


def test_flip_putih_ke_putih_adalah_self_loop():
    t = ImuTracker()
    a, *_ = board(t)
    t.set_level(1, now=100.0)
    a.send(0, 1)                             # A: sisi putih -Y -> sisi putih +X
    e = t.sequence()["events"][0]
    assert e["kind"] == "flip" and e["self_loop"] is True
    assert (e["from_state"], e["to_state"]) == (1, 1)
    assert t.summary()["levels"][1]["flips"] == 1      # tetap dihitung sebagai flip


def test_rotasi_mencatat_arah():
    t = ImuTracker()
    a, *_ = board(t, states=(6, 1, 1, 1), faces=(4, 2, 0, 0))
    t.set_level(1, now=100.0)
    a.send(4, 3)            # 6 -> 3 : +90 (searah jarum jam)
    a.send(4, 5)            # 3 -> 5 : 180
    a.send(4, 4)            # 5 -> 4 : -90
    ev = t.sequence()["events"]
    assert [(e["kind"], e["rot_deg"], e["self_loop"]) for e in ev] == [
        ("rotate", 90, False), ("rotate", 180, False), ("rotate", -90, False)]
    assert [e["seq"] for e in ev] == [1, 2, 3]
    assert t.sequence()["patterns"][-1]["blocks"]["A"] == 4


def test_fase_reset_masuk_log_tapi_tidak_masuk_hitungan_level():
    t = ImuTracker()
    a, b, c, d = board(t)
    t.set_level(1, now=100.0)
    c.send(1, 2)                                   # soal: 1 flip
    t.set_level(1, phase="reset", now=110.0)
    c.send(0, 1)                                   # reset: kembali putih
    seq = t.sequence()
    assert [(e["phase"], e["seq"]) for e in seq["events"]] == [("soal", 1), ("reset", 1)]
    assert [(p["phase"], p["seq"]) for p in seq["patterns"]] == [
        ("soal", 0), ("soal", 1), ("reset", 0), ("reset", 1)]
    assert seq["patterns"][2]["blocks"]["C"] == 2  # pola awal fase reset = akhir soal
    assert t.summary()["levels"][1]["flips"] == 1  # flip saat reset tidak dihitung


def test_seq_mulai_lagi_di_level_baru_dan_level_nol_tidak_dicatat():
    t = ImuTracker()
    a, *_ = board(t)
    a.send(0, 1)                                    # level 0: tidak masuk log
    assert t.sequence()["events"] == [] and t.sequence()["patterns"] == []
    t.set_level(1, now=100.0)
    a.send(3, 1)
    t.set_level(5, now=200.0)
    a.send(0, 1)
    ev = t.sequence()["events"]
    assert [(e["level"], e["seq"]) for e in ev] == [(1, 1), (5, 1)]
    t.finish()
    a.send(3, 1)
    assert len(t.sequence()["events"]) == 2


def test_summary_berisi_log_urutan_dan_reset_menghapusnya():
    t = ImuTracker()
    a, *_ = board(t)
    t.set_level(1, now=100.0)
    a.send(0, 1)
    s = t.finish()
    assert len(s["events"]) == 1 and len(s["patterns"]) == 2 and s["block_keys"][0] == "A"
    t.reset_counts()
    assert t.sequence()["events"] == [] and t.sequence()["patterns"] == []


def test_sequence_adalah_salinan():
    t = ImuTracker()
    board(t)
    t.set_level(1, now=100.0)
    seq = t.sequence()
    seq["patterns"][0]["blocks"]["A"] = 99
    assert t.sequence()["patterns"][0]["blocks"]["A"] == 1


# ---------------------------------------------------------------- keadaan langsung (mode riset)
def test_live_blocks_menggabungkan_sisi_dan_euler_lewat_ip():
    t = ImuTracker()
    t.feed(kbs5(1, 1, 3, 1), "10.0.0.1", 100.0)                 # A: sisi -Y, putih
    t.feed(parse("KBS4\t1\t0\t1.1\t-0.1\t91.0\t0\t0\t0\tKBX"), "10.0.0.1", 100.05)   # Euler A
    t.feed(kbs5(2, 1, 2, 1), "10.0.0.2", 100.0)                 # B: tanpa Euler
    live = t.live_blocks(100.5)
    assert live["A"] == {"online": True, "face": 3, "code": 1, "euler": (1.1, -0.1, 91.0), "motion": 0}
    assert live["B"]["euler"] is None and live["B"]["online"]
    assert live["C"] == {"online": False, "face": None, "code": None, "euler": None, "motion": None}
    assert t.live_blocks(200.0)["A"]["online"] is False         # > 3 dtk tanpa paket


def test_sisi_diagonal_belum_dikalibrasi_diperingatkan_dan_dicatat():
    t = ImuTracker()
    a, b, c, d = board(t)
    t.set_level(5, now=100.0)
    t.drain_notices()
    c.send(4, 0)                         # C mendarat di sisi diagonal +Z yang belum dikalibrasi
    c.send(0, 1)                         # kembali putih
    notes = t.drain_notices()
    assert sum("PERINGATAN C: sisi diagonal +Z belum dikalibrasi" in n for n in notes) == 1
    assert t.uncalibrated_faces() == ["C:+Z"]
    assert t.finish()["uncalibrated"] == ["C:+Z"]


def test_tanpa_state_nol_daftar_kalibrasi_kosong():
    t = ImuTracker()
    a, *_ = board(t)
    t.set_level(1, now=100.0)
    a.send(4, 6)
    assert t.sequence()["uncalibrated"] == []


# ---------------------------------------------------------------- selesai ditentukan IMU (mode riset)
def test_solved_at_sama_dengan_waktu_event_terakhir():
    t = ImuTracker(offline_s=60)
    a, b, c, d = board(t)
    t.set_level(1, now=101.0)
    goal = [1, 2, 2, 1]
    for f, now in ((b, 102.0), (c, 103.5)):
        assert t.solved_at(goal, now) is None
        f.now = now
        f.send(1, 2, dt=0)
    assert t.solved_at(goal, 103.54) == 103.5
    e = t.sequence()["events"][-1]
    assert e["t"] == 103.5 and e["t_ms"] == 2500
    c.now = 104.0
    c.send(1, 2, dt=0)                                  # paket tanpa perubahan tidak menggeser waktu
    assert t.solved_at(goal, 104.0) == 103.5


def test_solved_at_hanya_fase_soal_dan_semua_blok_online():
    t = ImuTracker()
    board(t)
    white = [1, 1, 1, 1]
    assert t.solved_at(white, 101.0) is None            # tes belum berjalan
    t.set_level(5, phase="reset", now=101.0)
    assert t.solved_at(white, 101.0) is None
    t.set_level(5, now=101.0)
    assert t.solved_at(white, 101.0) == 101.0           # tidak lebih awal dari mulai soal
    assert t.solved_at(white, 101.0 + t.offline_s) is None
    t2 = ImuTracker()
    Feeder(t2, 1, "10.0.0.1").send(3, 1)
    t2.set_level(1, now=100.0)
    assert t2.solved_at(white, 100.2) is None           # blok lain belum terlihat


def test_sensor_macet_saat_soal_ditandai():
    t = ImuTracker()
    board(t)

    def euler(n, now, *e):
        t.feed(dict(kbs4(n), euler=e), "10.0.0.3", now)     # blok C

    t.set_level(1, now=101.0)
    euler(1, 101.0, 0.0, 0.0, 0.0)
    euler(2, 101.5, 0.1, 88.0, 1.0)                     # hanya sesaat: bukan macet
    euler(3, 102.0, 0.0, 0.0, 0.0)
    euler(4, 102.9, 0.0, 0.0, 0.0)
    assert t.summary()["stuck"] == []
    euler(5, 103.1, 0.0, 0.0, 0.0)
    assert t.summary()["stuck"] == ["C"]
    t.reset_counts()
    assert t.summary()["stuck"] == []


def test_blok_restart_saat_tes_masuk_dropped():
    t = ImuTracker()
    a, *_ = board(t)
    a.now, a.n = 150.0, 10
    a.send(3, 1)
    t.set_level(1, now=151.0)
    a.now, a.n = 155.0, 0                               # counter kembali ke awal
    a.send(3, 1)
    assert t.summary()["dropped"] == ["A"]
