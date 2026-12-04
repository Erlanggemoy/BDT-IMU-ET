import copy

import pytest

from bdt.research.session import (DONE, OK, RESET, SOLVED, TASK, TIMEOUT, WAIT_START,
                                  ResearchSession, block_checks, check_block, gate_reasons,
                                  make_reference, parse_hold, parse_levels, parse_time_limits,
                                  parse_tolerance, reference_problems)

KEYS = ("A", "B", "C", "D")

# Initial pattern asli (tangkapan bdt_receiver): semua putih, sisi -Y / +Y / +X / +X
FACE = {"-Y": 3, "+Y": 2, "+X": 0, "-X": 1}
INITIAL = {
    "A": {"online": True, "face": FACE["-Y"], "code": 1, "euler": (1.1, -0.1, 91.0), "motion": 0},
    "B": {"online": True, "face": FACE["+Y"], "code": 1, "euler": (354.3, 0.9, -91.4), "motion": 0},
    "C": {"online": True, "face": FACE["+X"], "code": 1, "euler": (1.2, 88.2, 1.3), "motion": 0},
    "D": {"online": True, "face": FACE["+X"], "code": 1, "euler": (354.1, 86.0, 177.9), "motion": 0},
}


def live(**changes):
    """Salinan INITIAL dengan perubahan per blok, mis. live(C={"code": 2})."""
    out = copy.deepcopy(INITIAL)
    for k, v in changes.items():
        out[k].update(v)
    return out


def rotated(block, deg):
    """Blok diputar di atas meja (sisi atas tetap): heading berubah = putar di sumbu vertikal dunia."""
    h, r, p = INITIAL[block]["euler"]
    return {block: {"euler": ((h + deg) % 360, r, p)}}


def ready_session(**kw):
    s = ResearchSession(**kw)
    assert s.set_reference(0.0, live()) == []
    return s


# ---------------------------------------------------------------- konfigurasi
def test_parse_levels():
    assert parse_levels("1b,5b") == ("1b", "5b")
    assert parse_levels(" 1B , 5b # catatan") == ("1b", "5b")
    assert parse_levels("") == ("1b", "5b")                 # default
    for bad in ("1e", "9a", "15b", "1b,1c", "x"):
        assert parse_levels(bad) == ("1b", "5b"), bad
    assert parse_levels("2a,4c,8d") == ("2a", "4c", "8d")


def test_parse_time_limits():
    assert parse_time_limits("30,90", 2) == (30.0, 90.0)
    assert parse_time_limits("45, 120 # dtk", 2) == (45.0, 120.0)
    assert parse_time_limits("30", 2) == (30.0, 90.0)        # jumlah tidak cocok -> default
    assert parse_time_limits("30,-1", 2) == (30.0, 90.0)
    assert parse_time_limits("abc", 2) == (30.0, 90.0)
    assert parse_time_limits("", 3) == (90.0, 90.0, 90.0)    # default tidak cocok jumlahnya


def test_parse_hold_dan_toleransi():
    assert parse_hold("1.5") == 1.5 and parse_hold("0") == 0
    assert parse_hold("-1") == 1.0 and parse_hold("x") == 1.0 and parse_hold("") == 1.0
    assert parse_tolerance("30") == 30.0
    assert parse_tolerance("0") == 45.0 and parse_tolerance("90") == 45.0 and parse_tolerance("") == 45.0


def test_jumlah_soal_dan_batas_harus_sama():
    with pytest.raises(ValueError):
        ResearchSession(levels=("1b", "5b"), time_limits=(30,))


# ---------------------------------------------------------------- acuan initial pattern
def test_acuan_hanya_bisa_disimpan_bila_semua_putih_online_dan_euler_terbaca():
    assert reference_problems(KEYS, live()) == []
    probs = reference_problems(KEYS, live(A={"online": False}, B={"code": 2},
                                          C={"face": None, "code": None}, D={"euler": None}))
    assert probs == ["A: tidak online", "B: sisi atas belum putih", "C: sisi belum terbaca",
                     "D: orientasi (Euler) belum terbaca"]
    ref = make_reference(KEYS, live())
    assert ref["A"] == {"face": 3, "code": 1, "euler": (1.1, -0.1, 91.0)}


def test_set_reference_menolak_dan_menyimpan():
    s = ResearchSession()
    assert s.set_reference(0.0, live(B={"code": 2})) == ["B: sisi atas belum putih"]
    assert s.reference is None
    assert s.set_reference(1.0, live()) == []
    assert s.reference["D"]["face"] == FACE["+X"] and len(s.reference_log) == 1


def test_tanpa_acuan_start_dikunci():
    s = ResearchSession()
    assert s.reasons(live()) == ["Initial pattern belum disimpan"]
    assert not s.can_start(live())
    assert s.checks(live())["A"] == ("no_ref", None)


