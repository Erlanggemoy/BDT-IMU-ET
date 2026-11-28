"""Dialog pra-tes: Camera Settings (brightness/zoom/orientasi) dan Detection Check (cek balok, flip/rotasi, tuning)."""
import math

import customtkinter
from PIL import Image

from camera_settings import camera_settings, CAMERA_DEFAULTS, DETECT_DEFAULTS, save_camera_settings
from config import IMU_PORT
from imu_receiver import face_name as imu_face_name
from rotation_tracker import BlockRotationTracker, DIAG_CYCLE


#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Camera Settings Dialog

class CameraSettingsDialog(customtkinter.CTkToplevel):
    """Setelan kamera (brightness, zoom, orientasi) dengan preview langsung sebelum tes dimulai."""
    PREVIEW_W, PREVIEW_H = 400, 300

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self._after_id = None
        self._preview_img = None
        self.title("Camera Settings")
        self.geometry("440x740")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.transient(app)
        self.grid_columnconfigure(0, weight=1)

        self.preview = customtkinter.CTkLabel(self, text="", width=self.PREVIEW_W, height=self.PREVIEW_H)
        self.preview.grid(row=0, column=0, padx=20, pady=(20, 5))
        self.status = customtkinter.CTkLabel(self, text="", font=("Helvetica", 14))
        self.status.grid(row=1, column=0, padx=20, pady=(0, 10))

        # Brightness
        self.lbl_brightness = customtkinter.CTkLabel(self, text="", font=("Helvetica", 16))
        self.lbl_brightness.grid(row=2, column=0, padx=20, pady=(5, 0), sticky="w")
        self.sl_brightness = customtkinter.CTkSlider(
            self, from_=-100, to=100, number_of_steps=200, command=self._on_brightness)
        self.sl_brightness.grid(row=3, column=0, padx=20, pady=(0, 10), sticky="ew")

        # Zoom
        self.lbl_zoom = customtkinter.CTkLabel(self, text="", font=("Helvetica", 16))
        self.lbl_zoom.grid(row=4, column=0, padx=20, pady=(5, 0), sticky="w")
        self.sl_zoom = customtkinter.CTkSlider(
            self, from_=1.0, to=3.0, number_of_steps=20, command=self._on_zoom)
        self.sl_zoom.grid(row=5, column=0, padx=20, pady=(0, 10), sticky="ew")

        # Orientation
        customtkinter.CTkLabel(self, text="Orientation", font=("Helvetica", 16)).grid(
            row=6, column=0, padx=20, pady=(5, 0), sticky="w")
        self.seg_rotation = customtkinter.CTkSegmentedButton(
            self, values=["0°", "90°", "180°", "270°"], command=self._on_rotation)
        self.seg_rotation.grid(row=7, column=0, padx=20, pady=(0, 8), sticky="ew")
        self.var_flip_h = customtkinter.BooleanVar(value=False)
        self.var_flip_v = customtkinter.BooleanVar(value=False)
        customtkinter.CTkCheckBox(self, text="Mirror (horizontal)", variable=self.var_flip_h,
                                  command=self._on_flip).grid(row=8, column=0, padx=20, pady=2, sticky="w")
        customtkinter.CTkCheckBox(self, text="Flip (vertical)", variable=self.var_flip_v,
                                  command=self._on_flip).grid(row=9, column=0, padx=20, pady=2, sticky="w")

        customtkinter.CTkLabel(
            self, justify="left", wraplength=390, text_color="gray70",
            text="Tip: green boxes are detected blocks. Adjust until all 4 faces are read "
                 "(red faces must look dark, white faces bright). Orientation must match the table "
                 "as the player sees it."
        ).grid(row=10, column=0, padx=20, pady=(10, 5), sticky="w")

        buttons = customtkinter.CTkFrame(self, fg_color="transparent")
        buttons.grid(row=11, column=0, padx=20, pady=(5, 15), sticky="ew")
        buttons.grid_columnconfigure((0, 1), weight=1)
        customtkinter.CTkButton(buttons, text="Reset", fg_color="gray30", hover_color="gray40",
                                command=self.reset).grid(row=0, column=0, padx=(0, 5), sticky="ew")
        customtkinter.CTkButton(buttons, text="Save & Close",
                                command=self.close).grid(row=0, column=1, padx=(5, 0), sticky="ew")

        self._sync_widgets()
        self._refresh()
        self.after(200, self.lift)

    # ---- sinkronisasi widget <-> camera_settings ----
    def _sync_widgets(self):
        s = camera_settings
        self.sl_brightness.set(s["brightness"])
        self.sl_zoom.set(s["zoom"])
        self.seg_rotation.set(f"{s['rotation']}°")
        self.var_flip_h.set(s["flip_h"])
        self.var_flip_v.set(s["flip_v"])
        self.lbl_brightness.configure(text=f"Brightness: {s['brightness']:+d}")
        self.lbl_zoom.configure(text=f"Zoom: {s['zoom']:.1f}x")

    def _on_brightness(self, value):
        camera_settings["brightness"] = int(round(value))
        self.lbl_brightness.configure(text=f"Brightness: {camera_settings['brightness']:+d}")

    def _on_zoom(self, value):
        camera_settings["zoom"] = round(float(value), 1)
        self.lbl_zoom.configure(text=f"Zoom: {camera_settings['zoom']:.1f}x")

    def _on_rotation(self, value):
        camera_settings["rotation"] = int(str(value).replace("°", ""))

    def _on_flip(self):
        camera_settings["flip_h"] = bool(self.var_flip_h.get())
        camera_settings["flip_v"] = bool(self.var_flip_v.get())

    def reset(self):
        camera_settings.update(CAMERA_DEFAULTS)
        self._sync_widgets()

    # ---- preview langsung dari streaming() ----
    def _refresh(self):
        try:
            if not self.winfo_exists():
                return
            frame = self.app.cam_preview_frame
            if frame is not None:
                h, w = frame.shape[:2]
                scale = min(self.PREVIEW_W / w, self.PREVIEW_H / h)
                size = (max(1, int(w * scale)), max(1, int(h * scale)))
                img = Image.fromarray(frame).resize(size, Image.Resampling.BILINEAR)
                self._preview_img = customtkinter.CTkImage(light_image=img, size=size)
                self.preview.configure(image=self._preview_img)
            found, read = self.app.cam_stats
            self.status.configure(text=f"Blocks detected: {found}   |   Faces read: {read}")
            self._after_id = self.after(100, self._refresh)
        except Exception:
            pass  # dialog sedang ditutup

    def close(self):
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        save_camera_settings()
        self.app.cam_dialog = None
        self.destroy()


