AOI_NAMES = ("AOI1", "AOI2", "B1", "B2", "B3", "B4")


def build_rects(screen_w, screen_h, image_rect):
    """AOI1/AOI2 = dua belahan layar (kiri: stopwatch, kanan: soal).

    B1-B4 membagi SELURUH AOI2 menjadi empat bagian lewat titik tengah gambar soal (garis silang
    hitam pada gambar), sehingga B1 + B2 + B3 + B4 = AOI2:
        B1 kiri-atas, B2 kanan-atas, B3 kiri-bawah, B4 kanan-bawah.
    Titik tengah dijaga tetap di dalam AOI2 agar tidak ada bagian yang lebarnya negatif.
    """
    half = screen_w // 2
    x1, y1, x2, y2 = image_rect
    mx = min(max((x1 + x2) // 2, half), screen_w)
    my = min(max((y1 + y2) // 2, 0), screen_h)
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

    def reset(self):
        self._prev_ts = None
        self.dwell = {k: 0.0 for k in AOI_NAMES}
        self.level = 0
        self.level_dwell = {}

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
        for name, (x1, y1, x2, y2) in rects.items():
            if x1 <= gx < x2 and y1 <= gy < y2:
                self.dwell[name] += dt
                if level > 0:
                    row = self.level_dwell.get(level)
                    if row is None:
                        row = self.level_dwell[level] = {k: 0.0 for k in AOI_NAMES}
                    row[name] += dt

    def snapshot(self):
        return dict(self.dwell)

    def snapshot_levels(self):
        """{level: {AOI: detik}} untuk level yang pernah tercatat."""
        return {lvl: dict(row) for lvl, row in list(self.level_dwell.items())}