# ---------------------------------------------------------------- cek tiap blok
def test_pola_sama_dengan_acuan_lolos():
    s = ready_session()
    assert s.can_start(live())
    assert all(st == OK for st, _ in s.checks(live()).values())


def test_data_asli_waktu_lain_tetap_lolos():
    # tangkapan pertama (sebelum B1 di-flip 2x) dibandingkan acuan dari tangkapan kedua
    s = ready_session()
    earlier = live(A={"euler": (0.6, -0.1, 90.9)}, B={"euler": (354.0, 0.9, -91.4)},
                   C={"euler": (0.1, 88.2, 1.2)}, D={"euler": (353.6, 85.9, 177.9)})
    assert s.reasons(earlier) == []


def test_status_tiap_jenis_kesalahan():
    ref = make_reference(KEYS, live())
    assert check_block(ref["A"], live(A={"online": False})["A"]) == ("offline", None)
    assert check_block(ref["A"], live(A={"face": None, "code": None})["A"]) == ("unread", None)
    assert check_block(ref["C"], live(C={"face": FACE["-X"], "code": 2})["C"]) == ("not_white", None)
    # sisi putih lain di atas (C punya dua sisi putih: +X dan +Y)
    assert check_block(ref["C"], live(C={"face": FACE["+Y"]})["C"]) == ("wrong_face", None)
    assert check_block(ref["A"], live(A={"euler": None})["A"]) == ("no_euler", None)


def test_sisi_benar_tapi_diputar_di_meja():
    # putar heading: sisi merah pindah dari arah jauh ke samping (90) atau ke arah peserta (180)
    s = ready_session()
    st, ang = s.checks(live(**rotated("A", 180)))["A"]
    assert st == "wrong_dir" and ang == pytest.approx(180, abs=0.5)
    st, ang = s.checks(live(**rotated("A", 90)))["A"]
    assert st == "wrong_dir" and ang == pytest.approx(90, abs=0.5)
    st, ang = s.checks(live(**rotated("A", 20)))["A"]       # sedikit miring: masih OK
    assert st == OK and ang == pytest.approx(20, abs=0.5)
    assert s.reasons(live(**rotated("A", 180))) == ["A: arah hadap salah"]


def test_toleransi_bisa_diatur():
    s = ready_session(orient_tol_deg=15)
    assert s.checks(live(**rotated("A", 20)))["A"][0] == "wrong_dir"


def test_block_checks_dan_gate_reasons_fungsi_bebas():
    ref = make_reference(KEYS, live())
    checks = block_checks(KEYS, ref, live(B={"online": False}))
    assert checks["B"] == ("offline", None) and checks["A"][0] == OK
    assert gate_reasons(KEYS, ref, live(B={"online": False}, D={"code": 2})) == [
        "B: tidak online", "D: belum putih"]
    assert gate_reasons(KEYS, None, live()) == ["Initial pattern belum disimpan"]


# ---------------------------------------------------------------- alur lengkap
def test_alur_selesai_reset_otomatis_lalu_timeout():
    s = ready_session()
    assert s.phase == WAIT_START
    t1 = s.begin_trial(100.0)
    assert (s.phase, t1.variant, t1.level, t1.limit_s) == (TASK, "1b", 1, 30.0)
    assert s.remaining_s(110.0) == 20.0

    s.solve(112.25)                                          # 1b selesai
    assert s.phase == RESET and t1.status == SOLVED and t1.time_s == 12.25
    assert s.remaining_s(113.0) is None

    assert not s.update_reset(113.0, live(C={"code": 2}))    # C masih merah
    assert not s.update_reset(114.0, live())                 # cocok, mulai menahan
    assert not s.update_reset(114.9, live())                 # < 1 dtk
    assert s.update_reset(115.0, live())                     # tahan 1 dtk: lolos
    assert s.next_trial.reset_before_s == 2.75 and s.next_trial.reset_manual is False

    t2 = s.begin_trial(118.0)                                # setelah hitung mundur
    assert (s.phase, t2.variant, t2.limit_s) == (TASK, "5b", 90.0)
    assert s.tick(207.9) is None
    assert s.tick(208.5) is t2                               # 90 dtk lewat
    assert t2.status == TIMEOUT and t2.time_s == 90.0
    assert s.phase == DONE
    assert s.tick(300.0) is None and s.solve(300.0) is None   # setelah selesai diabaikan


def test_reset_dengan_arah_salah_tidak_lolos():
    s = ready_session()
    s.begin_trial(0.0)
    s.solve(5.0)
    for t in (6.0, 7.0, 8.0):
        assert not s.update_reset(t, live(**rotated("A", 180)))   # putih tapi terbalik arah
    s.update_reset(9.0, live())
    assert s.update_reset(10.0, live())


