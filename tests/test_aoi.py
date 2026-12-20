import pytest
from bdt.sensors.aoi import AoiTracker, build_rects, AOI_NAMES

W = H = 1000


def make(rects=True):
    tr = AoiTracker(W, H)
    if rects:
        tr.set_rects(build_rects(W, H))
    return tr


def feed(tr, samples):
    for ts, x, y in samples:
        tr.on_gaze(ts, x, y)


def only(tr, *names):
    """Pastikan hanya AOI di 'names' yang > 0."""
    for k, v in tr.dwell.items():
        if k in names:
            assert v > 0, k
        else:
            assert v == 0, k

def test_build_rects_layout_1920x1080():
    r = build_rects(1920, 1080)
    assert r["AOI1"] == (0, 0, 960, 1080)
    assert r["AOI2"] == (960, 0, 1920, 1080)
    assert r["B1"] == (960, 0, 1440, 540)
    assert r["B2"] == (1440, 0, 1920, 540)
    assert r["B3"] == (960, 540, 1440, 1080)
    assert r["B4"] == (1440, 540, 1920, 1080)


def test_b1_sampai_b4_sama_besar_480x540():
    r = build_rects(1920, 1080)
    for k in ("B1", "B2", "B3", "B4"):
        x1, y1, x2, y2 = r[k]
        assert (x2 - x1, y2 - y1) == (480, 540), k


def test_b1_sampai_b4_menutup_aoi2_tanpa_tumpang_tindih():
    r = build_rects(1920, 1080)
    area = lambda q: (q[2] - q[0]) * (q[3] - q[1])
    assert sum(area(r[k]) for k in ("B1", "B2", "B3", "B4")) == area(r["AOI2"])


def test_build_rects_ukuran_ganjil_dibulatkan_ke_bawah():
    r = build_rects(1001, 999)
    assert r["B1"] == (500, 0, 750, 499) and r["B4"] == (750, 499, 1001, 999)

def test_first_sample_counts_nothing():
    tr = make()
    feed(tr, [(0, 0.3, 0.3)])
    only(tr)


def test_dwell_accumulates_in_overlapping_aois():
    tr = make()
    feed(tr, [(0, 0.6, 0.1), (30_000, 0.6, 0.1)])   # (600,100): AOI2 + B1, di luar gambar soal
    only(tr, "AOI2", "B1")
    assert tr.dwell["AOI2"] == pytest.approx(0.03)
    assert tr.dwell["B1"] == pytest.approx(0.03)


def test_stopwatch_hanya_aoi1():
    tr = make()
    feed(tr, [(0, 0.3, 0.3), (30_000, 0.3, 0.3)])   # (300,300)
    only(tr, "AOI1")


def test_split_boundary_belongs_to_right_half():
    tr = make()
    feed(tr, [(0, 0.5, 0.1), (30_000, 0.5, 0.1)])    # x = 500 tepat
    only(tr, "AOI2", "B1")


def test_just_left_of_split_belongs_to_aoi1():
    tr = make()
    feed(tr, [(0, 0.499, 0.1), (30_000, 0.499, 0.1)])
    only(tr, "AOI1")


def test_quadrant_boundaries_are_half_open():
    tr = make()
    feed(tr, [(0, 0.75, 0.5), (30_000, 0.75, 0.5)])  # (750,500) tepat titik tengah
    only(tr, "AOI2", "B4")
    tr = make()
    feed(tr, [(0, 0.749, 0.499), (30_000, 0.749, 0.499)])
    only(tr, "AOI2", "B1")
    tr = make()
    feed(tr, [(0, 0.75, 0.499), (30_000, 0.75, 0.499)])
    only(tr, "AOI2", "B2")
    tr = make()
    feed(tr, [(0, 0.749, 0.5), (30_000, 0.749, 0.5)])
    only(tr, "AOI2", "B3")


def test_jumlah_b1_sampai_b4_sama_dengan_aoi2():
    tr = make()
    tr.set_level(1)
    pts = [(0.55, 0.05), (0.95, 0.05), (0.55, 0.95), (0.95, 0.95), (0.75, 0.35), (0.62, 0.6), (0.3, 0.3)]
    feed(tr, [(i * 20_000, x, y) for i, (x, y) in enumerate(pts * 5)])
    for row in (tr.snapshot(), tr.snapshot_levels()[1]):
        assert sum(row[k] for k in ("B1", "B2", "B3", "B4")) == pytest.approx(row["AOI2"])


@pytest.mark.parametrize("t2", [0, -1000, 500_000, 600_000])
def test_dt_outside_window_is_ignored(t2):
    tr = make()
    feed(tr, [(1_000, 0.3, 0.3), (1_000 + t2, 0.3, 0.3)])
    only(tr)


def test_dt_just_inside_window_counts():
    tr = make()
    feed(tr, [(0, 0.3, 0.3), (490_000, 0.3, 0.3)])
    assert tr.dwell["AOI1"] == pytest.approx(0.49)


