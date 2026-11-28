#!/usr/bin/env python3
"""Simulator blok IMU: mengirim paket KBS5 palsu ke aplikasi, untuk uji tanpa perangkat.

Pemakaian (aplikasi dengan ENABLE_IMU=true sudah berjalan):
  python tools/imu_simulator.py                    4 blok, kejadian acak tiap ~3 dtk
  python tools/imu_simulator.py --blocks 3         hanya 3 blok (uji "blok kurang")
  python tools/imu_simulator.py --every 1.5        kejadian lebih sering
  python tools/imu_simulator.py --silent 2         blok B2 berhenti mengirim (uji "offline")
  python tools/imu_simulator.py --host 192.168.1.5 --port 8800

PENTING: hanya untuk uji TANPA blok asli. Jika blok asli menyala bersamaan, paket keduanya
bercampur (ID sama B1-B4) sehingga sisi bolak-balik dan hitungan flip membengkak.

Simulator juga membalas perintah CAL (port 8801) dengan KBACK "OK" untuk semua blok.
Hanya satu proses simulator yang bisa berjalan pada satu waktu (port 8801).
Berhenti dengan Ctrl+C.
"""
import argparse
import random
import socket
import time

DIAG = [6, 3, 4, 5]


def main():
    ap = argparse.ArgumentParser(description="Simulator blok IMU")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8800)
    ap.add_argument("--blocks", type=int, default=4, help="jumlah blok (ID 1..N)")
    ap.add_argument("--every", type=float, default=3.0, help="rata-rata detik antar kejadian")
    ap.add_argument("--hz", type=float, default=10.0, help="paket per detik per blok")
    ap.add_argument("--silent", type=int, nargs="*", default=[], help="ID blok yang tidak mengirim paket")
    args = ap.parse_args()

    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    cmd = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    cmd.bind(("", 8801))
    cmd.setblocking(False)

    # state tiap blok: sisi (0..5) dan kode (3-6 diagonal, 1 merah, 2 putih)
    blocks = {i: {"face": random.randrange(6), "code": 6, "count": 0} for i in range(1, args.blocks + 1)}
    next_event = time.time() + args.every
    print(f"Simulator: {args.blocks} blok -> {args.host}:{args.port} (Ctrl+C berhenti)")

    try:
        while True:
            now = time.time()
            try:                                    # perintah kalibrasi dari aplikasi
                data, _ = cmd.recvfrom(64)
                if data.strip() == b"CAL":
                    for bid, b in blocks.items():
                        out.sendto(f"KBACK\t{bid}\t0\t{b['face']}\tKBX".encode(), (args.host, args.port))
                    print("CAL diterima -> KBACK OK dikirim")
            except BlockingIOError:
                pass
            except ConnectionResetError:
                pass

            if now >= next_event:
                bid = random.choice(list(blocks))
                b = blocks[bid]
                if random.random() < 0.5:           # flip: ganti sisi
                    b["face"] = random.choice([f for f in range(6) if f != b["face"]])
                    print(f"B{bid}: FLIP -> sisi {b['face']}")
                else:                               # rotasi: geser 1-3 langkah di urutan diagonal
                    step = random.choice([1, 2, 3])
                    b["code"] = DIAG[(DIAG.index(b["code"]) + step) % 4]
                    print(f"B{bid}: ROTASI {step * 90} deg -> state {b['code']}")
                next_event = now + random.uniform(0.5, 1.5) * args.every

            for bid, b in blocks.items():
                if bid in args.silent:
                    continue
                b["count"] += 1
                pkt = f"KBS5\t{bid}\t{b['count']}\t{b['face']}\t{b['code']}\t1\tKBX"
                out.sendto(pkt.encode(), (args.host, args.port))
            time.sleep(1.0 / args.hz)
    except KeyboardInterrupt:
        print("\nDihentikan.")


if __name__ == "__main__":
    main()
