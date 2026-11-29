#!/usr/bin/env python3
"""
Penerima data blok BDT lewat UDP (port 8800).

Mendukung dua format paket dari firmware:
  KBS4 : KBS4 <count> <diam/gerak> <eulerX> <eulerY> <eulerZ> <A0> <A1> <A2> KBX   (tanpa ID blok)
  KBS5 : KBS5 <ID> <count> <sisi> <state> <stabil> KBX                              (dengan ID blok)
         KBS5 <count> <sisi> <state> <stabil> KBX                                   (versi tanpa ID)

Blok dikenali dari ID (jika ada), kalau tidak dari alamat IP pengirim.

Pemakaian:
  python tools/bdt_receiver.py                       tampilan tabel langsung
  python tools/bdt_receiver.py --log sesi1.csv       sekaligus simpan semua paket ke CSV
  python tools/bdt_receiver.py --raw                 cetak paket mentah (untuk debug)
  python tools/bdt_receiver.py --port 8800

Tidak butuh library tambahan (hanya pustaka standar Python 3.8+).
Logika parsing dan hitungan flip/rotasi ada di imu_receiver.py (dipakai juga oleh aplikasi utama).
Berhenti dengan Ctrl+C.
"""
import argparse
import csv
import os
import select
import socket
import sys
import time
from pathlib import Path

# paket bdt/ ada di folder induk (root proyek), bukan di tools/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bdt.sensors.imu_receiver import CMD_PORT, OFFLINE_S, ImuTracker, face_name, parse

try:
    import msvcrt            # Windows: baca tombol tanpa perlu Enter
except ImportError:
    msvcrt = None

RENDER_PERIOD_S = 0.5    # seberapa sering tabel diperbarui


def read_key():
    """Baca satu tombol jika ada (Windows langsung, Linux/Mac perlu Enter). None jika tidak ada."""
    if msvcrt:
        if msvcrt.kbhit():
            return msvcrt.getwch()
        return None
    try:
        if select.select([sys.stdin], [], [], 0)[0]:
            line = sys.stdin.readline().strip()
            return line[:1] if line else None
    except (OSError, ValueError):
        pass
    return None


def send_cal(sock, tracker, now, only_id=None):
    """Kirim perintah kalibrasi ke blok yang dikenal (semua, atau hanya satu ID). Mengembalikan daftar nama blok."""
    sent = []
    for key, ip in tracker.calibration_targets(now, only_id):
        sock.sendto(b"CAL", (ip, CMD_PORT))
        sent.append(key)
    return sent


def render(blocks, events, now, port, log_name):
    out = []
    out.append(f"Penerima blok BDT | UDP port {port} | Ctrl+C untuk berhenti"
               + (f" | log: {log_name}" if log_name else ""))
    out.append("Tombol: c = kalibrasi diagonal SEMUA blok | 1-9 = hanya blok itu "
               "(sisi diagonal di atas, posisi state 6, blok diam)")
    out.append("")
    out.append(f"{'Blok':<14}{'IP':<16}{'Status':<9}{'Hz':>5}{'Rx':>8}{'Hilang':>8}"
               f"{'Reset':>6}{'State':>7}{'Sisi':>6}{'Flip':>6}{'Rot':>6}{'Der':>6}{'Diam?':>7}   Euler X / Y / Z")
    out.append("-" * 124)
    if not blocks:
        out.append("(belum ada paket masuk. Nyalakan blok, tunggu 10-15 detik sampai tersambung Wi-Fi)")
    for key, b in sorted(blocks.items()):
        online = (now - b.last_seen) < OFFLINE_S
        dt = now - b.t_prev
        if dt >= 1.0:
            b.rate = (b.rx - b.rx_prev) / dt
            b.rx_prev, b.t_prev = b.rx, now
        if not online:
            b.rate = 0.0
        state = str(b.state[1]) if b.state else "-"
        face = face_name(b.state[0]) if b.state else "--"
        if b.stable is not None:
            diam = "ya" if b.stable else "tidak"
        elif b.motion is not None:
            diam = "ya" if b.motion == 0 else "tidak"
        else:
            diam = "-"
        eul = "  ".join(f"{v:7.1f}" for v in b.euler) if b.euler else "-"
        out.append(f"{key:<14}{b.ip:<16}{'ONLINE' if online else 'OFFLINE':<9}{b.rate:>5.1f}"
           f"{b.rx:>8}{b.lost:>8}{b.restarts:>6}{state:>7}{face:>6}"
           f"{b.flips:>6}{b.rots:>5}{b.rot_deg:>6}{diam:>7}   {eul}")
    out.append("")
    out.append("Kejadian terakhir:")
    if events:
        out.extend("  " + e for e in events)
    else:
        out.append("  (belum ada)")
    print("\033[H\033[J" + "\n".join(out), flush=True)