def test_rejected_dt_still_advances_previous_timestamp():
    tr = make()
    feed(tr, [(0, 0.3, 0.3), (600_000, 0.3, 0.3), (630_000, 0.3, 0.3)])
    assert tr.dwell["AOI1"] == pytest.approx(0.03)


def test_gaze_outside_screen_counts_nothing_but_time_advances():
    tr = make()
    feed(tr, [(0, 0.3, 0.3), (30_000, 1.2, 0.3), (60_000, 0.3, 0.3)])
    assert tr.dwell["AOI1"] == pytest.approx(0.03)   # bukan 0.06


def test_no_rects_does_not_touch_timestamp():
    tr = make(rects=False)
    feed(tr, [(0, 0.3, 0.3), (30_000, 0.3, 0.3)])
    only(tr)
    tr.set_rects(build_rects(W, H))
    feed(tr, [(60_000, 0.3, 0.3)])                   # sampel "pertama" lagi
    only(tr)
    feed(tr, [(90_000, 0.3, 0.3)])
    assert tr.dwell["AOI1"] == pytest.approx(0.03)


def test_reset_zeroes_and_forgets_previous_sample():
    tr = make()
    feed(tr, [(0, 0.3, 0.3), (30_000, 0.3, 0.3)])
    tr.reset()
    assert tr.snapshot() == {k: 0.0 for k in AOI_NAMES}
    feed(tr, [(60_000, 0.3, 0.3)])
    only(tr)


def test_snapshot_is_a_copy():
    tr = make()
    feed(tr, [(0, 0.3, 0.3), (30_000, 0.3, 0.3)])
    snap = tr.snapshot()
    snap["AOI1"] = 99
    assert tr.dwell["AOI1"] == pytest.approx(0.03)


def test_set_rects_copies_input():
    tr = make(rects=False)
    rects = build_rects(W, H)
    tr.set_rects(rects)
    rects.clear()
    feed(tr, [(0, 0.3, 0.3), (30_000, 0.3, 0.3)])
    assert tr.dwell["AOI1"] > 0

# ---------------------------------------------------------------- per level
def test_dwell_dicatat_per_level():
    tr = make()
    tr.set_level(1)
    feed(tr, [(0, 0.1, 0.5), (100_000, 0.1, 0.5), (200_000, 0.1, 0.5)])      # AOI1 0,2 dtk
    tr.set_level(2)
    feed(tr, [(300_000, 0.9, 0.5), (400_000, 0.9, 0.5)])                     # AOI2 0,2 dtk (dt pertama 0,1)
    lv = tr.snapshot_levels()
    assert lv[1]["AOI1"] == pytest.approx(0.2)
    assert lv[2]["AOI2"] == pytest.approx(0.2) and lv[2]["AOI1"] == 0
    assert tr.snapshot()["AOI1"] == pytest.approx(0.2)                  # total tetap dihitung


def test_total_sama_dengan_jumlah_per_level():
    tr = make()
    for lvl, x in ((1, 0.9), (2, 0.9), (3, 0.1)):
        tr.set_level(lvl)
        feed(tr, [(lvl * 1_000_000 + i * 100_000, x, 0.3) for i in range(4)])
    total = tr.snapshot()
    lv = tr.snapshot_levels()
    for name in AOI_NAMES:
        assert total[name] == pytest.approx(sum(row[name] for row in lv.values()))


def test_level_nol_tidak_dicatat_per_level_tapi_masuk_total():
    tr = make()
    feed(tr, [(0, 0.9, 0.5), (100_000, 0.9, 0.5)])
    assert tr.snapshot_levels() == {}
    assert tr.snapshot()["AOI2"] == pytest.approx(0.1)


def test_reset_menghapus_per_level():
    tr = make()
    tr.set_level(1)
    feed(tr, [(0, 0.9, 0.5), (100_000, 0.9, 0.5)])
    tr.reset()
    assert tr.snapshot_levels() == {} and tr.level == 0


def test_snapshot_levels_adalah_salinan():
    tr = make()
    tr.set_level(1)
    feed(tr, [(0, 0.9, 0.5), (100_000, 0.9, 0.5)])
    snap = tr.snapshot_levels()
    snap[1]["AOI2"] = 999
    assert tr.snapshot_levels()[1]["AOI2"] == pytest.approx(0.1)
    
# ---- urutan kunjungan zona (graph tatapan)

def test_kunjungan_zona_berurutan():
    tr = make()
    tr.set_level(1, now=0)
    # (200,500) AOI1 -> (600,200) kuadran B1 = zona A -> (900,900) kuadran B4 = zona D
    feed(tr, [(0, 0.2, 0.5), (10_000, 0.2, 0.5), (20_000, 0.6, 0.2), (30_000, 0.6, 0.2),
              (40_000, 0.9, 0.9)])
    v = tr.snapshot_visits()
    assert [(x["zone"], x["t_ms"]) for x in v] == [("Timer", 0), ("A", 10), ("D", 30)]
    assert v[1]["dur_s"] == pytest.approx(0.02)


