"""Alur mode riset di GUI (ResearchFlowMixin) dengan widget tiruan: tidak membuka jendela."""
import copy
from unittest import mock

import pytest

import bdt.ui.research_flow as rf
from bdt.research.summary import goal_pattern
from bdt.research.session import DONE, RESET, SOLVED, TASK, TIMEOUT, ResearchSession

INITIAL = {
    "A": {"online": True, "face": 3, "code": 1, "euler": (1.1, -0.1, 91.0), "motion": 0},
    "B": {"online": True, "face": 2, "code": 1, "euler": (354.3, 0.9, -91.4), "motion": 0},
    "C": {"online": True, "face": 0, "code": 1, "euler": (1.2, 88.2, 1.3), "motion": 0},
    "D": {"online": True, "face": 0, "code": 1, "euler": (354.1, 86.0, 177.9), "motion": 0},
}


class FakeApp(rf.ResearchFlowMixin):
    """Atribut TimeIn yang dipakai mixin, tanpa Tk."""

    def __init__(self, clock):
        self.clock = clock
        self.live = copy.deepcopy(INITIAL)
        self.imu = mock.Mock()
        self.imu.solved_at.return_value = None          # pola belum sama dengan goal
        self.imu.live_blocks.side_effect = lambda: copy.deepcopy(self.live)
        self.imu.finish.return_value = {"block_keys": ["A", "B", "C", "D"], "events": [], "patterns": [],
                                        "levels": {1: {"flips": 2, "rots": 0, "deg": 0}},
                                        "total": {"flips": 2, "rots": 0, "deg": 0}, "dropped": []}
        self.aoi = mock.Mock()
        self.et = mock.Mock()
        self.gaze_dot = mock.Mock()
        self.image_label = mock.Mock()
        self.current_level_button = mock.Mock()
        self.button_0 = mock.Mock()
        self.research_label = mock.Mock()
        self.frame_width = 400
        self.game_started = True
        self.task_flag = {n: False for n in range(1, 9)}
        self.level_variants = {}
        self.recorded = []
        self.loaded = []
        self.timer_running = False
        self.scheduled = []         # (ms, fungsi) dari after()
        self.countdowns = []
        self.ended = False
        self._reset_canvas = None
        self._reset_polling = False
        self._start_angles = {}
        self.nick_name, self.age_range_code, self.gender_code = "Budi", "21", "L"
        self.research = ResearchSession(reset_hold_s=1.0)
        assert self.research.set_reference(clock(), self.live) == []

    # --- pengganti metode TimeIn / Tk
    def after(self, ms, fn=None):
        self.scheduled.append((ms, fn))

    def winfo_exists(self):
        return True

    def run_start_countdown(self, seconds, caption="", on_done=None):
        self.countdowns.append((caption, on_done))

    def load_level_image(self, variant):
        self.loaded.append(variant)

    def reset_timer(self):
        self.timer_running = False

    def start_timer(self):
        self.timer_running = True

    def stop_timer(self):
        self.timer_running = False

    def _record_level(self, level, seconds):
        self.recorded.append((level, seconds))

    def end_test(self):
        self.ended = True

    def _show_reset_screen(self):
        self.reset_shown = True

    def _draw_reset_screen(self, checks):
        self.last_checks = checks


@pytest.fixture
def app():
    now = [1000.0]
    with mock.patch.object(rf.time, "time", lambda: now[0]):
        a = FakeApp(lambda: now[0])
        a.now = now
        yield a


def imu_solved(app, ago=0.0):
    """IMU: pola goal tercapai `ago` detik yang lalu, lalu satu putaran timer."""
    app.imu.solved_at.return_value = app.now[0] - ago
    app._research_tick()
    app.imu.solved_at.return_value = None


def run_pending(app):
    """Jalankan satu putaran callback after() yang tertunda."""
    pending, app.scheduled = app.scheduled, []
    for _ms, fn in pending:
        if fn is not None:
            fn()


