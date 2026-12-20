"""Mode riset di jendela tes: panel status pra-tes, soal berbatas waktu, layar reset, akhir sesi.

Logika (urutan soal, batas waktu, cek initial pattern) ada di bdt.research.session; modul ini hanya
menyambungkannya ke GUI. Dipakai sebagai mixin TimeIn dan aktif bila RESEARCH_MODE=true.

Atribut/metode TimeIn yang dipakai: imu, aoi, et, side_panel, button_0, image_label, right_inner,
frame_width, timer_label, current_level_button, level_variants, start_task, run_start_countdown,
show_current_level_button, load_level_image, reset_timer, start_timer, stop_timer, _record_level,
retry_test, change_player, content_container, top_container, nick_name, gender_code, age_range_code.
Halaman hasil per soal (eye tracker, IMU) ada di bdt.ui.research_pages.
"""
import datetime
import time

import customtkinter

from bdt.audio import play_audio
from bdt.config import (COUNTDOWN_SECONDS, IMU_BLOCK_NAMES, IMU_EXPECTED_BLOCKS, LEVEL_ANSWERS,
                        NORMAL_PATTERN, RESEARCH_LEVELS, RESEARCH_MODE, RESEARCH_ORIENT_TOL_DEG,
                        RESEARCH_RESET_HOLD_S, RESEARCH_TIME_LIMITS)
from bdt.data.research_results import RESEARCH_DIR, append_research_row, make_research_row
from bdt.data.sequence_log import write_aoi_sequence, write_sequence
from bdt.research.summary import device_problems
from bdt.research.session import DONE, OK, RESET, STATUS_TEXT, TASK, ResearchSession

OK_COLOR = "#2e9d4f"
BAD_COLOR = "#d64545"
RED_SIDE = "#e02424"

# Initial pattern fisik: warna sisi samping yang menghadap atas / bawah layar (1 putih, 2 merah).
# A dan B: merah menghadap atas (jauh dari peserta); C dan D: merah menghadap bawah (ke peserta).
INITIAL_SIDES = {"A": (2, 1), "B": (2, 1), "C": (1, 2), "D": (1, 2)}
RESET_POLL_MS = 200
PANEL_WIDTH = 210           # lebar panel mode riset (tetap)
STATUS_LINES = 6            # baris status pra-tes: catatan, A, B, C, D, status START