#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>> Detection Check Dialog

FACE_NAMES = {0: "unreadable", 1: "Red", 2: "White", 3: "Diag (light BL)", 4: "Diag (light TL)",
              5: "Diag (light TR)", 6: "Diag (light BR)"}
OK_COLOR, BAD_COLOR, DIM_COLOR, WARN_COLOR = "#2ecc71", "#e74c3c", "gray70", "#f1c40f"


def blocks_form_square(points):
    """Sama dengan syarat di pipeline: 4 balok, empat jarak terpendek (sisi persegi) selisihnya < 100 px."""
    if len(points) != 4:
        return False
    lens = sorted(math.hypot(points[i][0] - points[j][0], points[i][1] - points[j][1])
                  for i in range(4) for j in range(i + 1, 4))
    return all(abs(lens[i] - lens[j]) < 100 for i in range(4) for j in range(i + 1, 4))


def describe_tracker_event(ev):
    _, _, tid, old, new, kind = ev
    o, n = FACE_NAMES.get(old, "?"), FACE_NAMES.get(new, "?")
    if kind == "rotate":
        step = (DIAG_CYCLE.index(new) - DIAG_CYCLE.index(old)) % 4
        how = {1: "90 deg CW", 2: "180 deg", 3: "90 deg CCW"}[step]
        return f"Block #{tid}: {o} -> {n}  (rotate {how})"
    if kind == "flip":
        return f"Block #{tid}: {o} -> {n}  (flip)"
    return f"Block #{tid}: lifted, same face ({o})  (lift, no visible change)"