def test_alur_penuh_selesai_reset_otomatis_timeout(app):
    app._research_begin_trial()                          # soal 1
    assert app.research.phase == TASK and app.loaded == ["1b"]
    assert app.current_question == 1 and app.task_flag[1] is True
    app.imu.set_level.assert_called_with(1, now=1000.0)  # detik 0 IMU dan tatapan sama
    app.aoi.set_level.assert_called_with(1, 1000.0)
    assert app.timer_running and app._aoi_paused is False

    app.now[0] += 12.0
    imu_solved(app)                                      # IMU: pola = goal
    app.imu.solved_at.assert_called_with([int(c) for c in goal_pattern("1b")])
    assert app.recorded == [(1, 12.0)]
    assert app.research.phase == RESET and not app.timer_running
    assert app._aoi_paused is True
    app.aoi.set_level.assert_called_with(0)
    app.imu.set_level.assert_called_with(5, phase="reset")
    app.image_label.grid_remove.assert_called()          # gambar soal disembunyikan

    app.live["C"]["code"] = 2                            # C belum kembali
    app.now[0] += 0.2
    run_pending(app)
    assert app.countdowns == [] and app.last_checks["C"][0] == "not_white"

    app.live["C"]["code"] = 1                            # semua kembali, tahan 1 dtk
    for _ in range(6):
        app.now[0] += 0.2
        run_pending(app)
    assert len(app.countdowns) == 1 and app.countdowns[0][0] == "Soal 2 dimulai dalam"

    app.now[0] += 3.0
    app.countdowns[0][1]()                               # hitung mundur selesai -> soal 2
    assert app.research.phase == TASK and app.loaded == ["1b", "5b"] and app.current_question == 5
    assert app._aoi_paused is False
    app.current_level_button.configure.assert_called_with(text="Soal 2 dari 2")

    app.now[0] += 90.5
    app._research_tick()                                 # batas 90 dtk
    assert app.research.phase == DONE and app.ended
    assert app.recorded[-1] == (5, 90.0)
    assert [t.status for t in app.research.trials] == [SOLVED, TIMEOUT]


def test_ctrl_r_hanya_saat_reset_dan_mencatat_manual(app):
    app._research_manual_reset()                         # sebelum soal: diabaikan
    assert app.countdowns == []
    app._research_begin_trial()
    app._research_manual_reset()                         # saat soal: diabaikan
    assert app.research.phase == TASK and app.countdowns == []
    app.now[0] += 30.0
    app._research_tick()                                 # timeout soal 1 -> reset
    app.live["B"]["online"] = False                      # blok B mati
    app.now[0] += 5.0
    run_pending(app)
    assert app.countdowns == []
    app._research_manual_reset()
    assert len(app.countdowns) == 1
    assert app.research.next_trial.reset_manual is True
    run_pending(app)                                     # polling sudah berhenti
    assert len(app.countdowns) == 1


def test_pola_goal_saat_reset_diabaikan(app):
    app._research_begin_trial()
    app.now[0] += 5.0
    imu_solved(app)
    n = len(app.recorded)
    imu_solved(app)                                      # pola lama masih cocok saat reset
    assert len(app.recorded) == n and app.research.phase == RESET


def test_start_terkunci_sampai_pola_cocok(app):
    app.game_started = False
    app.research.reference = None
    app._research_poll_pretest()
    app.button_0.configure.assert_called_with(state="disabled")
    assert app.research.set_reference(app.now[0], app.live) == []
    app._research_poll_pretest()
    app.button_0.configure.assert_called_with(state="normal")
    app.live["A"]["euler"] = (181.1, -0.1, 91.0)         # A diputar 180 di meja
    app._research_poll_pretest()
    app.button_0.configure.assert_called_with(state="disabled")
    text = app.research_label.configure.call_args.kwargs["text"]
    assert "A: ✗ arah salah (~180°)" in text


def test_simpan_initial_pattern_ditolak_bila_ada_blok_merah(app):
    app.game_started = False
    app.research.reference = None
    app.live["D"]["code"] = 2
    app._research_save_reference()
    assert app.research.reference is None and app._research_hint == "Gagal simpan (1 blok belum siap)"
    app.live["D"]["code"] = 1
    app._research_save_reference()
    assert app.research.reference is not None and "tersimpan" in app._research_hint


def test_panel_pratest_baris_tetap_dan_tidak_redraw_tanpa_perubahan(app):
    """Panel tidak boleh berubah ukuran/redraw tiap polling (penyebab tampilan bergetar)."""
    app.game_started = False
    texts = set()
    for euler_a in ((1.1, -0.1, 91.0), (3.0, -0.1, 91.0), (0.2, -0.3, 90.6)):   # derau sensor
        app.live["A"]["euler"] = euler_a
        texts.add(app._research_status_text()[0])
    assert len(texts) == 1                               # derau kecil: teks sama persis
    for case in ({}, {"A": {"euler": (181.1, -0.1, 91.0)}}, {"B": {"online": False}},
                 {"C": {"code": 2}, "D": {"euler": None}}):
        for k, v in case.items():
            app.live[k].update(v)
        assert app._research_status_text()[0].count(chr(10)) == rf.STATUS_LINES - 1
    app.research.reference = None
    assert app._research_status_text()[0].count(chr(10)) == rf.STATUS_LINES - 1
    app.imu = None
    assert app._research_status_text()[0].count(chr(10)) == rf.STATUS_LINES - 1


def test_polling_tidak_memanggil_configure_bila_tidak_berubah(app):
    app.game_started = False
    for _ in range(5):
        app._research_poll_pretest()
    assert app.research_label.configure.call_count == 1
    assert app.button_0.configure.call_count == 1
    app.live["C"]["code"] = 2
    app._research_poll_pretest()
    assert app.research_label.configure.call_count == 2