def test_kunjungan_dipisah_per_level():
    tr = make()
    tr.set_level(1, now=0)
    feed(tr, [(0, 0.6, 0.2), (10_000, 0.6, 0.2)])
    tr.set_level(5, now=0.01)
    feed(tr, [(20_000, 0.6, 0.2), (30_000, 0.6, 0.2)])
    v = tr.snapshot_visits()
    assert [(x["level"], x["zone"], x["t_ms"]) for x in v] == [(1, "A", 0), (5, "A", 0)]


def test_level_0_tidak_mencatat_kunjungan():
    tr = make()
    feed(tr, [(0, 0.6, 0.2), (10_000, 0.6, 0.2)])
    assert tr.snapshot_visits() == []


def test_detik_0_adalah_mulai_soal_bukan_tatapan_pertama():
    tr = make()
    tr.set_level(1, now=100.0)
    # jam eye tracker berbeda dari jam PC: ts 5.000.000 us = jam PC 100,0
    for ts, x, late in ((5_000_000, 1.5, 0.004), (5_400_000, 1.5, 0.0), (5_800_000, 1.5, 0.03),
                        (6_000_000, 0.6, 0.01), (6_030_000, 0.6, 0.0)):
        tr.sync_clock(ts, 95.0 + ts / 1e6 + late)       # late = callback datang terlambat
        tr.on_gaze(ts, x, 0.2)
    v = tr.snapshot_visits()
    assert [(x["zone"], x["t_ms"]) for x in v] == [("A", 800)]    # bukan 0


def test_kembali_ke_zona_sama_setelah_keluar_layar_jadi_kunjungan_baru():
    tr = make()
    tr.set_level(1, now=0)
    feed(tr, [(0, 0.6, 0.2), (100_000, 0.6, 0.2), (200_000, 1.5, 0.2), (300_000, 1.5, 0.2),
              (400_000, 0.6, 0.2),                      # kembali ke A
              (2_000_000, 0.6, 0.2), (2_100_000, 0.6, 0.2)])      # tatapan hilang 1,6 dtk
    v = tr.snapshot_visits()
    assert [(x["zone"], x["t_ms"], round(x["dur_s"], 2)) for x in v] == [
        ("A", 0, 0.1), ("A", 300, 0.1), ("A", 2000, 0.1)]
    assert sum(x["dur_s"] for x in v) == pytest.approx(tr.snapshot_levels()[1]["B1"])


def test_tatapan_setelah_soal_selesai_dipotong():
    tr = make()
    tr.set_level(1, now=0)
    # A 0-200 ms, Timer 200-400 ms, D 400-500 ms
    feed(tr, [(0, 0.6, 0.2), (200_000, 0.6, 0.2), (400_000, 0.2, 0.5), (500_000, 0.9, 0.9)])
    tr.end_level(1, 0.35)
    v = tr.snapshot_visits()
    assert [(x["zone"], round(x["dur_s"], 3)) for x in v] == [("A", 0.2), ("Timer", 0.15)]   # D hilang
    lv = tr.snapshot_levels()[1]
    assert lv["AOI1"] == pytest.approx(0.15) and lv["AOI2"] == pytest.approx(0.2) == lv["B1"]
    assert lv["B4"] == pytest.approx(0)
    assert tr.snapshot_levels()[1] == lv                # dipanggil ulang: tidak terpotong dua kali


def test_level_tanpa_end_level_tidak_dipotong():
    tr = make()
    tr.set_level(1, now=0)
    feed(tr, [(0, 0.6, 0.2), (200_000, 0.6, 0.2)])
    tr.end_level(1, 0.1)
    tr.set_level(2, now=0.2)                            # level lain tidak terpengaruh
    feed(tr, [(400_000, 0.6, 0.2)])
    assert tr.snapshot_levels()[2]["B1"] == pytest.approx(0.2)
    assert [round(x["dur_s"], 3) for x in tr.snapshot_visits()] == [0.1, 0.2]


def test_jam_yang_baru_stabil_kemudian_tidak_membuat_kunjungan_bertumpuk():
    tr = make()
    tr.set_level(1, now=0)
    # callback pertama terlambat 50 ms, sesudahnya tepat waktu
    for ts, x, late in ((100_000, 0.6, 0.05), (200_000, 0.6, 0.05), (300_000, 0.2, 0.0), (400_000, 0.2, 0.0)):
        tr.sync_clock(ts, ts / 1e6 + late)
        tr.on_gaze(ts, x, 0.2)
    assert [(x["zone"], x["t_ms"], round(x["dur_s"], 3)) for x in tr.snapshot_visits()] == [
        ("A", 100, 0.1), ("Timer", 200, 0.2)]
