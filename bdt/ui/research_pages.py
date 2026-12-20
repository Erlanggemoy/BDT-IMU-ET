"""Halaman hasil mode riset: eye tracker dan IMU per soal, dibuka dari layar akhir sesi riset.

Dipakai sebagai mixin oleh TimeIn. Mengandalkan: top_container, post_frame, _research_data
(diisi _research_end_test), nick_name, winfo_height, retry_test, change_player, dan _button_row
(ResultPagesMixin). Data disusun oleh bdt.research.summary.
"""
import customtkinter

from bdt.research.summary import (eye_active, eye_summary, imu_summary, sequence_lines,
                                  status_text)
from bdt.ui.dialogs import BAD_COLOR, OK_COLOR, WARN_COLOR

ZONE_CELLS = {"A": (0, 0), "B": (0, 1), "C": (1, 0), "D": (1, 1)}


class ResearchPagesMixin:
    _research_pages = None          # {"eye"/"imu": frame}, dibuat sekali per sesi

    # ------------------------------------------------------------ navigasi
    def _open_research_page(self, kind):
        if self._research_pages is None:
            self._research_pages = {}
        if kind not in self._research_pages:
            build = self._build_research_eye_page if kind == "eye" else self._build_research_imu_page
            self._research_pages[kind] = build()
        self.post_frame.grid_remove()
        self._research_pages[kind].grid(row=0, column=0, columnspan=2, sticky="nsew")

    def _close_research_page(self, kind):
        self._research_pages[kind].grid_remove()
        self.post_frame.grid()

    def _research_page_frame(self, title):
        """Kerangka halaman: judul (baris 0), isi (baris 1, melebar), tombol (baris 2)."""
        pf = customtkinter.CTkFrame(self.top_container)
        pf.grid_columnconfigure(0, weight=1)
        pf.grid_rowconfigure(1, weight=1)
        H = max(self.winfo_height(), 600)
        customtkinter.CTkLabel(pf, text=f"{title} — {self.nick_name}",
                               font=("Helvetica", int(H * 0.04), "bold")).grid(row=0, column=0, pady=(16, 8))
        body = customtkinter.CTkFrame(pf, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20)
        return pf, body, H, int(H * 0.02)

    def _research_page_buttons(self, pf, H, kind):
        btns = customtkinter.CTkFrame(pf, fg_color="transparent")
        btns.grid(row=2, column=0, sticky="ew", padx=20, pady=(6, 16))
        self._button_row(btns, H, [("← Kembali", lambda: self._close_research_page(kind), True),
                                   ("Ulangi (peserta sama)", self.retry_test, False),
                                   ("Peserta baru", self.change_player, False)])

    # ------------------------------------------------------------ eye tracker
    def _build_research_eye_page(self):
        d = self._research_data
        pf, body, H, mid = self._research_page_frame("Hasil Eye Tracker")
        active = eye_active(d["aoi_levels"])
        body.grid_rowconfigure(0, weight=1)
        for i, r in enumerate(d["results"]):
            body.grid_columnconfigure(i, weight=1, uniform="soal")
            col = customtkinter.CTkFrame(body, corner_radius=12)
            col.grid(row=0, column=i, sticky="nsew", padx=8, pady=6)
            s = eye_summary(r, d["aoi_levels"].get(r["level"]), active)
            self._research_eye_column(col, r, s, active, H, mid)
        self._research_page_buttons(pf, H, "eye")
        return pf

    def _research_eye_column(self, col, r, s, active, H, mid):
        customtkinter.CTkLabel(col, text=f"Soal {r['index'] + 1} · {r['variant']}",
                               font=("Helvetica", int(mid * 1.3), "bold")).pack(pady=(12, 0))
        customtkinter.CTkLabel(col, text=status_text(r), font=("Helvetica", mid)).pack()
        if s is None:
            msg = "Eye tracker tidak aktif" if r["status"] and not active else "Soal belum dikerjakan"
            customtkinter.CTkLabel(col, text=msg, text_color=WARN_COLOR,
                                   font=("Helvetica", mid)).pack(expand=True)
            return
        total = max(s["time_s"], 0.001)
        for name, val in (("Timer (AOI 1)", s["timer"]), ("Soal (AOI 2)", s["soal"]),
                          ("Melihat balok fisik", s["balok"])):
            pct = val / total
            customtkinter.CTkLabel(col, text=f"{name}: {val:.2f} dtk ({pct * 100:.0f}%)",
                                   font=("Helvetica", mid)).pack(pady=(10, 2))
            bar = customtkinter.CTkProgressBar(col, height=int(H * 0.02))
            bar.pack(fill="x", padx=24)
            bar.set(min(pct, 1.0))

        grid = customtkinter.CTkFrame(col, fg_color="transparent")
        grid.pack(fill="both", expand=True, padx=16, pady=(14, 4))
        grid.grid_rowconfigure((0, 1), weight=1, uniform="z")
        grid.grid_columnconfigure((0, 1), weight=1, uniform="z")
        mx = max(max(s["zones"].values()), 0.001)
        for zone, (rr, cc) in ZONE_CELLS.items():
            v = s["zones"][zone]
            shade = int(255 * (1 - v / mx))           # makin lama dilihat makin merah
            cell = customtkinter.CTkFrame(grid, fg_color=f"#ff{shade:02x}{shade:02x}", corner_radius=8)
            cell.grid(row=rr, column=cc, sticky="nsew", padx=4, pady=4)
            customtkinter.CTkLabel(cell, text=f"{zone}\n{v:.2f} dtk\n{v / total * 100:.0f}%",
                                   font=("Helvetica", mid, "bold"), text_color="black").pack(expand=True)
        customtkinter.CTkLabel(col, text="A–D = kuadran gambar soal, sama dengan posisi blok",
                               font=("Helvetica", int(mid * 0.8)), text_color="gray60").pack(pady=(0, 10))

    # ------------------------------------------------------------ IMU
    def _build_research_imu_page(self):
        d = self._research_data
        pf, body, H, mid = self._research_page_frame("Hasil IMU")
        imu = d.get("imu")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=1)
        if imu is None:
            customtkinter.CTkLabel(body, text="IMU tidak aktif pada sesi ini.", text_color=WARN_COLOR,
                                   font=("Helvetica", mid)).grid(row=1, column=0)
            self._research_page_buttons(pf, H, "imu")
            return pf

        results = d["results"]
        names = [f"Soal {r['index'] + 1} · {r['variant']}" for r in results]
        holder = customtkinter.CTkFrame(body, fg_color="transparent")
        holder.grid(row=1, column=0, sticky="nsew")
        holder.grid_columnconfigure(0, weight=1)
        holder.grid_rowconfigure(0, weight=1)
        views = {}

        def show(name):
            for v in views.values():
                v.grid_remove()
            if name not in views:
                r = results[names.index(name)]
                views[name] = self._research_imu_view(holder, r, imu_summary(r, imu), mid)
            views[name].grid(row=0, column=0, sticky="nsew")

        tabs = customtkinter.CTkSegmentedButton(body, values=names, command=show,
                                                font=("Helvetica", mid, "bold"))
        tabs.grid(row=0, column=0, pady=(0, 8))
        tabs.set(names[0])
        show(names[0])

        notes = []
        if d.get("device_problems"):
            notes.append("Hitungan mungkin tidak lengkap: " + "; ".join(d["device_problems"]))
        if d.get("uncalibrated"):
            notes.append("Sisi diagonal belum dikalibrasi sempat dipakai (state 0): "
                         + ", ".join(d["uncalibrated"]))
        if notes:
            customtkinter.CTkLabel(body, text="\n".join(notes), text_color=WARN_COLOR, justify="left",
                                   font=("Helvetica", mid)).grid(row=2, column=0, sticky="w", pady=(4, 0))
        self._research_page_buttons(pf, H, "imu")
        return pf

    def _research_imu_view(self, parent, r, s, mid):
        f = customtkinter.CTkFrame(parent, corner_radius=12)
        f.grid_columnconfigure(0, weight=1)
        f.grid_rowconfigure(3, weight=1)
        customtkinter.CTkLabel(f, text=status_text(r), font=("Helvetica", mid)).grid(row=0, column=0, pady=(10, 4))
        if s is None:
            customtkinter.CTkLabel(f, text="Soal belum dikerjakan", text_color=WARN_COLOR,
                                   font=("Helvetica", mid)).grid(row=1, column=0, pady=20)
            return f

        # tabel per blok
        tbl = customtkinter.CTkFrame(f, fg_color="transparent")
        tbl.grid(row=1, column=0, pady=4)
        keys = list(s["blocks"])
        for c, h in enumerate(["", *[f"Blok {k}" for k in keys], "Total"]):
            customtkinter.CTkLabel(tbl, text=h, font=("Helvetica", mid, "bold")).grid(row=0, column=c, padx=18)
        for i, (name, key, unit) in enumerate((("Flip (kali)", "flips", ""), ("Rotasi (per 90°)", "rots", ""),
                                               ("Total derajat rotasi", "deg", "°")), start=1):
            customtkinter.CTkLabel(tbl, text=name, font=("Helvetica", mid, "bold")).grid(
                row=i, column=0, sticky="w", padx=18)
            vals = [s["blocks"][k][key] for k in keys] + [s[key]]
            for c, v in enumerate(vals, start=1):
                customtkinter.CTkLabel(tbl, text=f"{v}{unit}",
                                       font=("Helvetica", mid, "bold" if c == len(vals) else "normal")).grid(
                    row=i, column=c)

        # pola awal -> akhir -> goal
        if s["goal"]:
            verdict = "✓ pola akhir = goal" if s["reached"] else "✗ pola akhir belum sama dengan goal"
        else:
            verdict = "goal tidak diketahui"
        customtkinter.CTkLabel(
            f, text=f"Pola awal {s['start'] or '-'}   →   pola akhir {s['end'] or '-'}   ·   "
                    f"goal {s['goal'] or '-'}   {verdict}",
            text_color=OK_COLOR if s["reached"] else BAD_COLOR,
            font=("Helvetica", mid, "bold")).grid(row=2, column=0, pady=(8, 4))

        # runtutan langkah (bisa di-scroll)
        box = customtkinter.CTkTextbox(f, font=("Consolas", mid), wrap="none")
        box.grid(row=3, column=0, sticky="nsew", padx=16, pady=(4, 12))
        box.insert("end", "\n".join(sequence_lines(s)))
        box.configure(state="disabled")
        return f
