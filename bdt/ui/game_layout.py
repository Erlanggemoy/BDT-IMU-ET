"""Layout jendela tes: tampilan pra-game (timer, soal, kamera, tombol) dan tampilan in-game (AOI 1 | AOI 2).

Dipakai sebagai mixin oleh TimeIn. Mengandalkan atribut TimeIn: nick_name, age_range_code,
gender_code, cached_level_images, serta method button_0_callback, change_player, open_leaderboard,
open_camera_settings, open_detection_check, dan preload_level_images.
"""
import os

import customtkinter
from PIL import Image, ImageDraw

from bdt.config import BASE_DIR, DISPLAY_HALF, HIDE_CAMERA

# Ukuran per mode tampilan: DISPLAY_HALF=true (setengah layar) atau false (layar penuh).
_LAYOUTS = {
    True: {
        "geometry": "960x560",
        "row_weights": (4, 1),          # baris jendela: atas (tes) / bawah (bottom_container)
        "top_grid": {"pady": (0, 150)},
        "side_pad": 10,                 # padding kolom kiri (timer + soal)
        "timer_width": 120,
        "timer_font": 30,
        "camera_padx": 10,
        "camera_pady": (40, 10),
        "image_size": 400,              # gambar soal pra-game
        "button_font": 30,
        "button_pady": 10,
        "button_row": 1,
    },
    False: {
        "geometry": "1200x800",
        "row_weights": (1,),
        "top_grid": {"padx": 10, "pady": 10},
        "side_pad": 20,
        "timer_width": 150,
        "timer_font": 36,
        "camera_padx": 20,
        "camera_pady": (50, 20),
        "image_size": 600,
        "button_font": 36,
        "button_pady": 20,
        "button_row": 2,
    },
}
LAYOUT = _LAYOUTS[DISPLAY_HALF]

INITIAL_IMAGE = os.path.join(BASE_DIR, 'FILES', 'TEST_1000x1000', '0Bx.jpg')


def format_timer(seconds):
    """Detik -> 'MM:SS.cc' untuk label timer (dibulatkan ke bawah per 1/100 detik, minimal nol)."""
    cs = int(max(seconds, 0.0) * 100 + 1e-6)       # 1e-6: 29.99 * 100 = 2998.999...
    minutes, rest = divmod(cs, 6000)
    return f"{minutes:02d}:{rest // 100:02d}.{rest % 100:02d}"

class TextFrame(customtkinter.CTkFrame):
    """Frame dengan judul abu-abu di atas."""

    def __init__(self, master, title):
        super().__init__(master)
        self.grid_columnconfigure(0, weight=1)
        self.title = customtkinter.CTkLabel(self, text=title, fg_color="gray30", corner_radius=6)
        self.title.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="ew")


class ImageFrame(customtkinter.CTkFrame):
    """Frame wadah gambar (judul tanpa latar)."""

    def __init__(self, master, title):
        super().__init__(master)
        self.grid_columnconfigure(0, weight=1)
        self.title = customtkinter.CTkLabel(self, text=title, corner_radius=6)
        self.title.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="ew")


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


