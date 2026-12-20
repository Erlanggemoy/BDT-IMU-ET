#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Import

import cv2                                                                        
import random
import time
import traceback
from bdt.config import (
    ENABLE_IMU, IMU_PORT, IMU_EXPECTED_BLOCKS, IMU_BLOCK_NAMES,
    YOLO_SKIP_FRAMES, MEDIAPIPE_SKIP_FRAMES, DEBUG_MODE,
    MAX_LEVEL, LEVEL_COUNT, COUNTDOWN_SECONDS, CUSTOM_LEVELS, LEVEL_PATHS, RESEARCH_MODE,
)  # config memuat .env: harus diimpor sebelum modul lain yang membaca env (mis. audio)
from bdt.data.scoring import estimate_cognitive_age
from bdt.data.session_summary import summarize_scores, print_summary
from bdt.sensors.eyetracker_module import EyeTrackerHandler
from bdt.sensors.aoi import AoiTracker, build_rects
from bdt.vision.rotation_tracker import BlockRotationTracker
from bdt.vision.workers import YOLODetectionThread
from bdt.sensors.imu_receiver import ImuReceiverThread
from bdt.data.export_xlsx import export_xlsx
from bdt.data.sql_export import write_participant_sql
from bdt.ui.result_pages import ResultPagesMixin
from bdt.vision.camera_pipeline import CameraPipelineMixin, mp_hands
from bdt.ui.game_layout import GameLayoutMixin, add_block_grid, format_timer
from bdt.ui.research_flow import ResearchFlowMixin
from bdt.ui.research_pages import ResearchPagesMixin
from bdt.data.results import append_session, make_session_row
from bdt.data.sequence_log import write_sequence

from bdt.logging_setup import install_exception_hooks, log_exception
install_exception_hooks()  

from bdt.audio import play_audio 

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Learning

import torch
from bdt.vision.model_loader import load_models

model_yolo, _device, USE_BANTAL_MODEL = load_models()



#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Database Sync

from bdt.data.db_sync import start_sql_executor
sql_executor_thread = start_sql_executor()

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Setup GUI Input 

import customtkinter
from PIL import Image
import cv2

customtkinter.set_appearance_mode("System")         # Modes: "System" (standard), "Dark", "Light"
customtkinter.set_default_color_theme("dark-blue")  # Themes: "blue" (standard), "green", "dark-blue"

from bdt.ui.player_input import ask_player

# Data pemain dari form input (dipakai TimeIn)
try:
    player = ask_player()
except Exception:
    print(">>> Failed while running input window. Full traceback:")
    traceback.print_exc()
    raise SystemExit(1)
if player is None:
    print(">>> Form input ditutup tanpa SUBMIT. Keluar.")
    raise SystemExit(0)
nick_name, age_range_code, gender_code = player




#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Setup GUI Video

import platform
if platform.system() == 'Windows':
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
else:  # Linux/Mac
    cap = cv2.VideoCapture(0)  # atau cv2.CAP_V4L2

cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)      #1280   640
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)     #720    480

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Camera & Detection Settings

from bdt.vision.camera_settings import camera_settings

print(">>> Start Test ...")

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Dialogs

from bdt.ui.dialogs import CameraSettingsDialog, DetectionCheckDialog, OK_COLOR, BAD_COLOR, WARN_COLOR

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Rotation Counter