def describe_imu_move(m):
    if m["kind"] == "flip":
        return f"{m['key']}: FLIP {imu_face_name(m['old'])} -> {imu_face_name(m['new'])}"
    return f"{m['key']}: rotasi"


class DetectionCheckDialog(customtkinter.CTkToplevel):
    """Cek deteksi balok dan tes deteksi flip/rotasi sebelum tes dimulai, plus penyetel ambang deteksi."""
    PREVIEW_W, PREVIEW_H = 400, 300

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self._after_id = None
        self._preview_img = None
        self.title("Detection Check")
        self.use_imu = app.imu is not None      # tab Flip / Rotation bersumber dari IMU
        self.geometry("440x790" if self.use_imu else "440x730")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.transient(app)
        self.grid_columnconfigure(0, weight=1)

        self.preview = customtkinter.CTkLabel(self, text="", width=self.PREVIEW_W, height=self.PREVIEW_H)
        self.preview.grid(row=0, column=0, padx=20, pady=(15, 5))
        self.verdict = customtkinter.CTkLabel(self, text="", font=("Helvetica", 18, "bold"))
        self.verdict.grid(row=1, column=0, padx=20, pady=(0, 8))

        tabs = customtkinter.CTkTabview(self, width=400, height=360 if self.use_imu else 300)
        tabs.grid(row=2, column=0, padx=20, pady=(0, 10), sticky="nsew")
        tab_blocks = tabs.add("Blocks")
        tab_motion = tabs.add("Flip / Rotation")
        tab_tuning = tabs.add("Tuning")

        # ---- Tab Blocks: checklist + daftar deteksi ----
        self.check_labels = []
        for i in range(4):
            lbl = customtkinter.CTkLabel(tab_blocks, text="", anchor="w", font=("Helvetica", 15))
            lbl.grid(row=i, column=0, padx=10, pady=1, sticky="w")
            self.check_labels.append(lbl)
        self.lbl_detections = customtkinter.CTkLabel(
            tab_blocks, text="", anchor="w", justify="left", font=("Helvetica", 13), text_color=DIM_COLOR)
        self.lbl_detections.grid(row=4, column=0, padx=10, pady=(10, 0), sticky="w")

        # ---- Tab Flip / Rotation: tes langsung ----
        if self.use_imu:
            self._build_imu_motion_tab(tab_motion)
        else:
            customtkinter.CTkLabel(
                tab_motion, anchor="w", justify="left", wraplength=370, text_color=DIM_COLOR,
                font=("Helvetica", 12),
                text="Move blocks like a player would: rotate 90 deg, flip to another face, or lift and put back. "
                     "Each action should show up below. (Lift* = block lifted but top face unchanged; may also be "
                     "a flip to an identical face.)"
            ).grid(row=0, column=0, padx=10, pady=(0, 6), sticky="w")
            self.lbl_counters = customtkinter.CTkLabel(tab_motion, text="", anchor="w", font=("Helvetica", 16, "bold"))
            self.lbl_counters.grid(row=1, column=0, padx=10, pady=2, sticky="w")
            self.lbl_tracked = customtkinter.CTkLabel(tab_motion, text="", anchor="w", font=("Helvetica", 13))
            self.lbl_tracked.grid(row=2, column=0, padx=10, pady=2, sticky="w")
            self.lbl_events = customtkinter.CTkLabel(
                tab_motion, text="", anchor="w", justify="left", font=("Helvetica", 13), text_color=DIM_COLOR)
            self.lbl_events.grid(row=3, column=0, padx=10, pady=(6, 6), sticky="w")
            customtkinter.CTkButton(tab_motion, text="Reset counters", fg_color="gray30", hover_color="gray40",
                                    command=self.reset_counters).grid(row=4, column=0, padx=10, pady=4, sticky="w")

        # ---- Tab Tuning ----
        self.lbl_conf, self.sl_conf = self._slider_row(
            tab_tuning, 0, 0.30, 0.95, 13, self._on_conf,
            "Higher = fewer false blocks, but a real block may be missed.")
        self.lbl_stable, self.sl_stable = self._slider_row(
            tab_tuning, 1, 2, 15, 13, self._on_stable,
            "Frames a face must stay the same before a rotation/flip counts. Higher = fewer false counts, slower response.")
        self.lbl_lift, self.sl_lift = self._slider_row(
            tab_tuning, 2, 5, 40, 35, self._on_lift,
            "Box size change treated as 'lifted'. Lower = more sensitive.")
        customtkinter.CTkButton(tab_tuning, text="Reset defaults", fg_color="gray30", hover_color="gray40",
                                command=self.reset_tuning).grid(row=9, column=0, padx=10, pady=(8, 0), sticky="w")

        customtkinter.CTkButton(self, text="Save & Close", command=self.close).grid(
            row=3, column=0, padx=20, pady=(0, 15), sticky="ew")

        self._sync_tuning()
        self._refresh()
        self.after(200, self.lift)

    # ---- tuning ----
    def _slider_row(self, parent, idx, lo, hi, steps, command, hint):
        lbl = customtkinter.CTkLabel(parent, text="", anchor="w", font=("Helvetica", 15))
        lbl.grid(row=idx * 3, column=0, padx=10, pady=(4, 0), sticky="w")
        sl = customtkinter.CTkSlider(parent, from_=lo, to=hi, number_of_steps=steps, command=command, width=360)
        sl.grid(row=idx * 3 + 1, column=0, padx=10, pady=(0, 0), sticky="w")
        customtkinter.CTkLabel(parent, text=hint, anchor="w", justify="left", wraplength=370,
                               text_color=DIM_COLOR, font=("Helvetica", 12)).grid(
            row=idx * 3 + 2, column=0, padx=10, pady=(0, 4), sticky="w")
        return lbl, sl

    def _sync_tuning(self):
        s = camera_settings
        self.sl_conf.set(s["conf"])
        self.sl_stable.set(s["stable_frames"])
        self.sl_lift.set(round(s["lift_ratio"] * 100))
        self.lbl_conf.configure(text=f"Detection confidence: {s['conf']:.2f}")
        self.lbl_stable.configure(text=f"Stable frames: {s['stable_frames']}")
        self.lbl_lift.configure(text=f"Lift sensitivity: {round(s['lift_ratio'] * 100)}%")

    def _on_conf(self, value):
        camera_settings["conf"] = round(float(value), 2)
        self.lbl_conf.configure(text=f"Detection confidence: {camera_settings['conf']:.2f}")

    def _on_stable(self, value):
        camera_settings["stable_frames"] = int(round(value))
        self.lbl_stable.configure(text=f"Stable frames: {camera_settings['stable_frames']}")

    def _on_lift(self, value):
        camera_settings["lift_ratio"] = round(int(round(value)) / 100, 2)
        self.lbl_lift.configure(text=f"Lift sensitivity: {round(camera_settings['lift_ratio'] * 100)}%")

    def reset_tuning(self):
        camera_settings.update(DETECT_DEFAULTS)
        self._sync_tuning()

    def _build_imu_motion_tab(self, tab):
        """Tab Flip / Rotation bersumber dari blok IMU (bukan kamera)."""
        self.lbl_imu_status = customtkinter.CTkLabel(tab, text="", anchor="w", justify="left",
                                                     font=("Helvetica", 14, "bold"))
        self.lbl_imu_status.grid(row=0, column=0, padx=10, pady=(0, 2), sticky="w")
        customtkinter.CTkLabel(
            tab, anchor="w", justify="left", wraplength=370, text_color=DIM_COLOR, font=("Helvetica", 12),
            text="Putar atau balik blok seperti pemain. Tiap aksi harus muncul di bawah."
        ).grid(row=1, column=0, padx=10, pady=(0, 4), sticky="w")
        self.lbl_counters = customtkinter.CTkLabel(tab, text="", anchor="w", font=("Helvetica", 16, "bold"))
        self.lbl_counters.grid(row=2, column=0, padx=10, pady=2, sticky="w")
        self.lbl_tracked = customtkinter.CTkLabel(tab, text="", anchor="w", justify="left", font=("Helvetica", 13))
        self.lbl_tracked.grid(row=3, column=0, padx=10, pady=2, sticky="w")
        self.lbl_events = customtkinter.CTkLabel(
            tab, text="", anchor="w", justify="left", font=("Helvetica", 13), text_color=DIM_COLOR)
        self.lbl_events.grid(row=4, column=0, padx=10, pady=(6, 6), sticky="w")
        row = customtkinter.CTkFrame(tab, fg_color="transparent")
        row.grid(row=5, column=0, padx=10, pady=4, sticky="w")
        customtkinter.CTkButton(row, text="Reset counters", fg_color="gray30", hover_color="gray40",
                                command=self.reset_counters).grid(row=0, column=0, padx=(0, 8))
        customtkinter.CTkButton(row, text="Calibrate IMU", fg_color="gray30", hover_color="gray40",
                                command=self.app.calibrate_imu).grid(row=0, column=1)

    def reset_counters(self):
        if self.use_imu:
            self.app.imu.reset_counts()
            return
        self.app.check_tracker = BlockRotationTracker(
            stable_frames=camera_settings["stable_frames"], lift_area_ratio=camera_settings["lift_ratio"])

    # ---- refresh langsung ----
    def _refresh(self):
        try:
            if not self.winfo_exists():
                return
            self._update_preview()
            self._update_blocks_tab()
            self._update_motion_tab()
            self._after_id = self.after(100, self._refresh)
        except Exception:
            pass  # dialog sedang ditutup

    def _update_preview(self):
        frame = self.app.cam_preview_frame
        if frame is None:
            return
        h, w = frame.shape[:2]
        scale = min(self.PREVIEW_W / w, self.PREVIEW_H / h)
        size = (max(1, int(w * scale)), max(1, int(h * scale)))
        img = Image.fromarray(frame).resize(size, Image.Resampling.BILINEAR)
        self._preview_img = customtkinter.CTkImage(light_image=img, size=size)
        self.preview.configure(image=self._preview_img)

    def _update_blocks_tab(self):
        blocks = list(self.app.cam_blocks)
        found = len(blocks)
        read = sum(1 for b in blocks if b[2] != 0)
        square = blocks_form_square([(b[0], b[1]) for b in blocks])
        mp_ok = self.app.mp_hands_detector is not None
        hand_seen = bool(self.app.hand_points)

        checks = [
            (found == 4, f"Blocks detected: {found}/4"),
            (found > 0 and read == found, f"Faces readable: {read}/{found}"),
            (square, "Blocks form a square" if found == 4 else "Blocks form a square (need 4 blocks)"),
        ]
        for lbl, (ok, text) in zip(self.check_labels[:3], checks):
            lbl.configure(text=("[OK]  " if ok else "[ ! ]  ") + text, text_color=OK_COLOR if ok else BAD_COLOR)
        if not mp_ok:
            self.check_labels[3].configure(text="[ - ]  Hand tracking unavailable (lift detection limited)",
                                           text_color=DIM_COLOR)
        else:
            self.check_labels[3].configure(
                text="[OK]  Hand tracking: hand in view" if hand_seen else "[ - ]  Hand tracking: no hand in view",
                text_color=OK_COLOR if hand_seen else DIM_COLOR)

        if all(ok for ok, _ in checks):
            self.verdict.configure(text="READY: blocks detected and readable", text_color=OK_COLOR)
        else:
            reason = next(t for ok, t in checks if not ok)
            self.verdict.configure(text=f"NOT READY: {reason}", text_color=BAD_COLOR)

        lines = []
        for i, (cx, cy, state, *_rest) in enumerate(sorted(blocks, key=lambda b: (b[0], b[1]))):
            conf = _rest[-1] if _rest else 0.0
            note = "" if state else "   <- check lighting / brightness / hand"
            lines.append(f"#{i + 1} at ({cx},{cy})  {FACE_NAMES.get(state, '?')}  conf {conf:.2f}{note}")
        self.lbl_detections.configure(text="\n".join(lines) if lines else "No blocks detected.")

    def _update_imu_motion_tab(self):
        imu = self.app.imu
        st, snap = imu.poll(), imu.snapshot()
        if imu.error:
            status, color = f"IMU: gagal membuka port {IMU_PORT}", BAD_COLOR
        elif st["known"] == 0:
            status, color = "IMU: belum ada paket masuk", BAD_COLOR
        else:
            status = f"IMU: {st['online']}/{st['expected']} blok online, {st['ready']} sisi terbaca"
            full = st["online"] >= st["expected"] and st["ready"] >= st["expected"]
            color = OK_COLOR if full else (WARN_COLOR if st["online"] > 0 else BAD_COLOR)
        if self.app._imu_hint:
            status += f"\n{self.app._imu_hint}"
        self.lbl_imu_status.configure(text=status, text_color=color)
        self.lbl_counters.configure(text=f"Rotasi: {snap['rots']}   Flip: {snap['flips']}")
        lines = []
        for b in snap["blocks"]:
            if b["face"] is None:
                state = "sisi belum terbaca"
            else:
                state = f"sisi {imu_face_name(b['face'])}, state {b['code']}"
            motion = "-" if b["stable"] is None else ("diam" if b["stable"] else "bergerak")
            lines.append(f"{b['key']}  {'online' if b['online'] else 'OFFLINE'}  {state}  {motion}"
                         f"  (R:{b['rots']} F:{b['flips']})")
        self.lbl_tracked.configure(text="\n".join(lines) if lines else "Belum ada blok terdeteksi.")
        recent = [describe_imu_move(m) for m in reversed(snap["moves"])]
        self.lbl_events.configure(text="\n".join(recent) if recent else "Belum ada kejadian.")

    def _update_motion_tab(self):
        if self.use_imu:
            self._update_imu_motion_tab()
            return
        tr = self.app.check_tracker
        if tr is None:
            return
        tot = tr.summary()
        self.lbl_counters.configure(
            text=f"Rotations: {tot['rotations']} ({tot['degrees']} deg)   Flips: {tot['flips']}   Lifts*: {tot['hidden']}")
        tracked = []
        for tid, t in sorted(tr.tracks.items()):
            name = FACE_NAMES.get(t["state"], "...") if t["state"] else "..."
            tracked.append(f"#{tid} {name}" + (" (in hand)" if t["ep"] is not None else ""))
        self.lbl_tracked.configure(text="Tracked: " + ("  |  ".join(tracked) if tracked else "none"))
        recent = [describe_tracker_event(ev) for ev in reversed(tr.events[-6:])]
        self.lbl_events.configure(text="\n".join(recent) if recent else "No events yet.")

    def close(self):
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        save_camera_settings()
        self.app.check_dialog = None
        self.app.check_tracker = None
        self.destroy()
