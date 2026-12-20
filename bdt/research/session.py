"""Logika mode riset (tanpa GUI, waktu selalu diberikan dari luar sehingga mudah dites).

Skenario (default dari .env, lihat parse_levels / parse_time_limits):
  acuan     : operator menyusun blok sesuai initial pattern lalu menyimpannya (set_reference).
              Yang disimpan per blok: sisi atas, state (harus putih) dan Euler.
  cek awal  : semua blok cocok dengan acuan (lihat check_block)
  soal 1    : varian pertama (mis. 1b), batas waktu 30 dtk -> selesai / timeout
  reset     : gambar soal disembunyikan; lolos bila semua blok cocok dengan acuan dan stabil selama
              hold_s, atau operator menekan tombol cadangan (dicatat sebagai reset manual)
  soal 2    : varian kedua (mis. 5b), batas waktu 90 dtk -> selesai / timeout
  selesai

Soal dinyatakan selesai oleh IMU: keempat blok terbaca sama dengan kunci jawaban (lihat
ImuTracker.solved_at). Peserta tidak boleh menukar posisi blok, karena IMU mengenali blok dari ID.

Skip tidak ada di mode riset. Hitung mundur sebelum tiap soal diurus GUI; modul ini hanya
menentukan kapan soal boleh dimulai.

Initial pattern bukan sekadar "atas putih semua": sisi samping juga harus menghadap arah tertentu
(mis. sisi merah blok A dan B ke arah jauh, blok C dan D ke arah peserta). Karena itu blok dianggap
cocok bila sisi atasnya sama dengan acuan DAN selisih orientasinya (dari Euler) di bawah toleransi.
Orientasi yang salah selalu berbeda >= 90 derajat, sehingga toleransi 45 derajat tetap aman terhadap
pergeseran heading pelan. Heading BNO055 tanpa magnetometer berawal dari arah saat blok menyala, jadi
acuan disimpan ulang bila blok restart.

Fase:
  WAIT_START -> TASK -> (RESET -> TASK)* -> DONE
"""
from dataclasses import dataclass, field

from bdt.research.orientation import angle_between

WAIT_START = "wait_start"
TASK = "soal"
RESET = "reset"
DONE = "done"

SOLVED = "selesai"
TIMEOUT = "timeout"

INITIAL_STATE = 1           # putih (label firmware IMU)
DEFAULT_LEVELS = ("1b", "5b")
DEFAULT_TIME_LIMITS = (30.0, 90.0)
DEFAULT_RESET_HOLD_S = 1.0
DEFAULT_ORIENT_TOL_DEG = 45.0


# ---------------------------------------------------------------- konfigurasi dari .env
def _strip_comment(text):
    return str(text or "").split("#", 1)[0].strip()


def parse_levels(text, default=DEFAULT_LEVELS):
    """'1b,5b' -> ('1b', '5b'). Tidak valid (format, level 1-8, varian a-d, level kembar) -> default."""
    items = [x.strip().lower() for x in _strip_comment(text).split(",") if x.strip()]
    if not items:
        return tuple(default)
    for v in items:
        if len(v) != 2 or not v[0].isdigit() or not 1 <= int(v[0]) <= 8 or v[1] not in "abcd":
            return tuple(default)
    if len({v[0] for v in items}) != len(items):     # hitungan IMU/AOI dipisah per nomor level
        return tuple(default)
    return tuple(items)


def parse_time_limits(text, n_levels, default=DEFAULT_TIME_LIMITS):
    """'30,90' -> (30.0, 90.0). Jumlah harus sama dengan jumlah soal dan semuanya > 0."""
    try:
        vals = tuple(float(x) for x in _strip_comment(text).split(",") if x.strip())
    except ValueError:
        vals = ()
    if len(vals) == n_levels and all(v > 0 for v in vals):
        return vals
    if len(default) == n_levels:
        return tuple(default)
    return tuple([float(default[-1])] * n_levels)


def parse_hold(text, default=DEFAULT_RESET_HOLD_S):
    try:
        v = float(_strip_comment(text))
    except ValueError:
        return default
    return v if v >= 0 else default


def parse_tolerance(text, default=DEFAULT_ORIENT_TOL_DEG):
    """Toleransi orientasi (derajat), 0 < x < 90; di luar rentang -> default."""
    try:
        v = float(_strip_comment(text))
    except ValueError:
        return default
    return v if 0 < v < 90 else default


# ---------------------------------------------------------------- cek blok terhadap acuan
# live: {blok: {"online", "face", "code", "euler", ...}} dari ImuTracker.live_blocks()
OK = "ok"
STATUS_TEXT = {
    OK: "OK",
    "offline": "tidak online",
    "unread": "sisi belum terbaca",
    "not_white": "belum putih",
    "wrong_face": "sisi putih tertukar",
    "no_euler": "orientasi belum terbaca",
    "stuck": "sensor macet",
    "wrong_dir": "arah hadap salah",
    "no_ref": "belum ada acuan",
}