class TimeIn(ResearchFlowMixin, ResearchPagesMixin, GameLayoutMixin, CameraPipelineMixin, ResultPagesMixin, customtkinter.CTk):

    def report_callback_exception(self, exc, val, tb):
        """Capture tkinter callback exceptions with full traceback."""
        log_exception("Tk callback exception (TimeIn)", exc, val, tb)

    def __init__(self):

        super().__init__()
        self.title("Block Design Test")
        self.nick_name = nick_name              # pemain dari form input (dipakai layout dan hasil)
        self.gender_code = gender_code
        self.age_range_code = age_range_code

        self._build_containers()
        self._build_design_section()
        self._build_camera_section()
        self._build_controls()
        self._init_session_state()
        self._init_detection()
        self._init_eye_tracking()
        self._init_imu()
        self._init_research()       # mode riset (RESEARCH_MODE): no-op bila mati

        self.after(16, self._poll_gaze)
        self.after(100, self._refresh_aoi_rects)
        self.game_started = False
        self.preload_level_images()
        self.after(200, self.streaming)

    def _init_session_state(self):
        """Data sesi: waktu per level, pemain, status halaman hasil, tombol Enter."""

        self.timer_task_all = []

        self.level_times = {n: 0 for n in range(1, LEVEL_COUNT + 1)}
        self.task_flag   = {n: True for n in range(1, LEVEL_COUNT + 1)}

        self.current_question = 1

        self.cognitive_age_list = []


        self.retry_button = None
        self.leaderboard_page = None
        self.skipped_levels = []    # level yang dilewati (Enter), untuk kolom "Level dilewati" di Excel
        self.level_variants = {}    # level -> varian soal yang tampil (untuk log urutan IMU)
        self._last_n_levels = None  # jumlah level sesi terakhir (default pilihan di leaderboard)
        self.exit_action = None     # "retry" / "change_player": dibaca loop utama setelah jendela ditutup


        # Set the maximum level from environment variable
        self.max_level = MAX_LEVEL
        
        # Enter = lewati level (tidak ada skip di mode riset)
        if not RESEARCH_MODE:
            self.bind('<Return>', self.skip_current_level)
                # Esc = keluar dari full screen (operator); Ctrl+F = bolak-balik full screen
        # (F11 tidak dipakai: di banyak laptop F11 tanpa Fn = proyeksi/cast Windows)
        self.bind('<Escape>', lambda e: self.attributes('-fullscreen', False))
        self.bind('<Control-f>', lambda e: self.attributes('-fullscreen', not self.attributes('-fullscreen')))
        self.bind('<Control-F>', lambda e: self.attributes('-fullscreen', not self.attributes('-fullscreen')))

    def _init_detection(self):
        """Thread YOLO, tracker rotasi, MediaPipe Hands, FPS, cache gambar level."""
        self.cap = cap      # kamera dibuka sekali di level modul, dipakai ulang saat Retry
        # Initialize YOLO detection thread
        self.yolo_thread = YOLODetectionThread(model_yolo, USE_BANTAL_MODEL)
        self.yolo_thread.start()
        self.latest_detections = []
        self.hand_points = []   # landmark tangan (px) dari MediaPipe, frame terakhir
        self.cam_dialog = None
        self.cam_preview_frame = None   # frame terakhir (dengan overlay) untuk preview dialog
        self.cam_stats = (0, 0)         # (balok terdeteksi, sisi terbaca)
        self.cam_blocks = []            # observasi balok frame terakhir untuk dialog check
        self.check_dialog = None
        self.check_tracker = None       # tracker terpisah untuk tes flip/rotasi sebelum START
        self.rotation_tracker = BlockRotationTracker(
            stable_frames=camera_settings["stable_frames"], lift_area_ratio=camera_settings["lift_ratio"])
        self.frame_count = 0
        self.yolo_skip_frames = YOLO_SKIP_FRAMES
        
        # Initialize MediaPipe Hands once (not every frame)
        self.mp_hands_detector = None
        if mp_hands is not None:
            try:
                self.mp_hands_detector = mp_hands.Hands(
                    min_detection_confidence=0.5,
                    min_tracking_confidence=0.5,
                    max_num_hands=2
                )
            except Exception as e:
                print(f">>> Failed to initialize MediaPipe Hands: {e}. Hand landmark detection disabled.")
        
        # FPS monitoring
        self.fps_counter = 0
        self.fps_start_time = time.time()
        self.current_fps = 0
        
        # Skip MediaPipe on same frames as YOLO for better performance
        self.mediapipe_skip_frames = MEDIAPIPE_SKIP_FRAMES
        
        # Debug mode
        self.debug_mode = DEBUG_MODE
        
        # Cache for level images
        self.cached_level_images = {}

    def _init_eye_tracking(self):
        """Eye tracker, titik tatapan di layar, dan AOI."""
        self.et = EyeTrackerHandler(
            on_gaze=self._on_gaze_update,
            on_status_change=None       # status sudah dicetak oleh EyeTrackerHandler sendiri
        )
        self.et.connect()

        self._gaze_dot_size = 30
        self.gaze_dot = customtkinter.CTkCanvas(
            self, width=self._gaze_dot_size, height=self._gaze_dot_size,
            highlightthickness=0, bg="#000001"  # warna unik, dipakai sbg transparent key
        )
        # TIDAK perlu .place() atau .lift()/.lower() di sini saat ini
        self._latest_gaze = None
        self._screen_w = self.winfo_screenwidth()
        self._screen_h = self.winfo_screenheight()
        self.aoi = AoiTracker(self._screen_w, self._screen_h)

    def _init_imu(self):
        """Penerima IMU (bila ENABLE_IMU) beserta widget statusnya."""
        # IMU (Arduino Nano 33 IoT): hitungan flip/rotasi per level.
        # Di mode biasa status hanya pemberitahuan; di mode riset START menunggu initial pattern.
        self.imu = None
        self.button_imu = None
        self.imu_label = None
        self.imu_page = None
        self._imu_hint = ""
        if ENABLE_IMU:
            self.imu = ImuReceiverThread(port=IMU_PORT, expected_blocks=IMU_EXPECTED_BLOCKS,
                                         block_names=IMU_BLOCK_NAMES)
            self.imu.start()
            self._build_imu_widgets()
            self.after(500, self._poll_imu)

    # ---------------------------------------------------------------- IMU
    def _build_imu_widgets(self):
        """Tombol kalibrasi dan indikator status IMU (hanya tampil sebelum tes dimulai)."""
        self.button_imu = customtkinter.CTkButton(
            self.side_panel, text="Calibrate IMU", width=140, height=32,
            fg_color="gray30", hover_color="gray40", command=self.calibrate_imu
        )
        self.button_imu.pack(anchor="e", pady=(0, 6))
        self.imu_label = customtkinter.CTkLabel(
            self.side_panel, text="IMU: menunggu paket...", wraplength=170, justify="left",
            fg_color="gray20", corner_radius=6, text_color="gray70", font=("Helvetica", 12)
        )
        self.imu_label.pack(anchor="e", ipadx=6, ipady=2)

    def calibrate_imu(self):
        if self.imu is None or self.game_started:
            return
        sent = self.imu.calibrate()
        self._imu_hint = ("Kalibrasi dikirim ke " + ", ".join(sent)) if sent else "Tidak ada blok ber-ID yang terdeteksi"
        self.after(5000, lambda: setattr(self, "_imu_hint", ""))

    def _imu_status_text(self, st):
        if self.imu.error:
            return f"IMU: gagal membuka port {IMU_PORT}\n(bdt_receiver.py masih berjalan?)", BAD_COLOR
        if st["known"] == 0:
            text, color = "IMU: belum ada paket masuk", BAD_COLOR
        else:
            text = f"IMU: {st['online']}/{st['expected']} blok online"
            if st["online"] >= st["expected"] and st["ready"] >= st["expected"]:
                color = OK_COLOR
            elif st["online"] > 0:
                color = WARN_COLOR
            else:
                color = BAD_COLOR
            if st["online_keys"]:
                text += "\nAktif: " + ", ".join(st["online_keys"])
            if st["no_face_keys"]:
                text += "\nSisi belum terbaca: " + ", ".join(st["no_face_keys"])
        if st["inactive_keys"]:
            text += "\nTidak aktif: " + ", ".join(st["inactive_keys"])
        if st["cal_result"]:
            text += "\nKalibrasi: " + " ".join(
                f"{k}:{'OK' if r == 0 else 'GAGAL'}" for k, r in sorted(st["cal_result"].items()))
        if self._imu_hint:
            text += "\n" + self._imu_hint
        return text, color

    def _poll_imu(self):
        """Dipanggil tiap 0,5 detik: perbarui indikator (pra-tes) dan cetak kejadian IMU ke terminal."""
        if self.imu is None:
            return
        st = self.imu.poll()
        for line in self.imu.drain_notices():
            print(f"[IMU] {line}")
        if not self.game_started and self.imu_label is not None:
            shown = self._imu_status_text(st)
            if shown != getattr(self, "_imu_label_shown", None):    # redraw hanya bila berubah
                self._imu_label_shown = shown
                self.imu_label.configure(text=shown[0], text_color=shown[1])
        self.after(500, self._poll_imu)

    def preload_level_images(self):
        """Preload and cache all level images to avoid I/O lag during gameplay"""
        print(">>> Preloading level images...")
        for variant, path in LEVEL_PATHS.items():
            try:
                img = Image.open(path)
                # Cache resized version for display
                self.cached_level_images[variant] = add_block_grid(img.resize((self.frame_width, self.frame_height), Image.Resampling.LANCZOS))
            except Exception as e:
                print(f"Error loading {variant}: {e}")
        print(f">>> Cached {len(self.cached_level_images)} level images")
    
    def get_cached_level_image(self, variant):
        """Get cached level image or load if not cached"""
        if variant in self.cached_level_images:
            return self.cached_level_images[variant]
        else:
            # Fallback: load on demand
            try:
                img = Image.open(LEVEL_PATHS[variant])
                return add_block_grid(img.resize((self.frame_width, self.frame_height), Image.Resampling.LANCZOS))
            except Exception as e:
                print(f"Error loading {variant}: {e}")
                return None

    def end_test(self):
        if self.research is not None:
            self._research_end_test()
            return
        self.current_question = 9
        self.reset_timer()
        self.stop_timer()
        self.current_level_button.place_forget()
        imu_data = self.imu.finish() if self.imu else None
        total_gaze_duration = self.et.gaze_duration_seconds
        aoi = self.aoi.snapshot()
        aoi_levels = self.aoi.snapshot_levels()
        self.aoi.set_level(0)
        self.et.stop()
        self.game_started = False
        self.gaze_dot.delete("gaze")
        self.gaze_dot.place_forget()
        scores = summarize_scores(self.timer_task_all, self.cognitive_age_list, self.age_range_code)
        self.timer_task_avg = scores["avg_text"]
        print_summary(self.nick_name, self.gender_code, scores, self.rotation_tracker, imu_data)

        play_audio("AUDIO/selesai.wav")

        # File SQL untuk dikirim ke PostgreSQL oleh db_sync
        try:
            sql_file = write_participant_sql(
                name=self.nick_name, real_age=scores["age_real"], gender=self.gender_code,
                estimated_age=int(scores["age_cog"]), fitness=scores["fitness"],
                avg_time_all=scores["avg"], level_times=self.timer_task_all)
            print(f">>> SQL file generated: {sql_file}")
            print(">>> Cronjob will execute this file automatically")
        except Exception as e:
            print(">>> Error generating SQL file:")
            print(f"Error: {e}")

        data = {
            "name": self.nick_name,
            "total_time": scores["total_time"],
            "gaze": total_gaze_duration,
            "aoi": aoi,
            "levels": list(self.timer_task_all),
            "avg": scores["avg"],
            "age_real": scores["age_real"],
            "age_cog": scores["age_cog"],
            "fitness": scores["fitness"],
            "imu": imu_data,
            "aoi_levels": aoi_levels,
            "skipped": list(self.skipped_levels),
        }
        self._last_n_levels = len(self.timer_task_all)
        try:
            row = make_session_row(data, self.gender_code)
            append_session(row)
        except Exception as e:
            print(f">>> Gagal menyimpan hasil sesi (data/sessions.csv): {e}")
        else:
            if imu_data is not None:
                try:
                    n_ev, n_pat = write_sequence(row["session_id"], imu_data, self.level_variants)
                    print(f">>> Log urutan IMU: {n_ev} langkah, {n_pat} pola (data/imu_events.csv, imu_patterns.csv)")
                except Exception as e:
                    print(f">>> Gagal menyimpan log urutan IMU: {e}")
            try:
                export_xlsx()
            except Exception as e:
                print(f">>> Gagal membuat file Excel: {e}")
        # jeda 1,5 dtk (audio "selesai" terdengar, GUI tetap hidup), lalu transisi
        self.after(1500, lambda: self._transition_to_post(data))

    def _play_praise(self, seconds):
        t = int(seconds)
        for limit, name in ((10, "menakjubkan"), (15, "hebat_sekali"), (20, "mantap"),
                            (25, "kerja_bagus"), (30, "ayo_semangat")):
            if t < limit:
                play_audio(f"AUDIO/{name}.wav")
                return
        play_audio("AUDIO/jangan_menyerah.wav")

    def _record_level(self, level, seconds):
        self.level_times[level] = seconds
        self.timer_task_all.append(seconds)
        self.cognitive_age_list.append(estimate_cognitive_age(seconds))
        self.task_flag[level] = False

    def _start_level(self, level):
        self.current_question = level
        now = time.time()                   # detik 0 yang sama untuk log tatapan dan IMU
        self.aoi.set_level(level, now)
        if self.imu:
            self.imu.set_level(level, now=now)
        variant = self.get_random_variant(level)
        self.current_variant = variant
        self.level_variants[level] = variant
        self.load_level_image(variant)
        self.current_level_button.place_forget()
        self.show_current_level_button(level)
        self.start_task = time.time()
        self.reset_timer()
        self.start_timer()

    def _on_level_solved(self, level):
        if self.research is not None:
            return          # mode riset: selesai ditentukan IMU (_research_tick), bukan kamera
        if not self.task_flag[level]:
            return
        seconds = round(time.time() - self.start_task, 2)   # timer_return selalu 0
        self._record_level(level, seconds)
        print(f"TASK {level} COMPLETED in {seconds} seconds")
        self._play_praise(seconds)
        if level >= min(self.max_level, LEVEL_COUNT):
            self.end_test()
        else:
            play_audio(f"AUDIO/lanjut_lvl{level + 1}.wav")
            self._start_level(level + 1)

    def _on_level_skipped(self, level, elapsed):
        self._record_level(level, elapsed)
        self.skipped_levels.append(level)
        print(f"TASK {level} SKIPPED after {elapsed} seconds")
        self._play_praise(elapsed)
        if self.max_level != level:
            play_audio(f"AUDIO/lanjut_lvl{level + 1}.wav")
        self.current_question = level + 1
    
    def skip_current_level(self, event=None):
        """Skip the current level when Enter key is pressed"""
        if self.research is not None:
            return
        if not hasattr(self, 'current_question') or not hasattr(self, 'timer_running') or not self.timer_running:
            return

        level = self.current_question
        if level < 1 or level > LEVEL_COUNT:
            return

        time_elapsed = round(time.time() - self.start_task, 2)
        print(f"Skipping level {level} after {time_elapsed} seconds")

        self._on_level_skipped(level, time_elapsed)

        # Lanjut ke level berikutnya atau akhiri tes
        if self.current_question <= min(self.max_level, LEVEL_COUNT):
            self._start_level(self.current_question)
        else:
            self.end_test()
        
    
    def get_random_variant(self, level):
        """Get a variant for the specified level, using custom levels if available."""
        # If we have a custom level defined, use it
        if level in CUSTOM_LEVELS:
            return CUSTOM_LEVELS[level]
            
        # Otherwise, choose a random variant (a-d)
        variants = ['a', 'b', 'c', 'd']
        return f"{level}{random.choice(variants)}"

    def open_detection_check(self):
        if self.game_started:
            return
        if self.check_dialog is not None and self.check_dialog.winfo_exists():
            self.check_dialog.lift()
            return
        self.check_tracker = BlockRotationTracker(
            stable_frames=camera_settings["stable_frames"], lift_area_ratio=camera_settings["lift_ratio"])
        self.check_dialog = DetectionCheckDialog(self)

    def open_camera_settings(self):
        if self.game_started:
            return
        if self.cam_dialog is not None and self.cam_dialog.winfo_exists():
            self.cam_dialog.lift()
            return
        self.cam_dialog = CameraSettingsDialog(self)

    def run_start_countdown(self, seconds, caption="Permainan akan dimulai dalam", on_done=None):
        """Hitung mundur di tengah layar: 3, 2, 1, Mulai! Memakai after() sehingga streaming kamera tetap berjalan.

        on_done dipanggil setelah selesai (default: _begin_test, awal tes)."""
        on_done = on_done or self._begin_test
        box = customtkinter.CTkFrame(self, width=620, height=340, corner_radius=20)
        box.pack_propagate(False)
        caption = customtkinter.CTkLabel(box, text=caption, font=("Helvetica", 28))
        caption.pack(pady=(40, 0))
        number = customtkinter.CTkLabel(box, text="", font=("Helvetica", 150, "bold"))
        number.pack(expand=True)
        box.place(relx=0.5, rely=0.5, anchor="center")
        box.lift()
        self.countdown_box = box

        def finish():
            try:
                box.destroy()
            except Exception:
                pass
            self.countdown_box = None
            on_done()

        def tick(n):
            if n > 0:
                number.configure(text=str(n))
                self.after(1000, lambda: tick(n - 1))
            else:
                caption.configure(text="")
                number.configure(text="Mulai!")
                self.after(700, finish)

        tick(int(seconds))

    def _widget_rect(self, w):
        x, y = w.winfo_rootx(), w.winfo_rooty()
        return (x, y, x + w.winfo_width(), y + w.winfo_height())

    def get_aoi_rects(self):
        return build_rects(self._screen_w, self._screen_h)

    def _refresh_aoi_rects(self):
        if self.game_started:
            self.aoi.set_rects(self.get_aoi_rects()) 
        self.after(100, self._refresh_aoi_rects)

    def _on_gaze_update(self, gaze):
        self._latest_gaze = gaze
        self.aoi.sync_clock(gaze["timestamp"], time.time())
        if not self.game_started or self._aoi_paused:     # _aoi_paused: fase reset mode riset
            return
        self.aoi.on_gaze(gaze["timestamp"], gaze["x"], gaze["y"])

    def _poll_gaze(self):
        # Dipanggil berulang dari main thread lewat self.after() --
        # di sinilah baru boleh menyentuh widget Tkinter.
        if self.game_started and self._latest_gaze is not None:
            self._draw_gaze_point(self._latest_gaze)
        self.after(16, self._poll_gaze)  # ~60x/detik

    def _draw_gaze_point(self, gaze):
        if not self.game_started:
            return
        
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        abs_x = int(gaze["x"] * screen_w)
        abs_y = int(gaze["y"] * screen_h)

        win_x = self.winfo_rootx()
        win_y = self.winfo_rooty()
        px = abs_x - win_x
        py = abs_y - win_y

        
        r = self._gaze_dot_size // 2
        self.gaze_dot.place(x=px - r, y=py - r)
        self.gaze_dot.delete("gaze")
        self.gaze_dot.create_oval(
            2, 2, self._gaze_dot_size - 2, self._gaze_dot_size - 2,
            fill="cyan", outline="black", width=1, tags="gaze"
        )

    def button_0_callback(self):
        if self.research is not None and not self.research.can_start(self._live()):
            return      # mode riset: START hanya bila initial pattern cocok
        # Hide the start button
        self.button_0.grid_remove()
        self.build_game_layout()
        if self.research is not None:
            self.reset_timer()          # timer menampilkan batas waktu soal pertama selama hitung mundur
        # Camera settings hanya untuk sebelum tes: sembunyikan tombol dan simpan/tutup dialog
        self.side_panel.place_forget()
        if self.check_dialog is not None:
            self.check_dialog.close()
        if self.cam_dialog is not None:
            self.cam_dialog.close()
        # Show the current level button in the same position
        self.show_current_level_button(self.current_question)
        
        # Hitung mundur di layar (tidak memblokir kamera/GUI); tes dimulai setelah selesai
        self.run_start_countdown(COUNTDOWN_SECONDS)

    def _begin_test(self):
        """Dipanggil setelah hitung mundur selesai: tes benar-benar dimulai."""
        self.aoi.reset()
        now = time.time()                   # detik 0 yang sama untuk log tatapan dan IMU
        self.aoi.set_level(self.current_question, now)
        r = self.get_aoi_rects()
        print(f">>> [AOI] layar {self._screen_w}x{self._screen_h}, gambar soal {self._widget_rect(self.image_label)}")
        print(">>> [AOI] " + " | ".join(f"{k} {x2 - x1}x{y2 - y1}" for k, (x1, y1, x2, y2) in r.items()))
        if self.imu:
            self.imu.reset_counts()
            if self.research is None:       # mode riset: level IMU diset di _research_begin_trial
                self.imu.set_level(self.current_question, now=now)
        self.game_started = True
        print("START")
        self.et.start()

        if self.research is not None:
            self._research_begin_trial()
            return

        # Load and resize the initial image
        variant = self.get_random_variant(self.current_question)
        self.current_variant = variant
        self.level_variants[self.current_question] = variant
        
        # Use helper method to load image with button mode support
        self.load_level_image(variant)
        
        self.start_task = time.time()

        # Reset and start the timer
        self.reset_timer()
        self.start_timer()

    def show_current_level_button(self, level):
        # overlay di atas AOI2: tidak ikut layout, jadi gambar soal tetap tepat di tengah AOI2
        self.current_level_button = customtkinter.CTkLabel(
            self.aoi2_frame, text="Level " + str(level),
            font=("Helvetica", 30, "bold"), text_color="black")
        self.current_level_button.place(relx=0.5, y=10, anchor="n")
        self.current_level_button.lift()
    
    def show_retry_button(self):
        self.retry_button = customtkinter.CTkButton(
            self.top_container,
            text="Retry Test",
            font=("Helvetica", 30),
            command=self.retry_test
        )
        
        # Position the retry button in the same place as the start button was
        self.retry_button.grid(row=1, column=0, columnspan=2, padx=20, pady=10, sticky="ew")

    def retry_test(self):
        """Ulangi tes dengan pemain yang sama: jendela ditutup, loop utama membuka Pre-game settings baru."""
        self.exit_action = "retry"
        self.destroy()

    def change_player(self):
        """Register / Masuk: tutup jendela, tampilkan form input pemain, lalu kembali ke Pre-game settings."""
        if self.game_started:
            return
        self.exit_action = "change_player"
        self.destroy()

    def update_timer(self):
        if self.timer_running:
            elapsed = time.time() - self.start_time
            if self.research is not None:       # mode riset: hitung mundur dari batas waktu soal
                elapsed = self._research_timer_value(elapsed)
            self.timer_label.configure(text=format_timer(elapsed))
            if self.research is not None:
                self._research_tick()           # cek IMU selesai / batas waktu (bisa menghentikan timer)
            self.after(50, self.update_timer)  # Reduced from 10ms to 50ms

    def start_timer(self):
        if not self.timer_running:
            self.start_time = time.time()
            self.timer_running = True
            self.update_timer()

    def stop_timer(self):
        self.timer_running = False

    def reset_timer(self):
        start = self._research_timer_value(0.0) if self.research is not None else 0.0
        self.timer_label.configure(text=format_timer(start))
        self.timer_running = False

    def load_level_image(self, variant):
        """Load level image"""
        # Load cached image
        cached_img = self.get_cached_level_image(variant)
        if cached_img:
            self.image = customtkinter.CTkImage(
                light_image=cached_img,
                size=(self.frame_width, self.frame_height)
            )
        
        self.image_label.configure(image=self.image)
    
    def cleanup(self):
        """Cleanup resources before closing"""
        print(">>> Cleaning up resources...")
        if hasattr(self, 'yolo_thread'):
            self.yolo_thread.stop()
        if getattr(self, 'imu', None) is not None:
            self.imu.stop()
        if hasattr(self, 'mp_hands_detector') and self.mp_hands_detector is not None:
            self.mp_hands_detector.close()
        if getattr(self, 'et', None) is not None:
            try:
                self.et.disconnect()    # lepas device dan API Tobii (tiap jendela punya koneksi sendiri)
            except Exception as e:
                print(f">>> Gagal memutus eye tracker: {e}")
            self.et = None
            print(">>> Eye tracker disconnected")
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    
    def destroy(self):
        """Override destroy to cleanup resources"""
        self.cleanup()
        super().destroy()



if __name__ == "__main__":
    try:
        action = "retry"
        while action in ("retry", "change_player"):
            if action == "change_player":
                player = ask_player()
                if player is not None:      # dibatalkan (tanpa SUBMIT) -> pemain sebelumnya tetap dipakai
                    nick_name, age_range_code, gender_code = player
            app = TimeIn()
            app.after(0, lambda: app.state('zoomed'))                     # tampilkan jendela dulu (seperti sebelumnya)
            app.after(300, lambda: app.attributes('-fullscreen', True))   # baru full screen setelah jendela tampil
            app.mainloop()
            action = app.exit_action    # None bila jendela ditutup biasa -> aplikasi berhenti
    except Exception:
        print(">>> Application crashed. Full traceback:")
        traceback.print_exc()
        raise SystemExit(1)
    finally:
        cap.release()               # kamera dipakai ulang antar Retry, jadi dilepas sekali di akhir
        print(">>> Camera released")