def test_akhir_sesi_menyimpan_hasil_dan_log_urutan(app, tmp_path):
    app._research_begin_trial()
    app.now[0] += 10.0
    imu_solved(app)
    app._research_manual_reset()
    app.live["A"]["euler"] = (21.1, -0.1, 91.0)          # A miring 20 derajat saat soal 2 mulai
    app.countdowns[0][1]()
    app.now[0] += 20.0
    imu_solved(app)
    assert app.ended                                     # FakeApp.end_test dipanggil
    app.aoi.snapshot_levels.return_value = {1: {"AOI1": 1.0, "AOI2": 5.0}, 5: {"AOI1": 2.0, "AOI2": 9.0}}
    real_append, calls = rf.append_research_row, []

    def append_to_tmp(row, n, keys):
        calls.append((row, n, keys))
        return real_append(row, n, keys, out_dir=str(tmp_path))

    with mock.patch.object(rf, "write_sequence", return_value=(0, 0)) as ws, \
            mock.patch.object(rf, "RESEARCH_DIR", str(tmp_path)), \
            mock.patch.object(rf, "append_research_row", append_to_tmp), \
            mock.patch.object(rf, "play_audio"):
        rf.ResearchFlowMixin._research_end_test(app)
    assert (tmp_path / "sessions.csv").exists()
    sid, imu_data, variants = ws.call_args.args
    assert variants == {1: "1b", 5: "5b"} and ws.call_args.kwargs["out_dir"] == str(tmp_path)
    row, n, keys = calls[0]
    assert n == 2 and keys == ("A", "B", "C", "D") and row["session_id"] == sid
    assert (row["name"], row["age"], row["s1_status"], row["s2_status"]) == ("Budi", 21, "selesai", "selesai")
    assert row["s2_reset_manual"] == 1 and row["reference_saves"] == 1
    assert row["s1_start_ang_A"] == 0.0 and row["s2_start_ang_A"] == 20.0
    assert row["s1_aoi2"] == 5.0 and row["s2_block_time"] == 9.0
    assert row["s1_flips"] == 2 and row["s2_flips"] == 0     # level tanpa langkah = 0
    assert app._research_data["results"][1]["status"] == SOLVED
    assert app.game_started is False
    app.et.stop.assert_called_once()

def test_gambar_layar_reset_semua_status(app):
    app._reset_canvas = mock.Mock()
    checks = {"A": ("ok", 2.0), "B": ("wrong_dir", 178.0), "C": ("offline", None), "D": ("no_ref", None)}
    rf.ResearchFlowMixin._draw_reset_screen(app, checks)
    texts = [c.kwargs.get("text") for c in app._reset_canvas.create_text.call_args_list]
    assert "✓" in texts and "✗ arah hadap salah" in texts and "✗ tidak online" in texts
    fills = [c.kwargs.get("fill") for c in app._reset_canvas.create_rectangle.call_args_list]
    assert fills.count(rf.RED_SIDE) == 4                 # satu strip merah per blok


def test_timer_hitung_mundur_dari_batas_waktu_soal(app):
    first, second = app.research.trials
    assert rf.ResearchFlowMixin._research_timer_value(app, 0.0) == first.limit_s     # sebelum soal 1
    app._research_begin_trial()
    assert app._research_timer_value(2.5) == first.limit_s - 2.5
    assert app._research_timer_value(first.limit_s + 3) == 0.0                     # tidak minus
    app.now[0] += 5.0
    imu_solved(app)                                                                # fase reset
    assert app._research_timer_value(0.0) == second.limit_s                        # soal berikutnya


def test_format_timer():
    from bdt.ui.game_layout import format_timer
    assert format_timer(90.0) == "01:30.00" and format_timer(29.99) == "00:29.99"
    assert format_timer(-1) == "00:00.00" and format_timer(61.5) == "01:01.50"


def test_waktu_selesai_dari_gerakan_terakhir_imu(app):
    app._research_begin_trial()
    app.now[0] += 12.05
    imu_solved(app, ago=0.05)                            # timer memeriksa tiap 50 ms
    assert app.recorded == [(1, 12.0)]
    app.aoi.end_level.assert_called_once_with(1, pytest.approx(1012.0))  # tatapan dipotong di waktu yang sama


def test_goal_setelah_batas_waktu_tetap_timeout(app):
    app._research_begin_trial()
    app.now[0] += 30.04
    imu_solved(app, ago=0.01)                            # tercapai di detik 30,03
    assert app.research.trials[0].status == TIMEOUT and app.recorded == [(1, 30.0)]
    app.aoi.end_level.assert_called_once_with(1, 1030.0)


def test_sensor_macet_mengunci_start_dan_simpan_acuan(app):
    app.game_started = False
    app.live["C"]["euler"] = (0.0, 0.0, 0.0)
    text, ok = app._research_status_text()
    assert not ok and "C: ✗ sensor macet" in text
    app.research.reference = None
    app._research_save_reference()
    assert app.research.reference is None