def sensor_stuck(euler):
    """Euler tepat 0,0,0 = BNO055 tidak memberi data (nyalakan ulang blok). Tidak mungkin terjadi pada
    initial pattern: dengan sisi putih di atas, roll atau pitch selalu sekitar 90 derajat."""
    return euler is not None and not any(euler)


def reference_problems(block_keys, live):
    """Alasan initial pattern belum bisa disimpan (kosong = boleh disimpan)."""
    reasons = []
    for k in block_keys:
        b = live.get(k) or {}
        if not b.get("online"):
            reasons.append(f"{k}: tidak online")
        elif b.get("code") is None or b.get("face") is None:
            reasons.append(f"{k}: sisi belum terbaca")
        elif b.get("code") != INITIAL_STATE:
            reasons.append(f"{k}: sisi atas belum putih")
        elif b.get("euler") is None:
            reasons.append(f"{k}: orientasi (Euler) belum terbaca")
        elif sensor_stuck(b["euler"]):
            reasons.append(f"{k}: sensor macet, nyalakan ulang blok")
    return reasons


def make_reference(block_keys, live):
    """Acuan {blok: {"face", "code", "euler"}} dari keadaan langsung (sudah lolos reference_problems)."""
    return {k: {"face": live[k]["face"], "code": live[k]["code"], "euler": tuple(live[k]["euler"])}
            for k in block_keys}


def check_block(ref, cur, tol_deg=DEFAULT_ORIENT_TOL_DEG):
    """(status, selisih sudut atau None) satu blok terhadap acuannya. Status OK = cocok."""
    if ref is None:
        return "no_ref", None
    cur = cur or {}
    if not cur.get("online"):
        return "offline", None
    if cur.get("code") is None or cur.get("face") is None:
        return "unread", None
    if cur["code"] != ref["code"]:
        return "not_white", None
    if cur["face"] != ref["face"]:
        return "wrong_face", None
    if cur.get("euler") is None:
        return "no_euler", None
    if sensor_stuck(cur["euler"]):
        return "stuck", None
    ang = angle_between(ref["euler"], cur["euler"])
    return (OK if ang < tol_deg else "wrong_dir"), round(ang, 1)


def block_checks(block_keys, reference, live, tol_deg=DEFAULT_ORIENT_TOL_DEG):
    """{blok: (status, sudut)} untuk indikator layar. reference None -> semua "no_ref"."""
    reference = reference or {}
    return {k: check_block(reference.get(k), live.get(k), tol_deg) for k in block_keys}


def gate_reasons(block_keys, reference, live, tol_deg=DEFAULT_ORIENT_TOL_DEG):
    """Alasan pola belum cocok dengan acuan (kosong = cocok). Dipakai untuk START dan layar reset."""
    if not reference:
        return ["Initial pattern belum disimpan"]
    bad = [(k, st) for k, (st, _) in block_checks(block_keys, reference, live, tol_deg).items() if st != OK]
    return [f"{k}: {STATUS_TEXT[st]}" for k, st in bad]


# ---------------------------------------------------------------- sesi
@dataclass
class Trial:
    index: int                  # 0, 1, ...
    variant: str                # mis. "1b"
    limit_s: float
    level: int = 0              # nomor level dari varian (1b -> 1)
    status: str = ""            # SOLVED / TIMEOUT, kosong = belum selesai
    t_start: float = None
    t_end: float = None
    time_s: float = None        # waktu pengerjaan (dibatasi limit_s bila timeout)
    reset_before_s: float = None   # durasi reset sebelum soal ini (None untuk soal pertama)
    reset_manual: bool = False     # reset sebelum soal ini dilanjutkan operator

    def __post_init__(self):
        self.level = int(self.variant[0])

    def as_dict(self):
        return {"index": self.index, "level": self.level, "variant": self.variant,
                "limit_s": self.limit_s, "status": self.status, "time_s": self.time_s,
                "t_start": self.t_start, "t_end": self.t_end,
                "reset_before_s": self.reset_before_s, "reset_manual": self.reset_manual}


