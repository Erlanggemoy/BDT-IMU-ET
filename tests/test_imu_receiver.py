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
    assert s["levels"][2]["blocks"]["B1"] == (1, 1, 90)


def test_level_nol_tidak_masuk_hitungan_per_level_tapi_masuk_total_blok():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    f.send(1, 6)                    # sebelum tes (level 0)
    assert t.summary()["levels"] == {}
    assert t.blocks["B1"].flips == 1


def test_beberapa_blok_dijumlahkan():
    t = ImuTracker()
    a, b = Feeder(t, 1, "10.0.0.1"), Feeder(t, 2, "10.0.0.2")
    t.set_level(3)
    a.send(0, 6); a.send(1, 6)
    b.send(0, 6); b.send(1, 6)
    lvl = t.summary()["levels"][3]
    assert lvl["flips"] == 2 and set(lvl["blocks"]) == {"B1", "B2"}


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
    assert s["levels"] == {} and s["total"]["flips"] == 0 and t.blocks["B1"].flips == 0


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
    assert keys == ["B1", "B2"]
    assert [k for k, _ in t.calibration_targets(200.0, only_id=2)] == ["B2"]


def test_restart_blok_menghapus_state():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    f.n = -1                                 # counter turun ke 0: blok restart
    f.send(0, 3, dt=5.0)
    assert t.blocks["B1"].restarts == 1
    assert t.status(f.now)["ready"] == 1     # state terbaca lagi dari paket baru


def test_paket_hilang_dihitung():
    t = ImuTracker()
    t.feed(kbs5(1, 1, 0, 6), IP, 1.0)
    t.feed(kbs5(1, 5, 0, 6), IP, 1.1)
    assert t.blocks["B1"].lost == 3


def test_blok_tanpa_id_dipetakan_lewat_ip():
    t = ImuTracker()
    t.feed(kbs4(1), IP, 1.0)                 # dikenal hanya lewat IP
    assert "IP " + IP in t.blocks
    t.feed(kbs5(4, 1, 0, 6), IP, 1.1)        # kini ID diketahui
    assert "B4" in t.blocks and "IP " + IP not in t.blocks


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
    assert st["online_keys"] == ["B1", "B2", "B4"]
    assert st["no_face_keys"] == ["B4"]
    assert st["inactive_keys"] == ["B3"]                 # tidak pernah terdeteksi
    st = t.status(200.0)                                 # semua offline
    assert st["online_keys"] == [] and st["inactive_keys"] == ["B1", "B2", "B3", "B4"]


def test_status_blok_di_luar_rentang_ikut_dilaporkan_bila_offline():
    t = ImuTracker(expected_blocks=2)
    Feeder(t, 7, "10.0.0.7").send(0, 6)
    st = t.status(200.0)
    assert st["inactive_keys"] == ["B1", "B2", "B7"]


def test_poll_mencatat_blok_offline_hanya_saat_tes():
    t = ImuTracker()
    f = Feeder(t)
    f.send(0, 6)
    t.poll(500.0)                             # level 0: tidak dicatat
    assert t.summary()["dropped"] == []
    t.set_level(2)
    t.poll(501.0)
    t.poll(502.0)                             # tidak dobel
    assert t.summary()["dropped"] == ["B1"]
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
    assert (b["key"], b["online"], b["face"], b["code"]) == ("B1", True, 1, 3)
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