def main():
    ap = argparse.ArgumentParser(description="Penerima UDP blok BDT")
    ap.add_argument("--port", type=int, default=8800, help="port UDP (default 8800)")
    ap.add_argument("--log", metavar="FILE.csv", help="simpan semua paket ke file CSV")
    ap.add_argument("--raw", action="store_true", help="cetak paket mentah, tanpa tabel")
    args = ap.parse_args()

    if os.name == "nt":
        os.system("")       # mengaktifkan kode ANSI di terminal Windows

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.bind(("", args.port))
    except OSError as e:
        sys.exit(f"Port UDP {args.port} tidak bisa dibuka: {e}\n"
                 f"Biasanya port ini sedang dipakai program lain, misalnya main_rotasi.py "
                 f"(ENABLE_IMU=true) atau bdt_receiver.py lain.\n"
                 f"Tutup program itu dulu. Saat aplikasi berjalan, status IMU dan hitungan flip/rotasi "
                 f"bisa dilihat di Pre-game settings dan Detection Check.")
    sock.settimeout(0.05)

    log_file = writer = None
    if args.log:
        log_file = open(args.log, "w", newline="", encoding="utf-8")
        writer = csv.writer(log_file)
        writer.writerow(["t_unix", "block", "ip", "type", "count", "motion",
                         "euler_x", "euler_y", "euler_z", "a0", "a1", "a2",
                         "face", "state", "stable"])

    tracker = ImuTracker()
    blocks = tracker.blocks
    events = tracker.events
    last_render = 0.0

    try:
        while True:
            try:
                data, (ip, _) = sock.recvfrom(1024)
            except socket.timeout:
                data = None
            now = time.time()

            if data:
                text = data.decode("ascii", "ignore")
                if args.raw:
                    print(f"{time.strftime('%H:%M:%S')} {ip}  {text.strip()!r}")
                msg = parse(text)
                key = tracker.feed(msg, ip, now)
                if key and writer:
                    c, typ = msg["count"], msg["type"]
                    e = msg.get("euler", ("", "", ""))
                    a = msg.get("analog", ("", "", ""))
                    writer.writerow([f"{now:.3f}", key, ip, typ, c, msg.get("motion", ""),
                                     e[0], e[1], e[2], a[0], a[1], a[2],
                                     msg.get("face", ""), msg.get("code", ""),
                                     msg.get("stable", "")])
                    log_file.flush()

            k = read_key()
            if k:
                sent = None
                if k in ("c", "C"):
                    sent = send_cal(sock, tracker, now)
                elif k in ("r", "R"):                       # <-- tambahan: reset hitungan (trial baru)
                    tracker.reset_counts()
                    tracker.note(now, "penghitung flip/rotasi direset (trial baru)")
                elif k in "123456789":
                    sent = send_cal(sock, tracker, now, int(k))
                if sent is not None:
                    tracker.note(now, "perintah kalibrasi dikirim ke: "
                                 f"{', '.join(sent) if sent else '(tidak ada blok ber-ID)'}")

            if not args.raw and now - last_render >= RENDER_PERIOD_S:
                render(blocks, events, now, args.port, args.log)
                last_render = now

    except KeyboardInterrupt:
        print("\nDihentikan.")
    finally:
        sock.close()
        if log_file:
            log_file.close()


if __name__ == "__main__":
    main()
