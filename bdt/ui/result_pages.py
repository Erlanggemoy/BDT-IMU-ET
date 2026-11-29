"""Halaman hasil setelah tes: ringkasan tatapan (AOI), hasil IMU, dan leaderboard.

Dipakai sebagai mixin oleh TimeIn. Mengandalkan atribut TimeIn: top_container, content_container,
post_frame, imu_page, leaderboard_page, _last_n_levels, max_level, nick_name, age_range_code,
gender_code, dan method retry_test.
"""
import customtkinter

from bdt.config import LEVEL_COUNT, SHOW_COGNITIVE_AGE
from bdt.ui.dialogs import OK_COLOR, WARN_COLOR
from bdt.data.results import load_sessions, build_leaderboard, available_level_counts, player_key


class ResultPagesMixin:
    def _fade(self, a0, a1, steps=10, ms=20, done=None):
        def step(i=0):
            self.attributes("-alpha", a0 + (a1 - a0) * i / steps)
            if i < steps:
                self.after(ms, lambda: step(i + 1))
            elif done:
                done()
        step()

    def _transition_to_post(self, data):
        def swap():
            self.build_post_game(data)
            self.update_idletasks()
            self._fade(0.0, 1.0)
        self._fade(1.0, 0.0, done=swap)

    def _card(self, parent, title, value, big, mid):
        f = customtkinter.CTkFrame(parent, corner_radius=12)
        customtkinter.CTkLabel(f, text=title, font=("Helvetica", mid)).pack(pady=(12, 0))
        customtkinter.CTkLabel(f, text=value, font=("Helvetica", big, "bold")).pack(expand=True)
        return f

    def build_post_game(self, d):
        self.content_container.grid_remove()
        pf = customtkinter.CTkFrame(self.top_container)
        pf.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.post_frame = pf
        pf.grid_columnconfigure((0, 1), weight=1, uniform="c")
        for r, w in ((0, 0), (1, 2), (2, 5), (3, 0)):
            pf.grid_rowconfigure(r, weight=w)

        H = max(self.winfo_height(), 600)
        big, mid = int(H * 0.05), int(H * 0.022)
        aoi = d["aoi"]
        total = max(d["total_time"], 0.001)               # pembagi: waktu tes (sebelumnya d["gaze"])
        screen_t = aoi["AOI1"] + aoi["AOI2"]
        block_t = max(d["total_time"] - screen_t, 0)      # = melihat balok fisik

        customtkinter.CTkLabel(pf, text=f"Tes Selesai — {d['name']}",
            font=("Helvetica", int(H * 0.045), "bold")
        ).grid(row=0, column=0, columnspan=2, pady=(20, 10))

        cards = customtkinter.CTkFrame(pf, fg_color="transparent")
        cards.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=20)
        cards.grid_rowconfigure(0, weight=1)
        items = [("Waktu Penyelesaian", f"{d['total_time']:.2f} dtk"),
                 ("Menatap Layar", f"{screen_t:.2f} dtk"),
                 ("Melihat Balok", f"{block_t:.2f} dtk"),
                 ("Rata-rata per Level", f"{d['avg']:.2f} dtk")]
        if SHOW_COGNITIVE_AGE:
            items.append(("Usia Kognitif", f"{d['age_cog']} th"))
        for i, (t, v) in enumerate(items):
            cards.grid_columnconfigure(i, weight=1, uniform="k")
            self._card(cards, t, v, big, mid).grid(row=0, column=i, sticky="nsew", padx=8, pady=8)

        left = customtkinter.CTkFrame(pf, corner_radius=12)
        left.grid(row=2, column=0, sticky="nsew", padx=(20, 10), pady=10)
        customtkinter.CTkLabel(left, text="Area Tatapan (AOI)",
            font=("Helvetica", mid, "bold")).pack(pady=(15, 5))
        for name, val in (("AOI 1 · Stopwatch", aoi["AOI1"]),
                          ("AOI 2 · Soal", aoi["AOI2"]),
                          ("Melihat balok fisik", block_t)):
            pct = val / total
            customtkinter.CTkLabel(left, text=f"{name}: {val:.2f} dtk ({pct*100:.0f}%)",
                font=("Helvetica", mid)).pack(pady=(15, 2))
            bar = customtkinter.CTkProgressBar(left, height=int(H * 0.03))
            bar.pack(fill="x", padx=30)
            bar.set(min(pct, 1.0))

        right = customtkinter.CTkFrame(pf, corner_radius=12)
        right.grid(row=2, column=1, sticky="nsew", padx=(10, 20), pady=10)
        right.grid_rowconfigure((0, 1), weight=1, uniform="g")
        right.grid_columnconfigure((0, 1), weight=1, uniform="g")
        mx = max(max(aoi[k] for k in ("B1", "B2", "B3", "B4")), 0.001)
        for key, (r, c) in {"B1": (0, 0), "B2": (0, 1), "B3": (1, 0), "B4": (1, 1)}.items():
            v = int(255 * (1 - aoi[key] / mx))
            cell = customtkinter.CTkFrame(right, fg_color=f"#ff{v:02x}{v:02x}", corner_radius=8)
            cell.grid(row=r, column=c, sticky="nsew", padx=6, pady=6)
            customtkinter.CTkLabel(cell,
                text=f"{key}\n{aoi[key]:.2f} dtk\n{aoi[key]/total*100:.0f}%",
                font=("Helvetica", mid, "bold"), text_color="black").pack(expand=True)

        btns = customtkinter.CTkFrame(pf, fg_color="transparent")
        btns.grid(row=3, column=0, columnspan=2, sticky="ew", padx=20, pady=(5, 20))
        specs = [("Leaderboard", self.open_leaderboard, True)]
        if d.get("imu") is not None:
            specs.append(("Lanjut: Hasil IMU →", lambda: self.show_imu_page(d), False))
        specs.append(("Retry Test", self.retry_test, False))
        self._button_row(btns, H, specs)

    def _button_row(self, parent, H, specs):
        """Baris tombol sama lebar. specs: [(teks, perintah, abu_abu?)]."""
        font, height = ("Helvetica", int(H * 0.035)), int(H * 0.08)
        parent.grid_columnconfigure(tuple(range(len(specs))), weight=1, uniform="b")
        for i, (text, cmd, gray) in enumerate(specs):
            kw = {"fg_color": "gray30", "hover_color": "gray40"} if gray else {}
            customtkinter.CTkButton(parent, text=text, font=font, height=height, command=cmd, **kw).grid(
                row=0, column=i, sticky="ew", padx=4)

    def show_imu_page(self, d):
        if self.imu_page is None:
            self.imu_page = self.build_imu_page(d)
        self.post_frame.grid_remove()
        self.imu_page.grid(row=0, column=0, columnspan=2, sticky="nsew")

    def back_to_eye_page(self):
        self.imu_page.grid_remove()
        self.post_frame.grid()

    def build_imu_page(self, d):
        """Halaman hasil ke-2: flip dan rotasi dari blok IMU, per level."""
        imu = d["imu"]
        pf = customtkinter.CTkFrame(self.top_container)
        pf.grid_columnconfigure(0, weight=1)
        for r, w in ((0, 0), (1, 0), (2, 1), (3, 0), (4, 0)):
            pf.grid_rowconfigure(r, weight=w)

        H = max(self.winfo_height(), 480)
        big, mid = int(H * 0.045), int(H * 0.022)
        tot = imu["total"]

        customtkinter.CTkLabel(pf, text=f"Hasil IMU — {d['name']}",
            font=("Helvetica", int(H * 0.045), "bold")).grid(row=0, column=0, pady=(12, 6))

        cards = customtkinter.CTkFrame(pf, fg_color="transparent")
        cards.grid(row=1, column=0, sticky="ew", padx=20)
        items = [("Total Flip", str(tot["flips"])),
                 ("Total Rotasi", str(tot["rots"]))]
        for i, (t, v) in enumerate(items):
            cards.grid_columnconfigure(i, weight=1, uniform="k")
            card = customtkinter.CTkFrame(cards, corner_radius=12)
            customtkinter.CTkLabel(card, text=t, font=("Helvetica", mid)).pack(pady=(6, 0))
            customtkinter.CTkLabel(card, text=v, font=("Helvetica", big, "bold")).pack(pady=(0, 6))
            card.grid(row=0, column=i, sticky="ew", padx=8, pady=4)

        table = customtkinter.CTkFrame(pf, corner_radius=12)
        table.grid(row=2, column=0, sticky="nsew", padx=20, pady=6)
        table.grid_columnconfigure((0, 1, 2), weight=1, uniform="t")
        for c, h in enumerate(("Level", "Flip", "Rotasi")):
            customtkinter.CTkLabel(table, text=h, font=("Helvetica", mid, "bold")).grid(
                row=0, column=c, pady=(6, 2))
        n_levels = max(len(d["levels"]), 1)
        for r in range(1, n_levels + 1):
            v = imu["levels"].get(r, {"flips": 0, "rots": 0, "deg": 0})
            for c, text in enumerate((f"Level {r}", v["flips"], v["rots"])):
                customtkinter.CTkLabel(table, text=str(text), font=("Helvetica", mid)).grid(
                    row=r, column=c, pady=1)
        for c, text in enumerate(("Total", tot["flips"], tot["rots"])):
            customtkinter.CTkLabel(table, text=str(text), font=("Helvetica", mid, "bold")).grid(
                row=n_levels + 1, column=c, pady=(4, 6))

        notes = []
        if imu["seen"] == 0:
            notes.append("Tidak ada data IMU (blok offline atau belum dikalibrasi).")
        else:
            if imu["seen"] < imu["expected"]:
                notes.append(f"Hanya {imu['seen']} dari {imu['expected']} blok yang terhubung selama sesi.")
            if imu["dropped"]:
                notes.append(f"Blok {', '.join(imu['dropped'])} sempat offline saat tes; hitungan mungkin tidak lengkap.")
        if notes:
            customtkinter.CTkLabel(pf, text="\n".join(notes), text_color=WARN_COLOR,
                font=("Helvetica", mid), justify="left").grid(row=3, column=0, padx=20, pady=(0, 5), sticky="w")

        btns = customtkinter.CTkFrame(pf, fg_color="transparent")
        btns.grid(row=4, column=0, sticky="ew", padx=20, pady=(5, 12))
        self._button_row(btns, H, [("← Kembali", self.back_to_eye_page, True),
                                   ("Leaderboard", self.open_leaderboard, True),
                                   ("Retry Test", self.retry_test, False)])
        return pf

    # ---------------------------------------------------------------- Leaderboard
    def open_leaderboard(self):
        """Halaman leaderboard di atas halaman yang sedang tampil; "← Kembali" menutupnya."""
        if self.leaderboard_page is not None:
            return
        sessions = load_sessions()
        default = self._last_n_levels or min(self.max_level, LEVEL_COUNT)
        counts = sorted(set(available_level_counts(sessions)) | {default})

        page = customtkinter.CTkFrame(self.top_container)
        page.place(relx=0, rely=0, relwidth=1, relheight=1)
        page.lift()
        self.leaderboard_page = page
        page.grid_columnconfigure(0, weight=1)
        for r, w in ((0, 0), (1, 0), (2, 1), (3, 0)):
            page.grid_rowconfigure(r, weight=w)

        H = max(self.winfo_height(), 480)
        customtkinter.CTkLabel(page, text="Leaderboard",
            font=("Helvetica", int(H * 0.045), "bold")).grid(row=0, column=0, pady=(12, 4))

        sel = customtkinter.CTkFrame(page, fg_color="transparent")
        sel.grid(row=1, column=0, pady=(0, 4))
        customtkinter.CTkLabel(sel, text="Jumlah level:", font=("Helvetica", int(H * 0.022))).grid(
            row=0, column=0, padx=(0, 8))
        table = customtkinter.CTkFrame(page, corner_radius=12)
        table.grid(row=2, column=0, sticky="nsew", padx=20, pady=6)
        fill = lambda n: self._fill_leaderboard(table, sessions, int(n), H)
        seg = customtkinter.CTkSegmentedButton(sel, values=[str(c) for c in counts], command=fill)
        seg.grid(row=0, column=1)
        seg.set(str(default))
        fill(default)

        btns = customtkinter.CTkFrame(page, fg_color="transparent")
        btns.grid(row=3, column=0, sticky="ew", padx=20, pady=(5, 12))
        self._button_row(btns, H, [("← Kembali", self.close_leaderboard, True)])

    def close_leaderboard(self):
        if self.leaderboard_page is not None:
            self.leaderboard_page.destroy()
            self.leaderboard_page = None

    def _fill_leaderboard(self, table, sessions, n_levels, H):
        for w in table.winfo_children():
            w.destroy()
        mid = int(H * 0.022)
        rows = build_leaderboard(sessions, n_levels, limit=10)
        if not rows:
            customtkinter.CTkLabel(table, text=f"Belum ada data untuk {n_levels} level.",
                                   font=("Helvetica", mid), text_color="gray70").pack(expand=True, pady=30)
            return
        me = player_key(self.nick_name, self.age_range_code, self.gender_code)
        table.grid_columnconfigure(tuple(range(6)), weight=1, uniform="t")
        heads = ("Peringkat", "Pemain", "Waktu Tercepat", "Rata-rata Melihat\nSoal / level",
                 "Rata-rata\nFlip / level", "Rata-rata\nRotasi / level")
        for c, h in enumerate(heads):
            customtkinter.CTkLabel(table, text=h, font=("Helvetica", mid, "bold")).grid(
                row=0, column=c, pady=(8, 4))
        fmt = lambda v: "–" if v is None else f"{v:.2f}"
        for i, r in enumerate(rows, 1):
            is_me = r["key"] == me
            color = OK_COLOR if is_me else None
            cells = (str(r["rank"]), r["name"], f"{r['total_time']:.2f} dtk",
                     "–" if r["avg_aoi2"] is None else f"{r['avg_aoi2']:.2f} dtk",
                     fmt(r["avg_flips"]), fmt(r["avg_rots"]))
            for c, text in enumerate(cells):
                kw = {"text_color": color} if color else {}
                customtkinter.CTkLabel(table, text=text,
                    font=("Helvetica", mid, "bold" if is_me else "normal"), **kw).grid(row=i, column=c, pady=1)
