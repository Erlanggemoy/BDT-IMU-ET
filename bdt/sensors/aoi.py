import time
from collections import deque

AOI_NAMES = ("AOI1", "AOI2", "B1", "B2", "B3", "B4")
ZONES = {"AOI1": "Timer", "B1": "A", "B2": "B", "B3": "C", "B4": "D"}
AOI_OF_ZONE = {"Timer": ("AOI1",), "A": ("AOI2", "B1"), "B": ("AOI2", "B2"),
               "C": ("AOI2", "B3"), "D": ("AOI2", "B4")}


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
        self._level_t0 = {}             # level -> jam PC (detik) saat level dimulai
        self._level_end = {}            # level -> jam PC saat level selesai (lihat end_level)
        self._level_off = {}            # level -> selisih jam terbaik selama level itu
        self._clock = deque(maxlen=200) # selisih jam PC - jam eye tracker, sampel terbaru

    def reset(self):
        self._prev_ts = None
        self.dwell = {k: 0.0 for k in AOI_NAMES}
        self.level = 0
        self.level_dwell = {}
        self.visits = []
        self._visit = None
        self._level_t0 = {}
        self._level_end = {}
        self._level_off = {}

    def set_level(self, level, now=None):
        """Level aktif untuk catatan per level. 0 = berhenti mencatat per level.

        now = jam PC saat level dimulai, yaitu detik 0 untuk t_ms kunjungan. Beri nilai yang sama
        ke ImuReceiver.set_level supaya detik 0 tatapan dan IMU berimpit.
        """
        if level > 0:
            self._level_t0[level] = time.time() if now is None else now     # sebelum level aktif
            self._level_end.pop(level, None)
            self._level_off.pop(level, None)
        self.level = level

    def end_level(self, level, t):
        """Level selesai pada jam PC t: tatapan sesudahnya tidak ikut dihitung.

        Selesai baru diketahui sesaat kemudian (timer memeriksa tiap 50 ms), jadi kelebihannya dipotong
        saat snapshot_visits / snapshot_levels. Data mentah tidak diubah karena ditulis thread lain.
        """
        self._level_end[level] = t

    def _end_ms(self, level):
        end = self._level_end.get(level)
        return None if end is None else round((end - self._level_t0.get(level, 0.0)) * 1000)

    def sync_clock(self, ts_us, now):
        """Cocokkan jam eye tracker (mikrodetik) dengan jam PC. Dipanggil untuk setiap sampel.

        Selisih TERKECIL dipakai karena keterlambatan callback hanya bisa memperbesar selisih. Satu
        selisih dipakai untuk seluruh level, supaya kunjungan di awal tidak bertumpuk.
        """
        self._clock.append(now - ts_us / 1_000_000)
        level = self.level
        if level > 0:
            self._level_off[level] = min(self._level_off.get(level, float("inf")), min(self._clock))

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
            self._track_visit(level, zone, prev, ts_us, dt)

    def _track_visit(self, level, zone, start_us, end_us, dt):
        """Sampel berurutan di zona yang sama digabung jadi satu kunjungan.

        Bila tatapan sempat keluar layar atau hilang, kunjungan baru dibuat walau zonanya sama,
        sehingga jeda "di luar monitor" berada di waktu yang benar.

        Dipanggil dari thread eye tracker; hanya fungsi ini yang mengubah visits/_visit.
        Pergantian level ikut menutup kunjungan, jadi aman walau set_level dipanggil dari thread lain.
        """
        v = self._visit
        if v is not None and v["level"] == level and v["zone"] == zone and v["end_us"] == start_us:
            v["dur_s"] += dt
            v["end_us"] = end_us
            return
        if v is not None:
            self.visits.append(v)
        self._visit = {"level": level, "zone": zone, "start_us": start_us, "dur_s": dt, "end_us": end_us}

    def snapshot_visits(self):
        """Urutan kunjungan zona (termasuk yang masih berjalan): [{level, zone, t_ms, dur_s}].

        t_ms dihitung dari saat level dimulai (sama dengan t_ms di log IMU). Dipotong di end_level.
        """
        out = []
        for v in self._all_visits():
            lebih = self._excess_s(v)
            if lebih < v["dur_s"]:
                out.append(dict(v, dur_s=v["dur_s"] - lebih) if lebih else v)
        return out

    def _all_visits(self):
        """Semua kunjungan (belum dipotong) dengan t_ms = jam PC awal kunjungan - mulai level."""
        out = [dict(v) for v in list(self.visits) + ([self._visit] if self._visit is not None else [])]
        for v in out:
            pc = v["start_us"] / 1_000_000 + self._level_off.get(v["level"], 0.0)
            v["t_ms"] = max(round((pc - self._level_t0.get(v["level"], 0.0)) * 1000), 0)
        return out

    def _excess_s(self, v):
        """Detik dari satu kunjungan yang terjadi setelah level selesai."""
        end = self._end_ms(v["level"])
        if end is None:
            return 0.0
        return min(max(v["t_ms"] / 1000 + v["dur_s"] - end / 1000, 0.0), v["dur_s"])

    def snapshot(self):
        return dict(self.dwell)

    def snapshot_levels(self):
        """{level: {AOI: detik}} untuk level yang pernah tercatat. Dipotong di end_level."""
        out = {lvl: dict(row) for lvl, row in list(self.level_dwell.items())}
        for v in self._all_visits():
            lebih = self._excess_s(v)
            if lebih and v["level"] in out:
                for name in AOI_OF_ZONE[v["zone"]]:
                    out[v["level"]][name] = max(out[v["level"]][name] - lebih, 0.0)
        return out