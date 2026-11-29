#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Import

import numpy as np
import cv2                                                                        
import os
import math
import time
import traceback
from config import (
    BASE_DIR, DISPLAY_HALF, HIDE_CAMERA,
    ENABLE_IMU, IMU_PORT, IMU_EXPECTED_BLOCKS,
    MAX_LEVEL, LEVEL_COUNT, COUNTDOWN_SECONDS, CUSTOM_LEVELS, LEVEL_PATHS, LEVEL_ANSWERS,
)  # config memuat .env: harus diimpor sebelum modul lain yang membaca env (mis. audio)
from scoring import estimate_cognitive_age, average_cognitive_age
from scoring import cognitive_fitness as fitness_from_ages
from eyetracker_module import EyeTrackerHandler
from aoi import AoiTracker, build_rects
from rotation_tracker import BlockRotationTracker, FACE_STATE_MAP
from workers import YOLODetectionThread
from imu_receiver import ImuReceiverThread
from export_xlsx import export_xlsx
from sql_export import write_participant_sql
from result_pages import ResultPagesMixin
from results import append_session, make_session_row

from logging_setup import install_exception_hooks, log_exception
install_exception_hooks()  

from audio import play_audio 

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Learning

import torch
from model_loader import load_models

model_yolo, _device, USE_BANTAL_MODEL = load_models()

# Random Level
import random
from assets import load_face_overlays
from block_layout import blocks_form_square, quadrant_order
FACE_OVERLAYS = load_face_overlays()      # label sisi balok di preview kamera


#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Database Sync

from db_sync import start_sql_executor
sql_executor_thread = start_sql_executor()

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Text to  

try:
    import mediapipe as mp
except Exception as e:
    mp = None
    print(f">>> MediaPipe import failed: {e}. Hand landmark detection disabled.")

mp_drawing = None
mp_hands = None
landmark_style = None
connection_style = None

if mp is not None:
    try:
        mp_solutions = getattr(mp, "solutions", None)
        if mp_solutions is None:
            from mediapipe.python import solutions as mp_solutions
        mp_drawing = mp_solutions.drawing_utils
        mp_hands = mp_solutions.hands
        landmark_style = mp_drawing.DrawingSpec(color=(0,0,255), thickness=3, circle_radius=3)
        connection_style = mp_drawing.DrawingSpec(color=(0,0,255), thickness=4)
    except Exception as e:
        print(f">>> MediaPipe 'solutions' API unavailable: {e}. Hand landmark detection disabled.")



#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Setup GUI Input 

import customtkinter
from PIL import Image, ImageTk, ImageDraw
import cv2

customtkinter.set_appearance_mode("System")         # Modes: "System" (standard), "Dark", "Light"
customtkinter.set_default_color_theme("dark-blue")  # Themes: "blue" (standard), "green", "dark-blue"

from player_input import ask_player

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

#PATH_VIDEO = r"C:\Users\50575\Desktop\BDT\VIDEO_EXPERIMENT\TLL\TOP_VIEW\anom_02.mp4"
#cap = cv2.VideoCapture(PATH_VIDEO)          #0, cv2.CAP_DSHOW
import platform
if platform.system() == 'Windows':
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
else:  # Linux/Mac
    cap = cv2.VideoCapture(0)  # atau cv2.CAP_V4L2

cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)      #1280   640
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)     #720    480

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Camera & Detection Settings

from camera_settings import camera_settings, apply_camera_settings

print(">>> Start Test ...")

class TextFrame(customtkinter.CTkFrame):
    
    def __init__(self, master, title): #, values
        super().__init__(master)
        self.grid_columnconfigure(0, weight=1)
        self.title = title
        self.title = customtkinter.CTkLabel(self, text=self.title, fg_color="gray30", corner_radius=6)
        self.title.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="ew")

    def get(self):
        return self.variable.get()



class ImageFrame(customtkinter.CTkFrame):

    def __init__(self, master, title):
        super().__init__(master)
        self.grid_columnconfigure(0, weight=1)
        self.title = title
        self.title = customtkinter.CTkLabel(self, text=self.title, corner_radius=6) #fg_color="gray30",
        self.title.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="ew")

    def get(self):
        return self.variable.get()



#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Dialogs

from dialogs import CameraSettingsDialog, DetectionCheckDialog, OK_COLOR, BAD_COLOR, WARN_COLOR

