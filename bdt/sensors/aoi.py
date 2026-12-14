AOI_NAMES = ("AOI1", "AOI2", "B1", "B2", "B3", "B4")
ZONES = {"AOI1": "Timer", "B1": "A", "B2": "B", "B3": "C", "B4": "D"}


def build_rects(screen_w, screen_h):
    """AOI1/AOI2 = dua belahan layar (kiri: stopwatch, kanan: soal).

    B1-B4 membagi AOI2 menjadi empat kuadran SAMA BESAR lewat titik tengah AOI2
    (1920x1080 -> masing-masing 480x540), sehingga B1 + B2 + B3 + B4 = AOI2:
        B1 kiri-atas, B2 kanan-atas, B3 kiri-bawah, B4 kanan-bawah.
    Gambar soal diletakkan di tengah AOI2 (layout tes), jadi garis silang gambar
    berimpit dengan batas kuadran.
    """
    half = screen_w // 2
    mx = half + (screen_w - half) // 2
    my = screen_h // 2
    return {
        "AOI1": (0, 0, half, screen_h),
        "AOI2": (half, 0, screen_w, screen_h),
        "B1": (half, 0, mx, my),
        "B2": (mx, 0, screen_w, my),
        "B3": (half, my, mx, screen_h),
        "B4": (mx, my, screen_w, screen_h),
    }


class AoiTracker:
    def __init__(self, screen_w, screen_h):
        self.screen_w = screen_w
        self.screen_h = screen_h
        self._rects = {}
        self._prev_ts = None
        self.dwell = {k: 0.0 for k in AOI_NAMES}
        self.level = 0                  # 0 = durasi per level tidak dicatat
        self.level_dwell = {}           # level -> {AOI: detik}
        self.visits = []
        self._visit = None
        self._level_t0 = {}

    def reset(self):
        self._prev_ts = None
        self.dwell = {k: 0.0 for k in AOI_NAMES}
        self.level = 0
        self.level_dwell = {}
        self.visits = []
        self._visit = None
        self._level_t0 = {}

    def set_level(self, level):
        """Level aktif untuk catatan per level. 0 = berhenti mencatat per level."""
        self.level = level

    def set_rects(self, rects):
        # Ganti objeknya, jangan ubah dict lama: on_gaze jalan di thread lain.
        self._rects = dict(rects)

    def on_gaze(self, ts_us, x_norm, y_norm):
        rects = self._rects
        if not rects:
            return                      # sebelum menyentuh timestamp (perilaku lama)
        prev, self._prev_ts = self._prev_ts, ts_us
        if prev is None:
            return
        dt = (ts_us - prev) / 1_000_000
        if not (0 < dt < 0.5):          # timestamp sudah maju walau dt ditolak
            return
        gx = x_norm * self.screen_w
        gy = y_norm * self.screen_h
        level = self.level
        zone = None                                         # BARU
        for name, (x1, y1, x2, y2) in rects.items():
            if x1 <= gx < x2 and y1 <= gy < y2:
                self.dwell[name] += dt
                zone = ZONES.get(name, zone)                # BARU
                if level > 0:
                    row = self.level_dwell.get(level)
                    if row is None:
                        row = self.level_dwell[level] = {k: 0.0 for k in AOI_NAMES}
                    row[name] += dt
        if level > 0 and zone is not None:                  # BARU
            self._track_visit(level, zone, ts_us, dt)
            
    def _track_visit(self, level, zone, ts_us, dt):
        """Sampel berurutan di zona yang sama digabung jadi satu kunjungan.

        Dipanggil dari thread eye tracker; hanya fungsi ini yang mengubah visits/_visit.
        Pergantian level ikut menutup kunjungan, jadi aman walau set_level dipanggil dari thread lain.
        """
        start_us = ts_us - dt * 1_000_000           # sampel sebelumnya = awal kunjungan
        t0 = self._level_t0.setdefault(level, start_us)
        v = self._visit
        if v is not None and v["level"] == level and v["zone"] == zone:
            v["dur_s"] += dt
            return
        if v is not None:
            self.visits.append(v)
        self._visit = {"level": level, "zone": zone, "t_ms": round((start_us - t0) / 1000), "dur_s": dt}

    def snapshot_visits(self):
        """Urutan kunjungan zona (termasuk yang masih berjalan): [{level, zone, t_ms, dur_s}]."""
        out = list(self.visits)
        if self._visit is not None:
            out.append(dict(self._visit))
        return out
            
    def snapshot(self):
        return dict(self.dwell)

    def snapshot_levels(self):
        """{level: {AOI: detik}} untuk level yang pernah tercatat."""
        return {lvl: dict(row) for lvl, row in list(self.level_dwell.items())}