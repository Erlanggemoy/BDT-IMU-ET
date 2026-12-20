"""Penerima data blok IMU (Arduino Nano 33 IoT) lewat UDP, plus penghitung flip / rotasi.

Dua format paket dari firmware:
  KBS4 : KBS4 <count> <diam/gerak> <eulerX> <eulerY> <eulerZ> <A0> <A1> <A2> KBX   (tanpa ID blok)
  KBS5 : KBS5 <ID> <count> <sisi> <state> <stabil> KBX                              (dengan ID blok)
         KBS5 <count> <sisi> <state> <stabil> KBX                                   (versi tanpa ID)
  KBACK: KBACK <ID> <hasil> <sisi> KBX                                              (balasan kalibrasi)

Isi modul:
  parse()             teks paket -> dict
  ImuTracker          logika murni (tanpa soket): status blok, hitungan flip/rotasi per level,
                      serta log urutan langkah (event + pola A B C D) untuk graph per level
  ImuReceiverThread   thread UDP yang menyuapkan paket ke ImuTracker (dipakai aplikasi)

bdt_receiver.py memakai ImuTracker yang sama untuk tampilan terminal.

Nama blok: ID firmware 1, 2, 3, 4 ditampilkan dan disimpan sebagai A, B, C, D (posisi kiri-atas,
kanan-atas, kiri-bawah, kanan-bawah). ID di luar daftar nama ditulis "#<ID>".
"""
import socket
import threading
import time
from collections import deque

FACE_NAMES = ["+X", "-X", "+Y", "-Y", "+Z", "-Z"]
OFFLINE_S = 3.0          # blok dianggap OFFLINE jika tidak ada paket selama ini (detik)
STUCK_S = 1.0            # Euler tepat 0,0,0 selama ini (detik) saat soal = sensor macet
CMD_PORT = 8801          # port perintah di blok (kalibrasi)
DIAG_ORDER = [6, 3, 4, 5]
CAL_RESULT = {
    0: "OK (sisi diagonal dikalibrasi sebagai state 6)",
    1: "GAGAL: blok miring",
    2: "GAGAL: sisi atas bukan diagonal",
    3: "GAGAL: blok masih bergerak",
}
_ROT_DEG = {1: 90, 2: 180, 3: -90}     # langkah di DIAG_ORDER -> derajat (+ = searah jarum jam)
UNCALIBRATED = 0                       # state dari firmware: sisi diagonal belum dikalibrasi
BLOCK_NAMES = ("A", "B", "C", "D")
PHASE_TASK = "soal"                    # fase mengerjakan soal (dihitung ke flip/rotasi level)


def face_name(f):
    return FACE_NAMES[f] if f is not None and 0 <= f < 6 else "--"


def parse(line):
    """Ubah satu paket teks menjadi dict. Mengembalikan None jika formatnya tidak dikenal."""
    t = line.strip("\x00\r\n ").split("\t")
    if len(t) < 3 or t[-1] != "KBX":
        return None
    try:
        if t[0] == "KBACK" and len(t) == 5:     # balasan perintah kalibrasi
            return {"type": "KBACK", "id": int(t[1]), "result": int(t[2]), "face": int(t[3])}
        if t[0] == "KBS4" and len(t) == 10:
            return {
                "type": "KBS4", "id": None, "count": int(t[1]), "motion": int(t[2]),
                "euler": (float(t[3]), float(t[4]), float(t[5])),
                "analog": (float(t[6]), float(t[7]), float(t[8])),
            }
        if t[0] == "KBS5" and len(t) == 7:      # dengan ID
            return {"type": "KBS5", "id": int(t[1]), "count": int(t[2]),
                    "face": int(t[3]), "code": int(t[4]), "stable": int(t[5])}
        if t[0] == "KBS5" and len(t) == 6:      # tanpa ID
            return {"type": "KBS5", "id": None, "count": int(t[1]),
                    "face": int(t[2]), "code": int(t[3]), "stable": int(t[4])}
    except ValueError:
        return None
    return None