@dataclass
class ResearchSession:
    levels: tuple = DEFAULT_LEVELS
    time_limits: tuple = DEFAULT_TIME_LIMITS
    reset_hold_s: float = DEFAULT_RESET_HOLD_S
    orient_tol_deg: float = DEFAULT_ORIENT_TOL_DEG
    block_keys: tuple = ("A", "B", "C", "D")
    reference: dict = None      # acuan initial pattern, lihat set_reference
    reference_log: list = field(default_factory=list)   # (waktu, acuan) setiap kali disimpan
    phase: str = WAIT_START
    trials: list = field(default_factory=list)
    current: int = -1           # index soal aktif / terakhir
    reset_t0: float = None      # mulai fase reset
    _ok_since: float = None     # sejak kapan pola terus memenuhi syarat (fase reset)
    reset_ready: bool = False   # reset sudah lolos, soal berikutnya boleh dimulai

    def __post_init__(self):
        if len(self.levels) != len(self.time_limits) or not self.levels:
            raise ValueError("jumlah soal dan batas waktu harus sama dan tidak kosong")
        self.trials = [Trial(i, v, float(t)) for i, (v, t) in enumerate(zip(self.levels, self.time_limits))]

    # ------------------------------------------------------------ info
    @property
    def trial(self):
        """Soal aktif (atau terakhir dikerjakan); None sebelum soal pertama."""
        return self.trials[self.current] if self.current >= 0 else None

    @property
    def next_trial(self):
        i = self.current + 1
        return self.trials[i] if i < len(self.trials) else None

    def remaining_s(self, now):
        """Sisa waktu soal aktif (>= 0); None di luar fase soal."""
        if self.phase != TASK:
            return None
        return max(0.0, self.trial.limit_s - (now - self.trial.t_start))

    def set_reference(self, now, live):
        """Simpan keadaan blok sekarang sebagai initial pattern. Mengembalikan daftar alasan
        penolakan (kosong = tersimpan). Tidak boleh saat soal berjalan; boleh di fase reset
        (mis. blok sempat restart sehingga acuan heading-nya berubah)."""
        if self.phase in (TASK, DONE):
            return [f"Tidak bisa menyimpan initial pattern di fase {self.phase}"]
        problems = reference_problems(self.block_keys, live)
        if problems:
            return problems
        self.reference = make_reference(self.block_keys, live)
        self.reference_log.append((now, self.reference))
        self._ok_since = None
        return []

    def checks(self, live):
        """{blok: (status, sudut)} terhadap acuan, untuk indikator di layar."""
        return block_checks(self.block_keys, self.reference, live, self.orient_tol_deg)

    def reasons(self, live):
        return gate_reasons(self.block_keys, self.reference, live, self.orient_tol_deg)

    def can_start(self, live):
        """Syarat tombol START: fase awal, acuan sudah disimpan, dan semua blok cocok."""
        return self.phase == WAIT_START and not self.reasons(live)

    # ------------------------------------------------------------ alur
    def begin_trial(self, now):
        """Mulai soal berikutnya (dipanggil GUI setelah hitung mundur). Mengembalikan Trial."""
        if not (self.phase == WAIT_START or (self.phase == RESET and self.reset_ready)):
            raise RuntimeError(f"soal tidak bisa dimulai di fase {self.phase}")
        nxt = self.next_trial
        if nxt is None:
            raise RuntimeError("tidak ada soal lagi")
        self.current = nxt.index
        nxt.t_start = now
        self.phase = TASK
        self.reset_ready = False
        return nxt

    def _finish_trial(self, now, status):
        tr = self.trial
        tr.status = status
        tr.t_end = now
        elapsed = now - tr.t_start
        tr.time_s = round(min(elapsed, tr.limit_s) if status == TIMEOUT else elapsed, 2)
        if self.next_trial is None:
            self.phase = DONE
        else:
            self.phase = RESET
            self.reset_t0 = now
            self._ok_since = None
            self.reset_ready = False
        return tr

    def solve(self, now):
        """Soal selesai pada waktu now (dari IMU). Diabaikan di luar fase soal. Mengembalikan Trial atau None."""
        if self.phase != TASK:
            return None
        return self._finish_trial(now, SOLVED)

    def tick(self, now):
        """Dipanggil berkala. Mengembalikan Trial bila soal aktif baru saja timeout, selain itu None."""
        if self.phase != TASK or now - self.trial.t_start < self.trial.limit_s:
            return None
        return self._finish_trial(now, TIMEOUT)

    def update_reset(self, now, live):
        """Fase reset: True bila semua blok cocok dengan acuan terus-menerus selama reset_hold_s.

        Begitu lolos, reset_ready tetap True walau pola berubah lagi (hitung mundur sudah berjalan).
        """
        if self.phase != RESET:
            return False
        if self.reset_ready:
            return True
        if self.reasons(live):
            self._ok_since = None
            return False
        if self._ok_since is None:
            self._ok_since = now
        if now - self._ok_since >= self.reset_hold_s:
            self._complete_reset(now, manual=False)
        return self.reset_ready

    def manual_reset(self, now):
        """Tombol cadangan operator: lanjutkan reset tanpa menunggu pola. True bila diterima."""
        if self.phase != RESET or self.reset_ready:
            return False
        self._complete_reset(now, manual=True)
        return True

    def _complete_reset(self, now, manual):
        nxt = self.next_trial
        nxt.reset_before_s = round(now - self.reset_t0, 2)
        nxt.reset_manual = manual
        self.reset_ready = True

    # ------------------------------------------------------------ hasil
    def results(self):
        """Daftar dict per soal (urut), termasuk soal yang belum dimainkan (status kosong)."""
        return [t.as_dict() for t in self.trials]
