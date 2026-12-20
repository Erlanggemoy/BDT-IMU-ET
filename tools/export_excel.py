#!/usr/bin/env python3
"""Buat file Excel hasil mode riset (Overall, Raport, Timestamp) dari CSV di data/research.

Pemakaian:
  python tools/export_excel.py                     tulis data/research/Hasil Riset BDT.xlsx
  python tools/export_excel.py --dir FOLDER --out FILE.xlsx

File Excel selalu dibuat ulang dari CSV: catatan yang diketik di dalamnya akan tertimpa.
Peserta dengan nama, usia, dan gender yang sama memakai sesi terbarunya.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bdt.data.research_excel import build_workbook  # noqa: E402
from bdt.graph.neo4j_export import load_aoi, load_dir  # noqa: E402

OUT_NAME = "Hasil Riset BDT.xlsx"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(ROOT / "data" / "research"), help="folder CSV riset")
    ap.add_argument("--out", default=None, help=f"file .xlsx (default <dir>/{OUT_NAME})")
    a = ap.parse_args()

    sessions, events, patterns = load_dir(a.dir)
    if not sessions:
        sys.exit(f"Tidak ada sesi di {a.dir} (sessions*.csv)")
    wb, people, warnings = build_workbook(sessions, events, patterns, load_aoi(a.dir))
    out = a.out or os.path.join(a.dir, OUT_NAME)
    try:
        wb.save(out)
    except PermissionError:
        sys.exit(f"Gagal menulis {out}. Tutup dulu file itu di Excel, lalu jalankan lagi.")
    print(f"{len(people)} peserta dari {len(sessions)} sesi. Ditulis: {out}")
    for w in warnings:
        print(f"PERINGATAN: {w}")


if __name__ == "__main__":
    main()