class Block:
    def __init__(self, key, bid=None):
        self.key = key
        self.bid = bid             # ID dari firmware (None = blok lama, dikenal lewat IP)
        self.ip = ""
        self.last_seen = 0.0
        self.rx = 0
        self.lost = 0
        self.restarts = 0
        self.last_restart = 0.0
        self.last_count = {}       # counter terakhir per jenis paket
        self.motion = None         # 0 diam, 1 bergerak (dari KBS4)
        self.euler = None
        self.analog = None
        self.state = None          # (sisi, state) terakhir yang valid (dari KBS5)
        self.stable = None
        self.rx_prev = 0
        self.t_prev = time.time()
        self.rate = 0.0
        self.flips = 0             # total sejak reset_counts()
        self.rots = 0
        self.rot_deg = 0
        self.ignore_until = 0.0     # abaikan perubahan sesaat setelah kalibrasi
        self.zero_since = None      # sejak kapan Euler terus tepat 0,0,0 (sensor BNO055 macet)


def _ts(now):
    return time.strftime("%H:%M:%S", time.localtime(now))


class ImuTracker:
    """Status semua blok dan hitungan flip / rotasi. Aman dipakai dari beberapa thread.

    Hitungan per level hanya bertambah saat level > 0 dan fase "soal" (lihat set_level). Hitungan
    total per blok (Block.flips, rots, rot_deg) selalu bertambah, dipakai tampilan terminal.

    Log urutan (level > 0, semua fase): setiap perubahan state menjadi satu event, dan pola keempat
    blok dicatat sesudahnya. seq 0 = pola saat level/fase dimulai. Lihat sequence().
    """

    def __init__(self, expected_blocks=4, offline_s=OFFLINE_S, block_names=BLOCK_NAMES):
        self.expected = expected_blocks
        self.offline_s = offline_s
        self.block_names = tuple(block_names)
        self.blocks = {}
        self.ip_to_id = {}
        self.events = deque(maxlen=12)     # untuk tampilan terminal
        self.notices = deque(maxlen=50)    # untuk log aplikasi (lihat drain_notices)
        self.moves = deque(maxlen=50)      # kejadian flip/rotasi terstruktur (untuk Detection Check)
        self.level = 0                     # 0 = tes tidak berjalan
        self.phase = PHASE_TASK
        self.phase_t0 = 0.0                # waktu mulai level/fase (untuk t_ms)
        self.seq = 0                       # nomor urut event di level/fase aktif
        self.seq_events = []               # log urutan: satu dict per perubahan state
        self.seq_patterns = []             # pola A B C D sesudah tiap event (seq 0 = awal)
        self.levels = {}                   # level -> {key: [flips, rots, derajat]}
        self.dropped = set()               # blok yang sempat offline atau restart saat tes
        self.stuck = set()                 # blok yang sensornya macet saat soal berjalan
        self.state_t = 0.0                 # waktu perubahan state terakhir (blok mana pun)
        self.cal_result = {}               # key -> kode hasil kalibrasi terakhir
        self._lock = threading.RLock()

    # ------------------------------------------------------------ pencatatan
    def note(self, now, text):
        line = f"{_ts(now)}  {text}"
        with self._lock:
            self.events.append(line)
            self.notices.append(line)

    def drain_notices(self):
        with self._lock:
            out = list(self.notices)
            self.notices.clear()
            return out

    def key_for(self, bid):
        """Nama blok untuk ID firmware: 1 -> A, 2 -> B, ...; di luar daftar -> "#<ID>"."""
        if 1 <= bid <= len(self.block_names):
            return self.block_names[bid - 1]
        return f"#{bid}"

    def pattern_keys(self):
        """Blok yang masuk pola (A..D sesuai jumlah blok yang diharapkan)."""
        return [self.key_for(i) for i in range(1, self.expected + 1)]

    def _count(self, key, flips, rots, deg):
        b = self.blocks[key]
        b.flips += flips
        b.rots += rots
        b.rot_deg += deg
        if self.level > 0 and self.phase == PHASE_TASK:
            row = self.levels.setdefault(self.level, {}).setdefault(key, [0, 0, 0])
            row[0] += flips
            row[1] += rots
            row[2] += deg

    # ------------------------------------------------------------ paket masuk
    def feed(self, msg, ip, now):
        """Proses satu paket hasil parse(). Mengembalikan kunci blok (None untuk KBACK / tak dikenal)."""
        if msg is None:
            return None
        with self._lock:
            if msg["type"] == "KBACK":
                self.ip_to_id[ip] = msg["id"]
                key = self.key_for(msg["id"])
                blk = self.blocks.get(key)
                if blk:
                    blk.ignore_until = now + 1.0     # kalibrasi ulang bukan rotasi
                self.cal_result[key] = msg["result"]
                self.note(now, f"{key}: kalibrasi {CAL_RESULT.get(msg['result'], msg['result'])} "
                               f"(sisi {face_name(msg['face'])})")
                return None

            # --- tentukan blok ---
            if msg["id"] is not None:
                self.ip_to_id[ip] = msg["id"]
            bid = msg["id"] if msg["id"] is not None else self.ip_to_id.get(ip)
            key = self.key_for(bid) if bid is not None else f"IP {ip}"
            ip_key = f"IP {ip}"
            if bid is not None and ip_key in self.blocks and ip_key != key:
                old = self.blocks.pop(ip_key)       # entri lama yang hanya dikenal lewat IP
                if key not in self.blocks:          # pindahkan datanya ke entri ber-ID
                    old.key = key
                    self.blocks[key] = old
            b = self.blocks.setdefault(key, Block(key))
            if bid is not None:
                b.bid = bid
            b.ip = ip
            b.last_seen = now
            b.rx += 1

            # --- deteksi paket hilang / blok restart ---
            c, typ = msg["count"], msg["type"]
            lc = b.last_count.get(typ)
            if lc is not None:
                if c > lc:
                    b.lost += c - lc - 1
                elif c < lc and now - b.last_restart > 2.0:
                    b.restarts += 1                 # KBS4 dan KBS5 sama-sama reset, hitung sekali
                    b.last_restart = now
                    b.state = None
                    if self.level > 0:
                        self.dropped.add(key)
                    self.note(now, f"{key}: blok restart, kalibrasi diagonal hilang (kirim 'c' lagi)")
            b.last_count[typ] = c

            # --- simpan data terbaru ---
            if typ == "KBS4":
                b.motion = msg["motion"]
                b.euler = msg["euler"]
                self._check_stuck(key, b, now)
                b.analog = msg["analog"]
            else:
                b.stable = msg["stable"]
                if msg["face"] >= 0:
                    new = (msg["face"], msg["code"])
                    if b.state != new:
                        if b.state is not None:
                            self.note(now, f"{key}: state {b.state[1]} ({face_name(b.state[0])}) -> "
                                           f"{new[1]} ({face_name(new[0])})")
                            if now >= b.ignore_until:
                                self._count_change(key, b.state, new, now)
                        b.state = new
                        self.state_t = now
            return key

    def _check_stuck(self, key, b, now):
        """Euler tepat 0,0,0 terus-menerus = sensor tidak memberi data; state blok tidak akan berubah."""
        if any(b.euler):
            b.zero_since = None
            return
        if b.zero_since is None:
            b.zero_since = now
        if (self.level > 0 and self.phase == PHASE_TASK and key not in self.stuck
                and now - b.zero_since >= STUCK_S):
            self.stuck.add(key)
            self.note(now, f"PERINGATAN {key}: sensor macet saat soal berjalan (Euler 0,0,0). "
                           f"Gerakan blok ini tidak tercatat.")

    def _count_change(self, key, old, new, now):
        old_face, old_code = old
        new_face, new_code = new
        if new_face != old_face:
            self._count(key, 1, 0, 0)
            self.moves.append({"t": now, "key": key, "kind": "flip", "old": old_face, "new": new_face})
            self.note(now, f"{key}: FLIP {face_name(old_face)} -> {face_name(new_face)}")
            self._log_event(now, key, old, new, "flip", 0)
        elif old_code in DIAG_ORDER and new_code in DIAG_ORDER and old_code != new_code:
            step = (DIAG_ORDER.index(new_code) - DIAG_ORDER.index(old_code)) % 4
            deg = abs(_ROT_DEG[step])
            self._count(key, 0, deg // 90, deg)
            self.moves.append({"t": now, "key": key, "kind": "rotate", "old": old_face, "new": new_face})
            self._log_event(now, key, old, new, "rotate", _ROT_DEG[step])

    # ------------------------------------------------------------ log urutan langkah
    def _pattern(self):
        """{nama blok: state} untuk blok di pattern_keys(); None bila state belum terbaca."""
        out = {}
        for k in self.pattern_keys():
            b = self.blocks.get(k)
            out[k] = b.state[1] if b is not None and b.state is not None else None
        return out

    def _log_pattern(self, now):
        self.seq_patterns.append({"level": self.level, "phase": self.phase, "seq": self.seq,
                                  "t": now, "t_ms": int(round((now - self.phase_t0) * 1000)),
                                  "blocks": self._pattern()})

    def _log_event(self, now, key, old, new, kind, rot_deg):
        """Satu perubahan state (sudah stabil di firmware) -> event + pola sesudahnya."""
        if self.level <= 0:
            return
        self.blocks[key].state = new           # pola sesudah event memakai state baru
        self.seq += 1
        self.seq_events.append({
            "level": self.level, "phase": self.phase, "seq": self.seq, "t": now,
            "t_ms": int(round((now - self.phase_t0) * 1000)), "block": key,
            "from_state": old[1], "to_state": new[1], "from_face": old[0], "to_face": new[0],
            "kind": kind, "rot_deg": rot_deg,
            "self_loop": kind == "flip" and old[1] == new[1]})
        self._log_pattern(now)
        if new[1] == UNCALIBRATED:
            self.note(now, f"PERINGATAN {key}: sisi diagonal {face_name(new[0])} belum dikalibrasi "
                           f"(state 0). Kalibrasi kedua sisi diagonal tiap blok setelah dinyalakan.")

    # ------------------------------------------------------------ kontrol sesi
    def set_level(self, level, phase=PHASE_TASK, now=None):
        """Level dan fase aktif. 0 = berhenti menghitung per level.

        Hanya fase "soal" yang masuk hitungan flip/rotasi level; fase lain (misalnya "reset" di
        mode riset) tetap masuk log urutan. Setiap level/fase baru dimulai dengan pola seq 0.
        """
        with self._lock:
            self.level = level
            self.phase = phase
            self.seq = 0
            if level > 0:
                self.phase_t0 = time.time() if now is None else now
                self._log_pattern(self.phase_t0)

    def solved_at(self, goal, now):
        """Waktu pola A..D mencapai goal (mis. [5, 6, 4, 3]), atau None bila belum.

        Hanya di fase soal dan bila semua blok online. Nilainya = waktu perubahan state terakhir,
        sama dengan waktu event terakhir di log urutan (blok sudah diam STABLE_MS di firmware).
        """
        with self._lock:
            keys = self.pattern_keys()
            if self.level <= 0 or self.phase != PHASE_TASK or len(goal) != len(keys):
                return None
            for k, code in zip(keys, goal):
                b = self.blocks.get(k)
                if (b is None or b.state is None or b.state[1] != code
                        or now - b.last_seen >= self.offline_s):
                    return None
            return max(self.state_t, self.phase_t0)

    def reset_counts(self):
        with self._lock:
            for b in self.blocks.values():
                b.flips = b.rots = b.rot_deg = 0
            self.levels.clear()
            self.dropped.clear()
            self.stuck.clear()
            self.moves.clear()
            self.seq_events.clear()
            self.seq_patterns.clear()

    def calibration_targets(self, now, only_id=None):
        """Daftar (kunci, ip) blok ber-ID yang perlu dikirimi perintah CAL. Perubahan sesaat
        sesudahnya diabaikan (kalibrasi ulang bukan rotasi)."""
        with self._lock:
            out = []
            for key, b in sorted(self.blocks.items()):
                if b.bid is None or not b.ip:
                    continue            # blok lama tanpa ID tidak mengerti perintah
                if only_id is not None and b.bid != only_id:
                    continue
                b.ignore_until = now + 2.0
                out.append((key, b.ip))
            return out

    # ------------------------------------------------------------ status dan hasil
    def status(self, now):
        """Ringkasan koneksi: online / siap (sisi terbaca) / offline / hasil kalibrasi terakhir."""
        with self._lock:
            online = [k for k, b in self.blocks.items() if now - b.last_seen < self.offline_s]
            offline = [k for k in self.blocks if k not in online]
            ready = [k for k in online if self.blocks[k].state is not None]
            # blok yang diharapkan (B1..B<expected>) tetapi tidak online, ditambah blok lain yang offline
            expected_ids = self.pattern_keys()
            inactive = [k for k in expected_ids if k not in online] +                        [k for k in sorted(offline) if k not in expected_ids]
            return {"expected": self.expected, "known": len(self.blocks),
                    "online": len(online), "ready": len(ready),
                    "online_keys": sorted(online),
                    "no_face_keys": sorted(k for k in online if k not in ready),
                    "inactive_keys": inactive,
                    "offline": sorted(offline), "cal_result": dict(self.cal_result)}

    def live_blocks(self, now):
        """Keadaan langsung blok A..D untuk cek initial pattern (mode riset).

        {nama: {"online", "face", "code", "euler" (heading, roll, pitch) atau None, "motion"}};
        blok yang belum pernah terlihat tetap muncul dengan online=False dan nilai None.
        """
        with self._lock:
            out = {}
            for k in self.pattern_keys():
                b = self.blocks.get(k)
                if b is None:
                    out[k] = {"online": False, "face": None, "code": None, "euler": None, "motion": None}
                    continue
                out[k] = {"online": now - b.last_seen < self.offline_s,
                          "face": b.state[0] if b.state else None,
                          "code": b.state[1] if b.state else None,
                          "euler": tuple(b.euler) if b.euler is not None else None,
                          "motion": b.motion}
            return out

    def snapshot(self, now, n_moves=6):
        """Keadaan langsung tiap blok + total + kejadian terakhir (untuk uji di Detection Check)."""
        with self._lock:
            blocks = []
            for key, b in sorted(self.blocks.items()):
                blocks.append({
                    "key": key, "online": now - b.last_seen < self.offline_s,
                    "face": b.state[0] if b.state else None, "code": b.state[1] if b.state else None,
                    "stable": b.stable, "flips": b.flips, "rots": b.rots})
            return {"blocks": blocks,
                    "flips": sum(b["flips"] for b in blocks), "rots": sum(b["rots"] for b in blocks),
                    "moves": list(self.moves)[-n_moves:]}

    def poll(self, now):
        """Seperti status(), ditambah pencatatan blok yang offline saat tes berjalan."""
        with self._lock:
            st = self.status(now)
            if self.level > 0:
                for key in st["offline"]:
                    if key not in self.dropped:
                        self.dropped.add(key)
                        self.note(now, f"{key}: OFFLINE saat tes (level {self.level}), "
                                       f"hitungan IMU mungkin tidak lengkap")
            return st

    def summary(self):
        """Hitungan per level dan total. levels: {level: {flips, rots, deg, blocks:{key:(f,r,d)}}}."""
        with self._lock:
            levels = {}
            tot = {"flips": 0, "rots": 0, "deg": 0}
            for lvl, per_block in sorted(self.levels.items()):
                f = sum(v[0] for v in per_block.values())
                r = sum(v[1] for v in per_block.values())
                d = sum(v[2] for v in per_block.values())
                levels[lvl] = {"flips": f, "rots": r, "deg": d,
                               "blocks": {k: tuple(v) for k, v in sorted(per_block.items())}}
                tot["flips"] += f
                tot["rots"] += r
                tot["deg"] += d
            return {"levels": levels, "total": tot, "expected": self.expected,
                    "seen": len(self.blocks), "dropped": sorted(self.dropped), "stuck": sorted(self.stuck),
                    **self.sequence()}

    def uncalibrated_faces(self):
        """Sisi diagonal belum dikalibrasi yang sempat dipakai selama log, mis. ["C:+Z"] (urut)."""
        with self._lock:
            found = {f"{e['block']}:{face_name(e[side + '_face'])}"
                     for e in self.seq_events for side in ("from", "to")
                     if e[side + "_state"] == UNCALIBRATED}
            return sorted(found)

    def sequence(self):
        """Salinan log urutan: {"block_keys": [A..D], "events": [...], "patterns": [...]}."""
        with self._lock:
            return {"block_keys": self.pattern_keys(),
                    "uncalibrated": self.uncalibrated_faces(),
                    "events": [dict(e) for e in self.seq_events],
                    "patterns": [dict(p, blocks=dict(p["blocks"])) for p in self.seq_patterns]}

    def finish(self):
        """Akhiri hitungan per level dan kembalikan summary()."""
        with self._lock:
            self.level = 0
            return self.summary()


class ImuReceiverThread(threading.Thread):
    """Thread UDP: menerima paket blok dan menyuapkannya ke ImuTracker."""

    def __init__(self, port=8800, expected_blocks=4, block_names=BLOCK_NAMES):
        super().__init__(daemon=True, name="ImuReceiver")
        self.port = port
        self.tracker = ImuTracker(expected_blocks, block_names=block_names)
        self.running = True
        self.sock = None
        self.error = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            # Tanpa SO_REUSEADDR: bila bdt_receiver.py masih berjalan di port yang sama,
            # bind gagal dengan pesan jelas (di Windows, berbagi port membuat paket "dicuri").
            sock.bind(("", port))
            sock.settimeout(0.05)
            self.sock = sock
            print(f">>> IMU receiver listening on UDP port {port}")
        except OSError as e:
            self.error = str(e)
            print(f">>> IMU receiver gagal bind port {port}: {e} "
                  f"(apakah bdt_receiver.py masih berjalan?)")

    def run(self):
        sock = self.sock
        if sock is None:
            return
        while self.running:
            try:
                data, (ip, _) = sock.recvfrom(1024)
            except socket.timeout:
                continue
            except ConnectionResetError:
                continue                # Windows: ICMP balasan dari blok mati setelah sendto
            except OSError:
                if self.running:
                    print(">>> IMU receiver: socket error, thread berhenti")
                break
            self.tracker.feed(parse(data.decode("ascii", "ignore")), ip, time.time())

    # --- antarmuka untuk aplikasi (thread utama) ---
    def set_level(self, level, phase=PHASE_TASK, now=None):
        self.tracker.set_level(level, phase, now)

    def solved_at(self, goal):
        return self.tracker.solved_at(goal, time.time())

    def reset_counts(self):
        self.tracker.reset_counts()

    def poll(self):
        return self.tracker.poll(time.time())

    def snapshot(self):
        return self.tracker.snapshot(time.time())

    def live_blocks(self):
        return self.tracker.live_blocks(time.time())

    def finish(self):
        return self.tracker.finish()

    def drain_notices(self):
        return self.tracker.drain_notices()

    def calibrate(self, only_id=None):
        """Kirim perintah kalibrasi. Mengembalikan daftar kunci blok yang dikirimi."""
        if self.sock is None:
            return []
        sent = []
        for key, ip in self.tracker.calibration_targets(time.time(), only_id):
            try:
                self.sock.sendto(b"CAL", (ip, CMD_PORT))
                sent.append(key)
            except OSError as e:
                print(f">>> IMU: gagal kirim CAL ke {key} ({ip}): {e}")
        self.tracker.note(time.time(), "perintah kalibrasi dikirim ke: "
                          + (", ".join(sent) if sent else "(tidak ada blok ber-ID)"))
        return sent

    def stop(self):
        self.running = False
        if self.is_alive():
            self.join(timeout=0.5)
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        print(">>> IMU receiver stopped")