class GameLayoutMixin:

    # ---------------------------------------------------------------- pra-game
    def _build_containers(self):
        """Ukuran jendela, top_container dan content_container."""
        self.geometry(LAYOUT["geometry"])
        for row, weight in enumerate(LAYOUT["row_weights"]):
            self.grid_rowconfigure(row, weight=weight)
        self.grid_columnconfigure((0, 1), weight=1)

        self.top_container = customtkinter.CTkFrame(self)
        self.top_container.grid(row=0, column=0, columnspan=2, sticky="nsew", **LAYOUT["top_grid"])
        self.top_container.grid_columnconfigure((0, 1), weight=1)
        self.top_container.grid_rowconfigure(0, weight=1)
        if DISPLAY_HALF:
            self.top_container.grid_rowconfigure(1, weight=0)   # baris tombol START

        self.content_container = customtkinter.CTkFrame(self.top_container)
        self.content_container.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.content_container.grid_columnconfigure((0, 1), weight=1)
        self.content_container.grid_rowconfigure(0, weight=1)

    def _build_design_section(self):
        """Kolom kiri: timer dan gambar soal. Tanpa kamera, kolom ini di tengah (menempati 2 kolom)."""
        pad = LAYOUT["side_pad"]
        self.left_side = customtkinter.CTkFrame(self.content_container)
        if HIDE_CAMERA:
            self.left_side.grid(row=0, column=0, columnspan=2, sticky="", padx=pad, pady=pad)
        else:
            self.left_side.grid(row=0, column=0, sticky="nsew", padx=pad, pady=pad)
            self.content_container.grid_columnconfigure(1, weight=3)    # kolom kamera 3x lebih lebar
        self.left_side.grid_rowconfigure(1, weight=1)
        self.left_side.grid_columnconfigure(1, weight=1)

        self.timer_frame = customtkinter.CTkFrame(
            self.left_side, corner_radius=6, fg_color="gray30", width=LAYOUT["timer_width"])
        self.timer_frame.grid(row=0, column=0, rowspan=2, padx=(0, 10), pady=10, sticky="ns")
        self.timer_frame.pack_propagate(False)
        self.timer_label = customtkinter.CTkLabel(
            self.timer_frame, text="00:00.00",
            font=("Helvetica", LAYOUT["timer_font"], "bold"), text_color="white")
        self.timer_label.pack(expand=True, fill="both")
        self.timer_running = False
        self.start_time = 0

        self.design_frame_0 = TextFrame(self.left_side, "Block Design")
        self.design_frame_0.grid(row=0, column=1, padx=0, pady=(0, 5), sticky="nsew")
        self.design_frame_1 = ImageFrame(self.left_side, "")
        self.design_frame_1.grid(row=1, column=1, padx=0, pady=0, sticky="nsew")
        self.design_frame_1.grid_propagate(False)

    def _build_camera_section(self):
        """Kolom kanan: preview kamera (kecuali HIDE_CAMERA), plus gambar soal awal di kolom kiri."""
        self.video_frame_0 = self.video_frame_1 = self.camera = None
        if HIDE_CAMERA:
            print(">>> HIDE_CAMERA enabled - Camera section hidden")
        else:
            padx = LAYOUT["camera_padx"]
            self.video_frame_0 = TextFrame(self.content_container, "Upper Table Camera")
            self.video_frame_0.grid(row=0, column=1, padx=padx, pady=0, sticky="nsew")
            self.video_frame_1 = ImageFrame(self.content_container, "")
            self.video_frame_1.grid(row=0, column=1, padx=padx, pady=LAYOUT["camera_pady"], sticky="nsew")
            self.video_frame_1.grid_propagate(False)

        self.frame_width = self.frame_height = LAYOUT["image_size"]
        size = (self.frame_width, self.frame_height)
        self.image = customtkinter.CTkImage(
            light_image=Image.open(INITIAL_IMAGE).resize(size, Image.Resampling.LANCZOS), size=size)
        self.image_label = customtkinter.CTkLabel(master=self.design_frame_1, text='')
        self.image_label.pack(expand=True, fill="both")
        self.image_label.configure(image=self.image)

        if not HIDE_CAMERA:
            self.video_frame_1.grid_rowconfigure(0, weight=1)
            self.video_frame_1.grid_columnconfigure(0, weight=1)
            self.camera = customtkinter.CTkLabel(self.video_frame_1, text="", anchor="center")
            self.camera.grid(row=0, column=0, sticky="nsew")

    def _build_controls(self):
        """Tombol START, panel kanan atas (pemain + pengaturan), dan bottom_container."""
        self.button_0 = customtkinter.CTkButton(
            self.top_container, text="(START)", font=("Helvetica", LAYOUT["button_font"]),
            command=self.button_0_callback)
        self.button_0.grid(row=LAYOUT["button_row"], column=0, columnspan=2, padx=20,
                           pady=LAYOUT["button_pady"], sticky="ew")

        # Panel kanan atas (hanya tampil sebelum tes dimulai): pemain aktif + tombol pengaturan
        self.side_panel = customtkinter.CTkFrame(self.top_container, fg_color="transparent")
        self.side_panel.place(relx=1.0, x=-12, y=8, anchor="ne")
        self.player_label = customtkinter.CTkLabel(
            self.side_panel, text=f"Pemain: {self.nick_name}\n{self.age_range_code} th · {self.gender_code}",
            wraplength=170, justify="left", fg_color="gray20", corner_radius=6,
            font=("Helvetica", 13, "bold"))
        self.player_label.pack(anchor="e", pady=(0, 6), ipadx=6, ipady=2)
        buttons = (("button_player", "Register / Masuk", self.change_player),
                   ("button_lb", "Leaderboard", self.open_leaderboard),
                   ("button_cam", "Camera Settings", self.open_camera_settings),
                   ("button_check", "Detection Check", self.open_detection_check))
        for attr, text, command in buttons:
            button = customtkinter.CTkButton(
                self.side_panel, text=text, width=140, height=32,
                fg_color="gray30", hover_color="gray40", command=command)
            button.pack(anchor="e", pady=(0, 6))
            setattr(self, attr, button)
        self.side_panel.lift()

        if DISPLAY_HALF:    # bagian bawah layar dibiarkan kosong
            self.bottom_container = customtkinter.CTkFrame(self)
            self.bottom_container.grid(row=1, column=0, columnspan=2, sticky="nsew")

    # ---------------------------------------------------------------- in-game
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