class ResearchFlowMixin:
    research = None
    _aoi_paused = False         # True selama fase reset: tatapan tidak masuk AOI
    _panel_state = None         # status panel pra-tes terakhir yang ditampilkan

    # ------------------------------------------------------------ setup
    def _init_research(self):
        """Buat sesi riset dan panel status pra-tes (hanya bila RESEARCH_MODE=true)."""
        self.research = None
        self._aoi_paused = False
        self._reset_canvas = None
        self._reset_polling = False
        self._start_angles = {}         # level -> {blok: selisih arah thd acuan saat soal mulai}
        if not RESEARCH_MODE:
            return
        keys = tuple(IMU_BLOCK_NAMES[:IMU_EXPECTED_BLOCKS])
        self.research = ResearchSession(levels=RESEARCH_LEVELS, time_limits=RESEARCH_TIME_LIMITS,
                                        reset_hold_s=RESEARCH_RESET_HOLD_S,
                                        orient_tol_deg=RESEARCH_ORIENT_TOL_DEG, block_keys=keys)
        plan = ", ".join(f"{t.variant} ({t.limit_s:g} dtk)" for t in self.research.trials)
        print(f">>> MODE RISET: {plan} (selesai ditentukan IMU)")
        if len(keys) != 4:
            print(f">>> [Riset] PERINGATAN: IMU_EXPECTED_BLOCKS={len(keys)}, harus 4. Soal tidak akan bisa selesai.")
        self._build_research_panel(plan)
        self.button_0.configure(state="disabled")
        self.bind("<Control-r>", self._research_manual_reset)
        self.bind("<Control-R>", self._research_manual_reset)
        self.after(300, self._research_poll_pretest)

    def _build_research_panel(self, plan):
        # Ukuran tetap dan jumlah baris status tetap: teks yang berubah tiap polling tidak boleh
        # mengubah ukuran panel (panel yang membesar-mengecil membuat tampilan pra-tes bergetar).
        n_plan = len(self.research.trials)
        box = customtkinter.CTkFrame(self.side_panel, fg_color="gray20", corner_radius=6,
                                     width=PANEL_WIDTH, height=118 + 17 * (n_plan + STATUS_LINES))
        box.pack(anchor="e", pady=(6, 0))
        box.pack_propagate(False)
        customtkinter.CTkLabel(box, text="MODE RISET", font=("Helvetica", 14, "bold"),
                               text_color="#f0b429").pack(anchor="w", padx=6, pady=(4, 0))
        customtkinter.CTkLabel(box, text="Soal: " + plan.replace(", ", "\n          "),
                               justify="left", anchor="w", font=("Helvetica", 12)).pack(anchor="w", padx=6)
        self.button_ref = customtkinter.CTkButton(
            box, text="Simpan Initial Pattern", width=150, height=32,
            fg_color="gray30", hover_color="gray40", command=self._research_save_reference)
        self.button_ref.pack(anchor="w", padx=6, pady=6)
        self.research_label = customtkinter.CTkLabel(
            box, text="\n" * (STATUS_LINES - 1), justify="left", anchor="nw", font=("Helvetica", 12))
        self.research_label.pack(anchor="w", padx=6, pady=(0, 6), fill="x")
        self._panel_state = None        # (teks, warna, state START) terakhir yang ditampilkan

    def _live(self):
        return self.imu.live_blocks() if self.imu is not None else {}

    # ------------------------------------------------------------ pra-tes
    def _research_save_reference(self):
        if self.research is None or self.game_started:
            return
        if self.imu is None:
            self._research_hint = "IMU tidak aktif (ENABLE_IMU=false)"
            return
        problems = self.research.set_reference(time.time(), self._live())
        if problems:
            # satu baris saja; rincian per blok sudah tampil di baris status
            self._research_hint = f"Gagal simpan ({len(problems)} blok belum siap)"
            print(">>> [Riset] Initial pattern ditolak: " + "; ".join(problems))
        else:
            self._research_hint = "Acuan tersimpan " + time.strftime("%H:%M:%S")
            print(">>> [Riset] Initial pattern disimpan: " + ", ".join(
                f"{k} sisi {v['face']} euler {v['euler']}" for k, v in self.research.reference.items()))

    def _research_poll_pretest(self):
        """Tiap 0,3 dtk sebelum tes: status tiap blok terhadap acuan, kunci/buka tombol START."""
        if self.research is None or self.game_started or not self.winfo_exists():
            return
        text, ok = self._research_status_text()
        state = (text, OK_COLOR if ok else "gray80", "normal" if ok else "disabled")
        if state != self._panel_state:  # configure hanya bila ada yang berubah (hindari redraw terus)
            self._panel_state = state
            self.research_label.configure(text=state[0], text_color=state[1])
            self.button_0.configure(state=state[2])
        self.after(300, self._research_poll_pretest)

    def _research_status_text(self):
        """(teks STATUS_LINES baris, boleh START). Baris: catatan, A..D, status START."""
        hint = getattr(self, "_research_hint", "")
        if self.imu is None:
            lines, ok = ["IMU tidak aktif", "Set ENABLE_IMU=true,", "mode riset butuh IMU."], False
        else:
            live = self._live()
            ok = self.research.can_start(live)
            if self.research.reference is None:
                lines = [hint or "Belum ada acuan.", "Susun blok sesuai initial",
                         "pattern, lalu tekan", "Simpan Initial Pattern."]
            else:
                lines = [hint]
                for k, (st, ang) in self.research.checks(live).items():
                    if st == OK:
                        lines.append(f"{k}: ✓")
                    elif st == "wrong_dir":     # sudut dibulatkan 10 derajat: teks tidak berubah tiap baca
                        lines.append(f"{k}: ✗ arah salah (~{int(round(ang / 10.0)) * 10}°)")
                    else:
                        lines.append(f"{k}: ✗ {STATUS_TEXT[st]}")
            lines = lines[:STATUS_LINES - 1]
            lines += [""] * (STATUS_LINES - 1 - len(lines))
            lines.append("Siap: START aktif" if ok else "START terkunci")
        lines = (lines + [""] * STATUS_LINES)[:STATUS_LINES]
        return "\n".join(lines), ok

    # ------------------------------------------------------------ soal
    def _research_timer_value(self, elapsed):
        """Mode riset: timer menghitung mundur dari batas waktu soal aktif (atau soal berikutnya
        saat reset / sebelum soal pertama). Tidak pernah di bawah nol."""
        r = self.research
        t = r.trial if r.phase == TASK else r.next_trial
        return max(0.0, t.limit_s - elapsed) if t is not None else 0.0

    def _research_begin_trial(self):
        """Mulai soal berikutnya (dipanggil setelah hitung mundur)."""
        now = time.time()
        checks = self.research.checks(self._live())     # orientasi blok tepat saat soal mulai
        trial = self.research.begin_trial(now)
        level = trial.level
        self._start_angles[level] = {k: ang for k, (_st, ang) in checks.items()}
        self._hide_reset_screen()
        self.current_question = level
        self.task_flag[level] = True
        self.current_variant = trial.variant
        self.level_variants[level] = trial.variant
        self._aoi_paused = False
        self.aoi.set_level(level, now)              # detik 0 yang sama untuk log tatapan dan IMU
        if self.imu:
            self.imu.set_level(level, now=now)      # fase "soal"
        self.load_level_image(trial.variant)
        self.current_level_button.configure(
            text=f"Soal {trial.index + 1} dari {len(self.research.trials)}")
        self.start_task = now
        self.reset_timer()
        self.start_timer()
        print(f">>> [Riset] Soal {trial.index + 1}: {trial.variant}, batas {trial.limit_s:g} dtk")

    def _research_tick(self):
        """Dipanggil dari update_timer: cek jawaban lewat IMU, lalu batas waktu soal aktif."""
        r = self.research
        if r.phase != TASK:
            return
        active = r.trial
        t = self.imu.solved_at(LEVEL_ANSWERS[active.variant]) if self.imu else None
        if t is not None and t - active.t_start <= active.limit_s:
            trial = r.solve(t)              # waktu selesai = gerakan terakhir di log IMU
        else:
            trial = r.tick(time.time())
        if trial is not None:
            self._research_after_trial(trial)

    def _research_after_trial(self, trial):
        self.stop_timer()
        self.aoi.end_level(trial.level, min(trial.t_end, trial.t_start + trial.limit_s))
        self._record_level(trial.level, trial.time_s)
        print(f">>> [Riset] Soal {trial.index + 1} ({trial.variant}): {trial.status}, {trial.time_s} dtk")
        if self.research.phase == DONE:
            self.end_test()
        else:
            self._enter_reset()

    # ------------------------------------------------------------ reset antar soal
    def _enter_reset(self):
        nxt = self.research.next_trial
        self._aoi_paused = True                     # tatapan selama reset tidak dihitung
        self.aoi.set_level(0)
        if self.imu:
            self.imu.set_level(nxt.level, phase=RESET)  # gerakan reset dicatat terpisah
        self.reset_timer()
        self.image_label.grid_remove()              # gambar soal disembunyikan
        self._show_reset_screen()
        self._reset_polling = True
        self._research_poll_reset()

    def _research_poll_reset(self):
        if not self._reset_polling or self.research is None or not self.winfo_exists():
            return
        live = self._live()
        passed = self.research.update_reset(time.time(), live)
        self._draw_reset_screen(self.research.checks(live))
        if passed:
            self._reset_done()
        else:
            self.after(RESET_POLL_MS, self._research_poll_reset)

    def _research_manual_reset(self, event=None):
        """Tombol cadangan operator (Ctrl+R): lanjutkan reset tanpa menunggu pola."""
        if self.research is None or self.research.phase != RESET:
            return
        if self.research.manual_reset(time.time()):
            print(">>> [Riset] Reset dilanjutkan manual oleh operator (Ctrl+R)")
            self._reset_done()

    def _reset_done(self):
        if not self._reset_polling:
            return
        self._reset_polling = False
        nxt = self.research.next_trial
        self.run_start_countdown(COUNTDOWN_SECONDS, caption=f"Soal {nxt.index + 1} dimulai dalam",
                                 on_done=self._research_begin_trial)

    def _show_reset_screen(self):
        size = self.frame_width
        if self._reset_canvas is None:
            self._reset_canvas = customtkinter.CTkCanvas(
                self.right_inner, width=size, height=size, bg="white", highlightthickness=0)
        self._reset_canvas.grid(row=1, column=0)
        self.current_level_button.configure(text="Kembalikan balok ke posisi awal")

    def _hide_reset_screen(self):
        if self._reset_canvas is not None:
            self._reset_canvas.grid_remove()
        self.image_label.grid()

    def _draw_reset_screen(self, checks):
        """Gambar initial pattern (2x2, warna sisi samping) dengan status tiap blok."""
        c, S = self._reset_canvas, self.frame_width
        c.delete("all")
        cell, gap = int(S * 0.34), int(S * 0.12)
        strip = max(int(cell * 0.09), 6)
        x0 = (S - 2 * cell - gap) // 2
        y0 = int(S * 0.08)
        positions = {"A": (0, 0), "B": (1, 0), "C": (0, 1), "D": (1, 1)}
        for key, (col, row) in positions.items():
            x = x0 + col * (cell + gap)
            y = y0 + row * (cell + gap + int(S * 0.04))
            st, _ang = checks.get(key, ("no_ref", None))
            good = st == OK
            c.create_rectangle(x, y, x + cell, y + cell, fill="white", outline="black", width=3)
            top, bottom = INITIAL_SIDES.get(key, (1, 1))
            for side, (ya, yb) in ((top, (y - strip - 4, y - 4)), (bottom, (y + cell + 4, y + cell + strip + 4))):
                c.create_rectangle(x, ya, x + cell, yb, outline="black", width=1,
                                   fill=RED_SIDE if side == 2 else "white")
            c.create_text(x + cell // 2, y + cell * 0.38, text=key, fill="black",
                          font=("Helvetica", int(cell * 0.28), "bold"))
            c.create_text(x + cell // 2, y + cell * 0.72, fill=OK_COLOR if good else BAD_COLOR,
                          text="✓" if good else "✗ " + STATUS_TEXT[st], width=cell - 10,
                          font=("Helvetica", int(cell * (0.2 if good else 0.09)), "bold"))
        c.create_text(S // 2, S - int(S * 0.03), fill="gray40",
                      text="Atas putih semua. Strip merah = sisi samping yang merah menghadap ke situ.",
                      font=("Helvetica", max(int(S * 0.022), 10)))

    # ------------------------------------------------------------ akhir sesi
    def _research_end_test(self):
        """Pengganti end_test di mode riset: simpan log urutan IMU dan tampilkan ringkasan."""
        self._reset_polling = False
        self.current_question = 9
        self.stop_timer()
        imu_data = self.imu.finish() if self.imu else None
        self.aoi.set_level(0)
        aoi_levels = self.aoi.snapshot_levels()
        aoi_visits = self.aoi.snapshot_visits()
        self.et.stop()
        self.game_started = False
        self.gaze_dot.delete("gaze")
        self.gaze_dot.place_forget()
        play_audio("AUDIO/selesai.wav")

        session_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        results = self.research.results()
        print(f">>> [Riset] Sesi {session_id} selesai: " + "; ".join(
            f"{r['variant']} {r['status']} {r['time_s']} dtk" for r in results))
        # Data riset terpisah dari mode biasa: data/research/{sessions,imu_events,imu_patterns}.csv
        try:
            row = make_research_row(
                session_id=session_id, name=self.nick_name, age=int(self.age_range_code),
                gender=self.gender_code, normal_pattern=NORMAL_PATTERN, results=results,
                settings={"levels": self.research.levels, "time_limits": self.research.time_limits,
                          "reset_hold_s": self.research.reset_hold_s,
                          "orient_tol_deg": self.research.orient_tol_deg},
                imu=imu_data, aoi_levels=aoi_levels, reference_log=self.research.reference_log,
                start_angles=self._start_angles, block_keys=self.research.block_keys)
            path = append_research_row(row, len(results), self.research.block_keys)
            print(f">>> [Riset] Hasil sesi disimpan: {path}")
        except Exception as e:
            print(f">>> [Riset] Gagal menyimpan hasil sesi riset: {e}")
        if imu_data is not None:
            try:
                variants = {r["level"]: r["variant"] for r in results}
                n_ev, n_pat = write_sequence(session_id, imu_data, variants, out_dir=RESEARCH_DIR)
                print(f">>> [Riset] Log urutan IMU: {n_ev} langkah, {n_pat} pola ({RESEARCH_DIR})")
            except Exception as e:
                print(f">>> [Riset] Gagal menyimpan log urutan IMU: {e}")
        uncal = (imu_data or {}).get("uncalibrated") or []
        if aoi_visits:
            try:
                variants = {r["level"]: r["variant"] for r in results}
                n_aoi = write_aoi_sequence(session_id, aoi_visits, variants, out_dir=RESEARCH_DIR)
                print(f">>> [Riset] Log urutan AOI: {n_aoi} kunjungan ({RESEARCH_DIR})")
            except Exception as e:
                print(f">>> [Riset] Gagal menyimpan log urutan AOI: {e}")
        if uncal:
            print(f">>> [Riset] PERINGATAN: sisi diagonal belum dikalibrasi dipakai: {', '.join(uncal)}")
        self._research_data = {"session_id": session_id, "results": results, "imu": imu_data,
                               "uncalibrated": uncal, "device_problems": device_problems(imu_data),
                               "aoi_levels": aoi_levels, "reference": self.research.reference_log}
        self.after(1500, lambda: self._show_research_end(session_id, results))

    def _show_research_end(self, session_id, results):
        self.content_container.grid_remove()
        pf = customtkinter.CTkFrame(self.top_container)
        pf.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.post_frame = pf
        customtkinter.CTkLabel(pf, text="Tes selesai. Terima kasih!",
                               font=("Helvetica", 40, "bold")).pack(pady=(60, 20))
        lines = [f"Peserta: {self.nick_name}   ·   Sesi: {session_id}", ""]
        for r in results:
            reset = ""
            if r["reset_before_s"] is not None:
                reset = f"   (reset {r['reset_before_s']} dtk{', manual' if r['reset_manual'] else ''})"
            lines.append(f"Soal {r['index'] + 1}  {r['variant']}:  {r['status'] or '-'}  "
                         f"{r['time_s'] if r['time_s'] is not None else '-'} dtk{reset}")
        customtkinter.CTkLabel(pf, text="\n".join(lines), justify="left",
                               font=("Helvetica", 20)).pack(pady=10)
        uncal = (getattr(self, "_research_data", None) or {}).get("uncalibrated") or []
        if uncal:
            customtkinter.CTkLabel(
                pf, text=("PERINGATAN: sisi diagonal belum dikalibrasi sempat dipakai (state 0): "
                          + ", ".join(uncal) + "\nSesi ini ditandai di kolom diag_uncalibrated. "
                          "Kalibrasi kedua sisi diagonal tiap blok sebelum sesi berikutnya."),
                text_color=BAD_COLOR, justify="left", font=("Helvetica", 16, "bold")).pack(pady=(0, 10))
        problems = (getattr(self, "_research_data", None) or {}).get("device_problems") or []
        if problems:
            customtkinter.CTkLabel(
                pf, text="PERINGATAN: " + "; ".join(problems) + ".\nHasil soal bisa tidak sah, misalnya timeout "
                         "walaupun jawaban benar. Periksa blok lalu pertimbangkan mengulang sesi.",
                text_color=BAD_COLOR, justify="left", font=("Helvetica", 16, "bold")).pack(pady=(0, 10))
        self._research_pages = None                 # halaman hasil dibuat ulang untuk sesi ini
        pages = customtkinter.CTkFrame(pf, fg_color="transparent")
        pages.pack(pady=(20, 0))
        customtkinter.CTkButton(pages, text="Hasil Eye Tracker →", font=("Helvetica", 20), width=240,
                                command=lambda: self._open_research_page("eye")).pack(side="left", padx=10)
        customtkinter.CTkButton(pages, text="Hasil IMU →", font=("Helvetica", 20), width=240,
                                command=lambda: self._open_research_page("imu")).pack(side="left", padx=10)
        row = customtkinter.CTkFrame(pf, fg_color="transparent")
        row.pack(pady=30)
        customtkinter.CTkButton(row, text="Ulangi (peserta sama)", font=("Helvetica", 20),
                                command=self.retry_test).pack(side="left", padx=10)
        customtkinter.CTkButton(row, text="Peserta baru", font=("Helvetica", 20),
                                command=self.change_player).pack(side="left", padx=10)