def test_timeout_soal_pertama_masuk_fase_reset():
    s = ready_session()
    s.begin_trial(0.0)
    assert s.tick(29.9) is None
    tr = s.tick(30.0)
    assert tr.status == TIMEOUT and tr.time_s == 30.0
    assert s.phase == RESET


def test_solve_setelah_timeout_tidak_mengubah_hasil():
    s = ready_session()
    s.begin_trial(0.0)
    s.tick(31.0)
    assert s.solve(31.5) is None
    assert s.trials[0].status == TIMEOUT


def test_pola_terputus_mengulang_hitungan_tahan():
    s = ready_session()
    s.begin_trial(0.0)
    s.solve(5.0)
    s.update_reset(6.0, live())
    s.update_reset(6.8, live(A={"code": 2}))                 # sempat berubah lagi
    assert not s.update_reset(7.5, live())
    assert not s.update_reset(8.4, live())
    assert s.update_reset(8.5, live())


def test_blok_offline_saat_reset_menahan_lalu_reset_manual():
    s = ready_session()
    s.begin_trial(0.0)
    s.solve(5.0)
    for t in (6.0, 8.0, 10.0):
        assert not s.update_reset(t, live(C={"online": False}))
    assert s.manual_reset(12.5)
    assert s.next_trial.reset_manual is True and s.next_trial.reset_before_s == 7.5
    assert not s.manual_reset(13.0)                          # sudah lolos
    s.begin_trial(16.0)
    assert s.phase == TASK


def test_acuan_bisa_disimpan_ulang_saat_reset_tapi_tidak_saat_soal():
    s = ready_session()
    s.begin_trial(0.0)
    assert s.set_reference(1.0, live()) == ["Tidak bisa menyimpan initial pattern di fase soal"]
    s.solve(5.0)
    # blok A restart: heading berawal dari arah baru, acuan lama tidak cocok lagi
    restarted = live(**rotated("A", 120))
    assert not s.update_reset(6.0, restarted)
    assert s.set_reference(7.0, restarted) == []
    assert len(s.reference_log) == 2
    s.update_reset(7.5, restarted)
    assert s.update_reset(8.5, restarted)


def test_reset_lolos_tetap_lolos_walau_pola_berubah():
    s = ready_session()
    s.begin_trial(0.0)
    s.solve(5.0)
    s.update_reset(6.0, live())
    assert s.update_reset(7.0, live())
    assert s.update_reset(7.5, live(B={"code": 2}))          # hitung mundur sudah berjalan


def test_tidak_bisa_mulai_soal_sebelum_reset_lolos():
    s = ready_session()
    s.begin_trial(0.0)
    with pytest.raises(RuntimeError):
        s.begin_trial(1.0)                                   # masih fase soal
    s.solve(5.0)
    with pytest.raises(RuntimeError):
        s.begin_trial(6.0)                                   # reset belum lolos
    s.manual_reset(6.0)
    s.begin_trial(7.0)
    s.solve(8.0)
    assert s.phase == DONE
    with pytest.raises(RuntimeError):
        s.begin_trial(9.0)


def test_reset_hanya_di_fase_reset():
    s = ready_session()
    assert not s.update_reset(1.0, live())
    assert not s.manual_reset(1.0)
    s.begin_trial(2.0)
    assert not s.manual_reset(3.0)


def test_hold_nol_langsung_lolos():
    s = ready_session(reset_hold_s=0)
    s.begin_trial(0.0)
    s.solve(1.0)
    assert s.update_reset(1.2, live())


def test_results_berisi_semua_soal():
    s = ready_session()
    s.begin_trial(10.0)
    s.solve(20.0)
    res = s.results()
    assert [r["variant"] for r in res] == ["1b", "5b"]
    assert res[0]["status"] == SOLVED and res[0]["time_s"] == 10.0
    assert res[0]["reset_before_s"] is None
    assert res[1]["status"] == "" and res[1]["time_s"] is None   # belum dimainkan


def test_tiga_soal_dua_kali_reset():
    s = ready_session(levels=("1b", "3a", "5b"), time_limits=(30, 60, 90))
    s.begin_trial(0.0); s.solve(10.0)
    s.manual_reset(12.0); s.begin_trial(15.0); s.tick(80.0)
    s.update_reset(81.0, live()); s.update_reset(82.0, live())
    s.begin_trial(85.0); s.solve(100.0)
    res = s.results()
    assert [r["status"] for r in res] == [SOLVED, TIMEOUT, SOLVED]
    assert [r["reset_manual"] for r in res] == [False, True, False]
    assert [r["reset_before_s"] for r in res] == [None, 2.0, 2.0]
    assert s.phase == DONE