def add_block_grid(img):
    """Salinan gambar soal dengan border hitam dan garis silang di tengah (batas kuadran B1-B4)."""
    img = img.convert("RGB")
    w, h = img.size
    t = max(3, min(w, h) // 150)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w - 1, h - 1], outline="black", width=t)
    d.rectangle([w // 2 - t // 2, 0, w // 2 - t // 2 + t - 1, h - 1], fill="black")
    d.rectangle([0, h // 2 - t // 2, w - 1, h // 2 - t // 2 + t - 1], fill="black")
    return img


#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Rotation Counter


class TimeIn(ResultPagesMixin, customtkinter.CTk):

    def report_callback_exception(self, exc, val, tb):
        """Capture tkinter callback exceptions with full traceback."""
        log_exception("Tk callback exception (TimeIn)", exc, val, tb)

    def __init__(self):

        super().__init__()
        self.title("Block Design Test")

        self._build_containers()
        self._build_design_section()
        self._build_camera_section()
        self._build_controls()
        self._init_session_state()
        self._init_detection()
        self._init_eye_tracking()
        self._init_imu()

        self.after(16, self._poll_gaze)
        self.after(100, self._refresh_aoi_rects)
        self.game_started = False
        self.preload_level_images()
        self.after(200, self.streaming)

    def _build_containers(self):
        """Ukuran jendela, top_container dan content_container (mode setengah/penuh layar)."""
        # Set window size based on display mode
        if DISPLAY_HALF:
            self.geometry("960x560")
        else:
            self.geometry("1200x800")  # Larger window for full display mode
        
        # Configure main grid with different weights based on display mode
        if DISPLAY_HALF:
            # Half display mode (4:1 ratio for top:bottom)
            self.grid_rowconfigure(0, weight=4)  # Top part (larger portion)
            self.grid_rowconfigure(1, weight=1)  # Bottom part (smaller portion)
            self.grid_columnconfigure(0, weight=1)
            self.grid_columnconfigure(1, weight=1)
            
            # Create a container for the top half
            self.top_container = customtkinter.CTkFrame(self)
            self.top_container.grid(row=0, column=0, columnspan=2, sticky="nsew", pady=(0, 150))
            self.top_container.grid_columnconfigure(0, weight=1)
            self.top_container.grid_columnconfigure(1, weight=1)
            self.top_container.grid_rowconfigure(0, weight=1)
            self.top_container.grid_rowconfigure(1, weight=0)  # For the button row
            
            # Content container for half display
            self.content_container = customtkinter.CTkFrame(self.top_container)
            self.content_container.grid(row=0, column=0, columnspan=2, sticky="nsew")
            self.content_container.grid_columnconfigure(0, weight=1)
            self.content_container.grid_columnconfigure(1, weight=1)
            self.content_container.grid_rowconfigure(0, weight=1)
        else:
            # Full display mode (use full window)
            self.grid_rowconfigure(0, weight=1)
            self.grid_columnconfigure(0, weight=1)
            self.grid_columnconfigure(1, weight=1)
            
            # Main container for full display
            self.top_container = customtkinter.CTkFrame(self)
            self.top_container.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=10, pady=10)
            self.top_container.grid_columnconfigure(0, weight=1)
            self.top_container.grid_columnconfigure(1, weight=1)
            self.top_container.grid_rowconfigure(0, weight=1)
            
            # Content container for full display
            self.content_container = customtkinter.CTkFrame(self.top_container)
            self.content_container.grid(row=0, column=0, columnspan=2, sticky="nsew")
            self.content_container.grid_columnconfigure(0, weight=1)
            self.content_container.grid_columnconfigure(1, weight=1)
            self.content_container.grid_rowconfigure(0, weight=1)

    def _build_design_section(self):
        """Kolom kiri: timer dan gambar soal."""
        # --------------------------------------------------- Design Section

        # Left side container for timer and design
        self.left_side = customtkinter.CTkFrame(self.content_container)
        
        # If camera is hidden, center the left_side by using columnspan
        if HIDE_CAMERA:
            # Center the design section by spanning both columns
            if DISPLAY_HALF:
                self.left_side.grid(row=0, column=0, columnspan=2, sticky="", padx=10, pady=10)
            else:
                self.left_side.grid(row=0, column=0, columnspan=2, sticky="", padx=20, pady=20)
        else:
            # Normal layout with camera on the right
            if DISPLAY_HALF:
                self.left_side.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
            else:
                self.left_side.grid(row=0, column=0, sticky="nsew", padx=20, pady=20)
            
        self.left_side.grid_rowconfigure(1, weight=1)
        self.left_side.grid_columnconfigure(1, weight=1)

        # Timer frame on the left side
        timer_width = 120 if DISPLAY_HALF else 150
        timer_font_size = 30 if DISPLAY_HALF else 36
        
        self.timer_frame = customtkinter.CTkFrame(self.left_side, corner_radius=6, fg_color="gray30", width=timer_width)
        self.timer_frame.grid(row=0, column=0, rowspan=2, padx=(0, 10), pady=10, sticky="ns")
        self.timer_frame.pack_propagate(False)
        
        # Timer label with larger font
        self.timer_label = customtkinter.CTkLabel(
            self.timer_frame, 
            text="00:00.00", 
            font=("Helvetica", timer_font_size, "bold"),
            text_color="white"
        )
        self.timer_label.pack(expand=True, fill="both")
        self.timer_running = False
        self.start_time = 0

        # Configure column weights for left_side (block design) and content_container (camera)
        self.left_side.grid_columnconfigure(1, weight=1)  # Block design column
        
        if not HIDE_CAMERA:
            self.content_container.grid_columnconfigure(1, weight=3)  # Camera column (3x wider than block design)
        else:
            # When camera is hidden, make both columns equal weight for centering
            self.content_container.grid_columnconfigure(0, weight=1)
            self.content_container.grid_columnconfigure(1, weight=1)

        # Design frames next to the timer
        self.design_frame_0 = TextFrame(self.left_side, "Block Design")
        self.design_frame_0.grid(row=0, column=1, padx=0, pady=(0, 5), sticky="nsew")

        self.design_frame_1 = ImageFrame(self.left_side, "")
        self.design_frame_1.grid(row=1, column=1, padx=0, pady=0, sticky="nsew")
        self.design_frame_1.grid_propagate(False)

    def _build_camera_section(self):
        """Kolom kanan: preview kamera (kecuali HIDE_CAMERA), plus gambar soal awal."""
        # --------------------------------------------------- Camera Section

        # Only create camera section if HIDE_CAMERA is False
        if not HIDE_CAMERA:
            camera_padx = 10 if DISPLAY_HALF else 20
            camera_pady = (40, 10) if DISPLAY_HALF else (50, 20)
            
            self.video_frame_0 = TextFrame(self.content_container, "Upper Table Camera")
            self.video_frame_0.grid(row=0, column=1, padx=camera_padx, pady=0, sticky="nsew")
            
            self.video_frame_1 = ImageFrame(self.content_container, "")
            self.video_frame_1.grid(row=0, column=1, padx=camera_padx, pady=camera_pady, sticky="nsew")
            self.video_frame_1.grid_propagate(False)
        else:
            # Camera hidden - set to None
            self.video_frame_0 = None
            self.video_frame_1 = None
            print(">>> HIDE_CAMERA enabled - Camera section hidden")
        
        # Adjust image sizes to fit the frames
        if DISPLAY_HALF:
            self.frame_width = 400
            self.frame_height = 400
        else:
            self.frame_width = 600
            self.frame_height = 600
        
        # Load and resize the initial image
        IMAGE_PATH = os.path.join(BASE_DIR, 'FILES', 'TEST_1000x1000', '0Bx.jpg')
        self.image = customtkinter.CTkImage(
            light_image=Image.open(IMAGE_PATH).resize((self.frame_width, self.frame_height), Image.Resampling.LANCZOS),
            size=(self.frame_width, self.frame_height)
        )
        # Create the label once and store it as an instance variable
        self.image_label = customtkinter.CTkLabel(master=self.design_frame_1, text='')
        self.image_label.pack(expand=True, fill="both")
        self.image_label.configure(image=self.image)

        # Camera label - Configure grid for video_frame_1 (only if camera not hidden)
        if not HIDE_CAMERA:
            self.video_frame_1.grid_rowconfigure(0, weight=1)
            self.video_frame_1.grid_columnconfigure(0, weight=1)
            
            # Create camera label with grid
            self.camera = customtkinter.CTkLabel(self.video_frame_1, text="", anchor="center")
            self.camera.grid(row=0, column=0, sticky="nsew")
        else:
            # Camera hidden - set to None
            self.camera = None

    def _build_controls(self):
        """Tombol START, panel kanan atas (pemain + pengaturan), dan bottom_container."""
        # Add the start button
        button_font_size = 30 if DISPLAY_HALF else 36
        button_pady = 10 if DISPLAY_HALF else 20
        
        self.button_0 = customtkinter.CTkButton(
            self.top_container, 
            text="(START)", 
            font=("Helvetica", button_font_size), 
            command=self.button_0_callback
        )
        if DISPLAY_HALF:
            self.button_0.grid(row=1, column=0, columnspan=2, padx=20, pady=button_pady, sticky="ew")
        else:
            # In full mode, place the button at the bottom of the left panel
            self.button_0.grid(row=2, column=0, columnspan=2, padx=20, pady=button_pady, sticky="ew")

        # Panel kanan atas (hanya tampil sebelum tes dimulai): pemain aktif + tombol pengaturan
        self.side_panel = customtkinter.CTkFrame(self.top_container, fg_color="transparent")
        self.side_panel.place(relx=1.0, x=-12, y=8, anchor="ne")
        self.player_label = customtkinter.CTkLabel(
            self.side_panel, text=f"Pemain: {nick_name}\n{age_range_code} th · {gender_code}",
            wraplength=170, justify="left", fg_color="gray20", corner_radius=6,
            font=("Helvetica", 13, "bold"))
        self.player_label.pack(anchor="e", pady=(0, 6), ipadx=6, ipady=2)
        self.button_player = customtkinter.CTkButton(
            self.side_panel, text="Register / Masuk", width=140, height=32,
            fg_color="gray30", hover_color="gray40", command=self.change_player
        )
        self.button_player.pack(anchor="e", pady=(0, 6))
        self.button_lb = customtkinter.CTkButton(
            self.side_panel, text="Leaderboard", width=140, height=32,
            fg_color="gray30", hover_color="gray40", command=self.open_leaderboard
        )
        self.button_lb.pack(anchor="e", pady=(0, 6))
        self.button_cam = customtkinter.CTkButton(
            self.side_panel, text="Camera Settings", width=140, height=32,
            fg_color="gray30", hover_color="gray40", command=self.open_camera_settings
        )
        self.button_cam.pack(anchor="e", pady=(0, 6))
        self.button_check = customtkinter.CTkButton(
            self.side_panel, text="Detection Check", width=140, height=32,
            fg_color="gray30", hover_color="gray40", command=self.open_detection_check
        )
        self.button_check.pack(anchor="e", pady=(0, 6))
        self.side_panel.lift()

        # Bottom container (only used in half display mode)
        if DISPLAY_HALF:
            self.bottom_container = customtkinter.CTkFrame(self)
            self.bottom_container.grid(row=1, column=0, columnspan=2, sticky="nsew")

    def _init_session_state(self):
        """Data sesi: waktu per level, pemain, status halaman hasil, tombol Enter."""
        #self.start_zero = time.time()

        self.timer_task_all = []

        self.level_times = {n: 0 for n in range(1, LEVEL_COUNT + 1)}
        self.task_flag   = {n: True for n in range(1, LEVEL_COUNT + 1)}

        self.current_question = 1

        self.cognitive_age_list = []

        self.nick_name = nick_name
        self.gender_code = gender_code
        self.age_range_code = age_range_code

        self.retry_button = None
        self.leaderboard_page = None
        self.skipped_levels = []    # level yang dilewati (Enter), untuk kolom "Level dilewati" di Excel
        self._last_n_levels = None  # jumlah level sesi terakhir (default pilihan di leaderboard)
        self.exit_action = None     # "retry" / "change_player": dibaca loop utama setelah jendela ditutup

        #self.task_state = 1

        # Set the maximum level from environment variable
        self.max_level = MAX_LEVEL
        
        # Bind Enter key to skip level
        self.bind('<Return>', self.skip_current_level)

    def _init_detection(self):
        """Thread YOLO, tracker rotasi, MediaPipe Hands, FPS, cache gambar level."""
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
            stable_frames=int(os.getenv('ROTATION_STABLE_FRAMES', '6')))
        self.frame_count = 0
        self.yolo_skip_frames = int(os.getenv('YOLO_SKIP_FRAMES', '2'))  # Process every 3rd frame
        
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
        self.mediapipe_skip_frames = int(os.getenv('MEDIAPIPE_SKIP_FRAMES', '2'))
        
        # Debug mode
        self.debug_mode = os.getenv('DEBUG_MODE', 'false').lower() == 'true'
        
        # Cache for level images
        self.cached_level_images = {}

    def _init_eye_tracking(self):
        """Eye tracker, titik tatapan di layar, dan AOI."""
        self.et = EyeTrackerHandler(
            on_gaze=self._on_gaze_update,
            on_status_change=lambda s: print(f"[EyeTracker] {s}")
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
        # Status hanya pemberitahuan; tidak pernah memblokir tombol START.
        self.imu = None
        self.button_imu = None
        self.imu_label = None
        self.imu_page = None
        self._imu_hint = ""
        if ENABLE_IMU:
            self.imu = ImuReceiverThread(port=IMU_PORT, expected_blocks=IMU_EXPECTED_BLOCKS)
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
            text, color = self._imu_status_text(st)
            self.imu_label.configure(text=text, text_color=color)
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
        self.current_question = 9
        self.reset_timer()
        self.stop_timer()
        self.current_level_button.grid_remove()
        imu_data = self.imu.finish() if self.imu else None
        total_gaze_duration = self.et.gaze_duration_seconds
        aoi = self.aoi.snapshot()
        aoi_levels = self.aoi.snapshot_levels()
        self.aoi.set_level(0)
        self.et.stop()
        self.game_started = False
        self.gaze_dot.delete("gaze")
        self.gaze_dot.place_forget()
        self.timer_task_avg = format(float(sum(self.timer_task_all) / len(self.timer_task_all)), ".3f")
        total_time = sum(self.timer_task_all)
        age_real = int(self.age_range_code)
        age_cog = average_cognitive_age(self.cognitive_age_list)

        visuo_spatial = fitness_from_ages(age_cog, age_real)

        print("Your name is " + self.nick_name)
        print("Your gender is " + self.gender_code)
        print("Your Average Completed Time is " + str(self.timer_task_avg) + " second")
        print("Your Current Age is " + str(age_real) + " years")
        print("Your Cognitive Age is " + str(age_cog) + " years")
        print("Your Cognitive Fitness is " + str(visuo_spatial) + " %")

        rot_total = self.rotation_tracker.summary()
        for lvl in sorted(self.rotation_tracker.stats):
            r, f, hd = self.rotation_tracker.level_counts(lvl)
            print(f"Level {lvl}: {r} rotation(s), {f} flip(s), {hd} lift(s) without visible change")
        print(f"Total rotation: {rot_total['rotations']} ({rot_total['degrees']} degrees), "
              f"total flip: {rot_total['flips']}, total lift without visible change: {rot_total['hidden']}")

        if imu_data is not None:
            for lvl, v in imu_data["levels"].items():
                print(f"[IMU] Level {lvl}: {v['flips']} flip, {v['rots']} rotasi ({v['deg']} derajat)")
            t = imu_data["total"]
            print(f"[IMU] Total flip: {t['flips']}, total rotasi: {t['rots']} ({t['deg']} derajat), "
                  f"blok terhubung: {imu_data['seen']}/{imu_data['expected']}")
            if imu_data["dropped"]:
                print(f"[IMU] Blok sempat offline saat tes: {', '.join(imu_data['dropped'])}")

        play_audio("AUDIO/selesai.wav")

        # File SQL untuk dikirim ke PostgreSQL oleh db_sync
        try:
            sql_file = write_participant_sql(
                name=self.nick_name, real_age=age_real, gender=self.gender_code,
                estimated_age=int(age_cog), fitness=visuo_spatial,
                avg_time_all=float(self.timer_task_avg), level_times=self.timer_task_all)
            print(f">>> SQL file generated: {sql_file}")
            print(">>> Cronjob will execute this file automatically")
        except Exception as e:
            print(">>> Error generating SQL file:")
            print(f"Error: {e}")

        # IMAGE_PATH = os.path.join(BASE_DIR, 'FILES', 'TEST_1000x1000', '09.jpg')
        # self.image = customtkinter.CTkImage(light_image=Image.open(IMAGE_PATH), size=(self.frame_width, self.frame_height))
        # self.image_label.configure(image=self.image)
        # self.show_retry_button()
        # result_test = (
            # f"Waktu Penyelesaian: {total_time:.2f} detik\n"
            # f"Durasi Menatap Layar: {total_gaze_duration:.2f} detik\n"
            # f"AOI 1 (Stopwatch): {aoi['AOI1']:.2f} detik   |   "
            # f"AOI 2 (Level): {aoi['AOI2']:.2f} detik\n"
            # f"B1: {aoi['B1']:.2f} detik   B2: {aoi['B2']:.2f} detik   "
            # f"B3: {aoi['B3']:.2f} detik   B4: {aoi['B4']:.2f} detik"
        # )
        data = {
            "name": self.nick_name,
            "total_time": total_time,
            "gaze": total_gaze_duration,
            "aoi": aoi,
            "levels": list(self.timer_task_all),
            "avg": float(self.timer_task_avg),
            "age_real": age_real,
            "age_cog": age_cog,
            "fitness": visuo_spatial,
            "imu": imu_data,
            "aoi_levels": aoi_levels,
            "skipped": list(self.skipped_levels),
        }
        self._last_n_levels = len(self.timer_task_all)
        try:
            append_session(make_session_row(data, self.gender_code))
        except Exception as e:
            print(f">>> Gagal menyimpan hasil sesi (data/sessions.csv): {e}")
        else:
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
        self.aoi.set_level(level)
        if self.imu:
            self.imu.set_level(level)
        variant = self.get_random_variant(level)
        self.current_variant = variant
        self.load_level_image(variant)
        self.current_level_button.grid_remove()
        self.show_current_level_button(level)
        self.start_task = time.time()
        self.reset_timer()
        self.start_timer()

    def _on_level_solved(self, level):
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

    def run_start_countdown(self, seconds):
        """Hitung mundur di tengah layar: 3, 2, 1, Mulai! Memakai after() sehingga streaming kamera tetap berjalan."""
        box = customtkinter.CTkFrame(self, width=620, height=340, corner_radius=20)
        box.pack_propagate(False)
        caption = customtkinter.CTkLabel(box, text="Permainan akan dimulai dalam", font=("Helvetica", 28))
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
            self._begin_test()

        def tick(n):
            if n > 0:
                number.configure(text=str(n))
                self.after(1000, lambda: tick(n - 1))
            else:
                caption.configure(text="")
                number.configure(text="Mulai!")
                self.after(700, finish)

        tick(int(seconds))

    def build_game_layout(self):
        # lepas ruang terbuang
        self.top_container.grid_configure(pady=0)
        if DISPLAY_HALF:
            self.bottom_container.grid_remove()
            self.grid_rowconfigure(0, weight=1)
            self.grid_rowconfigure(1, weight=0)

        # sembunyikan layout pra-game + kamera
        self.left_side.grid_remove()
        if self.video_frame_0 is not None:
            self.video_frame_0.grid_remove()
            self.video_frame_1.grid_remove()

        # frame in-game: 2 kolom sama lebar
        self.game_frame = customtkinter.CTkFrame(self.content_container, fg_color="white")
        self.game_frame.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.game_frame.grid_columnconfigure(0, weight=1, uniform="half")
        self.game_frame.grid_columnconfigure(1, weight=1, uniform="half")
        self.game_frame.grid_rowconfigure(0, weight=1)

        # AOI 1 (kiri)
        self.aoi1_frame = customtkinter.CTkFrame(self.game_frame, fg_color="white")
        self.aoi1_frame.grid(row=0, column=0, sticky="nsew")
        self.aoi1_frame.grid_rowconfigure(0, weight=1)
        self.aoi1_frame.grid_columnconfigure(0, weight=1)

        # AOI 2 (kanan) + frame dalam untuk label Level dan gambar soal
        self.aoi2_frame = customtkinter.CTkFrame(self.game_frame, fg_color="white")
        self.aoi2_frame.grid(row=0, column=1, sticky="nsew")
        self.aoi2_frame.grid_columnconfigure(0, weight=1)
        self.aoi2_frame.grid_rowconfigure(0, weight=1)

        self.right_inner = customtkinter.CTkFrame(self.aoi2_frame, fg_color="transparent")
        self.right_inner.grid(row=0, column=0)

        # hitung ukuran dari ruang yang tersedia (frame masih kosong di titik ini)
        self.update_idletasks()
        w2, h2 = self.aoi2_frame.winfo_width(), self.aoi2_frame.winfo_height()
        size = max(int(min(w2 * 0.9, (h2 - 90) * 0.95)), 200)
        self.frame_width = self.frame_height = size

        self.cached_level_images.clear()
        self.preload_level_images()

        w1, h1 = self.aoi1_frame.winfo_width(), self.aoi1_frame.winfo_height()
        tw = max(int(min(w1 * 0.8, h1 * 0.6 * 4 / 3)), 200)
        th = int(tw * 3 / 4)

        # widget yang bergantung pada ukuran: dibuat SEKALI
        self.timer_frame_game = customtkinter.CTkFrame(
            self.aoi1_frame, fg_color="gray90", width=tw, height=th, corner_radius=0)
        self.timer_frame_game.grid(row=0, column=0)
        self.timer_frame_game.grid_propagate(False)
        self.timer_frame_game.pack_propagate(False)

        self.timer_label = customtkinter.CTkLabel(
            self.timer_frame_game, text="00:00.00",
            font=("Helvetica", int(tw * 0.17), "bold"), text_color="black")
        self.timer_label.pack(expand=True)

        # garis pembatas hitam AOI 1 | AOI 2, tepat di tengah (sama dengan batas AOI di aoi.build_rects)
        self.aoi_divider = customtkinter.CTkFrame(self.game_frame, fg_color="black", corner_radius=0, width=3)
        self.aoi_divider.place(relx=0.5, rely=0.0, relheight=1.0, anchor="n")
        self.aoi_divider.lift()

        self.image_label = customtkinter.CTkLabel(
            self.right_inner, text="", width=size, height=size)
        self.image_label.grid(row=1, column=0)

    def _widget_rect(self, w):
        x, y = w.winfo_rootx(), w.winfo_rooty()
        return (x, y, x + w.winfo_width(), y + w.winfo_height())

    def get_aoi_rects(self):
        return build_rects(self._screen_w, self._screen_h, self._widget_rect(self.image_label))

    def _refresh_aoi_rects(self):
        if self.game_started:
            self.aoi.set_rects(self.get_aoi_rects()) 
        self.after(100, self._refresh_aoi_rects)

    def _on_gaze_update(self, gaze):
        self._latest_gaze = gaze
        if not self.game_started:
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
        # Hide the start button
        self.button_0.grid_remove()
        self.build_game_layout()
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
        self.aoi.set_level(self.current_question)
        if self.imu:
            self.imu.reset_counts()
            self.imu.set_level(self.current_question)
        self.game_started = True
        print("START")
        self.et.start()
        #self.start_task = time.time()
        
        # Load and resize the initial image
        variant = self.get_random_variant(self.current_question)
        self.current_variant = variant
        
        # Use helper method to load image with button mode support
        self.load_level_image(variant)
        
        self.start_task = time.time()

        # Reset and start the timer
        self.reset_timer()
        self.start_timer()

    def show_current_level_button(self, level):
        self.current_level_button = customtkinter.CTkLabel(
            self.right_inner, text="Level " + str(level),
            font=("Helvetica", 30, "bold"), text_color="black")
        self.current_level_button.grid(row=0, column=0, pady=(10, 5))
    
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
            minutes = int(elapsed // 60)
            seconds = int(elapsed % 60)
            milliseconds = int((elapsed % 1) * 100)
            self.timer_label.configure(text=f"{minutes:02d}:{seconds:02d}.{milliseconds:02d}")
            self.after(50, self.update_timer)  # Reduced from 10ms to 50ms

    def start_timer(self):
        if not self.timer_running:
            self.start_time = time.time()
            self.timer_running = True
            self.update_timer()

    def stop_timer(self):
        self.timer_running = False

    def reset_timer(self):
        self.timer_label.configure(text="00:00.00")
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
    
    # code for video streaming
    def streaming(self):

        if self.game_started:
            self.button_0._state = "disabled"

        ret, frame = cap.read()
        if not ret:
            print("Failed to read frame from camera")
            self.after(100, self.streaming)
            return
            
        frame = apply_camera_settings(frame)
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        detections = self._poll_yolo(frame)  # YOLO
        track_input, box_num, box_face, box_design, box_distance, pos_x, pos_y = self._scan_blocks(frame, detections)
        self._update_trackers(frame, track_input)  # Update trackers with new detections
        self._check_level(frame, box_design, box_distance, pos_x, pos_y)  # Check if the current level is solved
        self._process_hands(frame)  # Process hand landmarks using MediaPipe Hands
        self.cam_preview_frame = frame

        if self._render_preview(frame):
            return
        self._update_fps() 
        self.after(10, self.streaming)
        
    def _scan_blocks(self, frame, detections):
        # Frame threshold 
        imgBlur = cv2.GaussianBlur(frame, (7,7), 1)
        imgGray = cv2.cvtColor(imgBlur, cv2.COLOR_RGB2GRAY)
        ret, imgThres = cv2.threshold(imgGray, 175, 255, cv2.THRESH_BINARY) 
                
        box_num = 0
        box_face = 0
        box_design = []
        box_distance = []
        
        track_input = []   # (cx, cy, face_state, x1, y1, x2, y2, conf) untuk rotation tracker
        #avg_confidence = []
        
        pos_x = []
        pos_y = []
        
        for x1, y1, x2, y2, conf_pred, cls_id, cls in detections:
        
            if conf_pred > camera_settings["conf"]:
        
                #avg_confidence.append( round(conf_pred,2) )
        
                center_x = int ((x1+x2)/2)
                center_y = int ((y1+y2)/2)
                x1 = int(x1)
                x2 = int(x2)
                y1 = int(y1)
                y2 = int(y2)
                w = int (x2-x1)
                h = int (y2-y1)
        
                box_distance.append( int (math.sqrt( pow(center_x, 2) + pow(center_y, 2) )) )
                #print(center_x, center_y)
        
                pos_x.append( int (center_x) )
                pos_y.append( int (center_y) )
                        
                # Optimize: check bounds before resize to avoid errors
                if y1 >= 0 and y2 <= imgThres.shape[0] and x1 >= 0 and x2 <= imgThres.shape[1] and (y2-y1) > 0 and (x2-x1) > 0:
                    dim = (100, 100)
                    imgBox = cv2.resize(imgThres[y1:y2, x1:x2], dim, interpolation = cv2.INTER_AREA)
                else:
                    # Skip invalid box
                    continue
                #cv2.imshow("Box_"+str(box_num), imgBox)
                        
                box_class = [ imgBox[50,25], imgBox[75,50], imgBox[50,75], imgBox[25,50] ]
                face = FACE_STATE_MAP.get(tuple(int(v) for v in box_class), 0)
                track_input.append((center_x, center_y, FACE_STATE_MAP.get(tuple(int(v) for v in box_class), 0), x1, y1, x2, y2, float(conf_pred)))
        
                if face:
                    box_face = face
                    box_design.append(face)     
                        
                cv2.rectangle(frame, (x1,y1), (x1+w, y1+h), (0, 255, 0), 2)
        
                box_num = box_num + 1
                roi_label = frame[y1:y1+50, x1:x1+50]
        
                if box_face in FACE_OVERLAYS:
                    mask, face_img = FACE_OVERLAYS[box_face]
                    try:
                        roi_label[np.where(mask)] = 0
                        roi_label += face_img
                    except IndexError:
                        pass
                    
        return track_input, box_num, box_face, box_design, box_distance, pos_x, pos_y
    
    def _update_trackers(self, frame, track_input):
        self.cam_stats = (len(track_input), sum(1 for o in track_input if o[2] != 0))
        self.cam_blocks = track_input
        
        # Setelan deteksi dari dialog Detection Check berlaku langsung
        self.rotation_tracker.stable_frames = camera_settings["stable_frames"]
        self.rotation_tracker.lift_area_ratio = camera_settings["lift_ratio"]
        if not self.game_started and self.check_dialog is not None and self.check_tracker is not None:
            self.check_tracker.stable_frames = camera_settings["stable_frames"]
            self.check_tracker.lift_area_ratio = camera_settings["lift_ratio"]
            self.check_tracker.update(0, track_input, self.hand_points, self.mp_hands_detector is not None)
        
        # Hitung rotasi / flip / pengangkatan balok (hanya saat tes berjalan)
        if self.game_started and 1 <= self.current_question <= LEVEL_COUNT:
            self.rotation_tracker.update(self.current_question, track_input, self.hand_points, self.mp_hands_detector is not None)

    def _check_level(self, frame, box_design, box_distance, pos_x, pos_y):
        if len(box_design) == 4 and len(box_distance) == 4:
        
            # Draw lines connecting boxes (optimized with polylines)
            pts = np.array([
                [pos_x[0], pos_y[0]],
                [pos_x[1], pos_y[1]],
                [pos_x[2], pos_y[2]],
                [pos_x[3], pos_y[3]]
                ], np.int32)
            # Draw all connecting lines at once
            for i in range(4):
                for j in range(i+1, 4):
                    cv2.line(frame, tuple(pts[i]), tuple(pts[j]), (0, 0, 0), 2)
        
            points = list(zip(pos_x, pos_y))
            if blocks_form_square(points):
                # urutkan desain balok ke kuadran (kiri atas, kiri bawah, kanan atas, kanan bawah)
                box_design_sort = [box_design[i] for i in quadrant_order(points)]
                current_answer = LEVEL_ANSWERS.get(self.current_variant, []) if self.game_started else []
                if (self.game_started and 1 <= self.current_question <= LEVEL_COUNT
                        and box_design_sort == current_answer):
                    self._on_level_solved(self.current_question)

    def _poll_yolo(self, frame):
        # Make detections using background thread (non-blocking)
        self.frame_count += 1
                
         # Only submit frame to YOLO every N frames to reduce load
        if self.frame_count % (self.yolo_skip_frames + 1) == 0:
            if self.yolo_thread.frame_queue.empty():  # Only if queue is empty
                try:
                    frame_for_yolo = np.array(frame, copy=True)
                    self.yolo_thread.frame_queue.put_nowait(frame_for_yolo)
                except:
                    pass  # Queue full, skip this frame
                
        # Get latest detection results if available (non-blocking)
        if not self.yolo_thread.result_queue.empty():
            try:
                self.latest_detections = self.yolo_thread.result_queue.get_nowait()
            except:
                pass
                
        # Use latest detections (may be from previous frame, but that's OK)
        return self.latest_detections

    def _process_hands(self, frame):
        # Use persistent MediaPipe Hands instance (not recreated every frame)
        # Skip MediaPipe on same frames as YOLO to reduce load
        if self.mp_hands_detector is not None and self.frame_count % (self.mediapipe_skip_frames + 1) == 0:
            # frame_rgb already in RGB format, no need to convert
            hand_result = self.mp_hands_detector.process(frame)
        
            if hand_result and hand_result.multi_hand_landmarks:
                fh, fw = frame.shape[:2]
                self.hand_points = [(lm.x * fw, lm.y * fh)
                                    for hl in hand_result.multi_hand_landmarks for lm in hl.landmark]
                for hand_landmarks in hand_result.multi_hand_landmarks:
                    mp_drawing.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS, landmark_style, connection_style)
            else:
                self.hand_points = []

    def _render_preview(self, frame):
        if not HIDE_CAMERA and self.camera is not None and not self.game_started:
            # Convert frame to ImageTk format
            # img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            img = Image.fromarray(frame)
                    
            # Calculate aspect ratio
            frame_height, frame_width = frame.shape[:2]
            container_width = self.video_frame_1.winfo_width()
            container_height = self.video_frame_1.winfo_height()
            # Guard: jika widget belum siap (ukuran masih 1 atau 0), skip resize kali ini
            if container_width <= 1 or container_height <= 1:
                ImgTks = ImageTk.PhotoImage(image=img)
                self.camera.imgtk = ImgTks
                self.camera.configure(image=ImgTks)
                self.after(10, self.streaming)
                return True
                    
            # Calculate scaling factor while maintaining aspect ratio
            width_ratio = container_width / frame_width
            height_ratio = container_height / frame_height
            scale = min(width_ratio, height_ratio)
                    
            # Resize image if needed
            if scale < 1:
                new_width = int(frame_width * scale)
                new_height = int(frame_height * scale)
                img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
                    
            ImgTks = ImageTk.PhotoImage(image=img)
            self.camera.imgtk = ImgTks
            self.camera.configure(image=ImgTks)
        return False

    def _update_fps(self):
        # FPS monitoring
        self.fps_counter += 1
        if time.time() - self.fps_start_time >= 1.0:
            self.current_fps = self.fps_counter
                    
            # Enhanced FPS output with debug info
            if self.debug_mode:
                queue_size = self.yolo_thread.frame_queue.qsize()
                result_size = self.yolo_thread.result_queue.qsize()
                last_inference = self.yolo_thread.last_inference_time
                print(f"FPS: {self.current_fps} | YOLO: {last_inference:.1f}ms | Queue: {queue_size}/{result_size}")
            else:
                print(f"FPS: {self.current_fps}")
                    
            self.fps_counter = 0
            self.fps_start_time = time.time()
    
    def cleanup(self):
        """Cleanup resources before closing"""
        print(">>> Cleaning up resources...")
        if hasattr(self, 'yolo_thread'):
            self.yolo_thread.stop()
        if getattr(self, 'imu', None) is not None:
            self.imu.stop()
        if hasattr(self, 'mp_hands_detector') and self.mp_hands_detector is not None:
            self.mp_hands_detector.close()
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
            app.after(0, lambda: app.state('zoomed'))
            app.mainloop()
            action = app.exit_action    # None bila jendela ditutup biasa -> aplikasi berhenti
    except Exception:
        print(">>> Application crashed. Full traceback:")
        traceback.print_exc()
        raise SystemExit(1)
