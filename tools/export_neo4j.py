#!/usr/bin/env python3
"""Ekspor data sequence mode riset (data/research) ke graph Neo4j.

Pemakaian:
  python tools/export_neo4j.py                         tulis data/research/graph.cypher
  python tools/export_neo4j.py --push                  sekaligus kirim langsung ke Neo4j
  python tools/export_neo4j.py --session 20261204-091418   hanya satu sesi
  python tools/export_neo4j.py --reset                 fase reset antar soal ikut dimasukkan
  python tools/export_neo4j.py --dir data/research --out graph.cypher

File .cypher bisa di-paste ke Neo4j Browser / Query (tanpa library tambahan).
--push butuh `pip install neo4j` dan isi .env:
  NEO4J_URI=neo4j://127.0.0.1:7687   NEO4J_USER=neo4j   NEO4J_PASSWORD=...   NEO4J_DATABASE=neo4j

Impor ulang aman: node dan edge di-MERGE dengan kunci unik, jadi tidak dobel.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bdt.graph.neo4j_export import (MIN_VISIT_MS, build_graph, load_aoi, load_dir, statements,  # noqa: E402
                                    summary, to_cypher_text)


def push(stmts):
    try:
        from neo4j import GraphDatabase
    except ImportError:
        sys.exit("Library neo4j belum terpasang. Jalankan: pip install neo4j")
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env", override=True)
    except ImportError:
        pass

    def env(name, default=""):
        return os.getenv(name, default).split("#", 1)[0].strip()

    uri, user, pw = env("NEO4J_URI", "neo4j://127.0.0.1:7687"), env("NEO4J_USER", "neo4j"), env("NEO4J_PASSWORD")
    db = env("NEO4J_DATABASE", "neo4j") or None
    if not pw:
        sys.exit("NEO4J_PASSWORD belum diisi di .env")
    with GraphDatabase.driver(uri, auth=(user, pw)) as driver:
        driver.verify_connectivity()
        with driver.session(database=db) as s:
            for q, rows in stmts:
                s.run(q, rows=rows) if rows is not None else s.run(q)
    print(f"Terkirim ke {uri} (database {db}).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(ROOT / "data" / "research"), help="folder CSV riset")
    ap.add_argument("--out", default=None, help="file .cypher (default <dir>/graph.cypher)")
    ap.add_argument("--session", action="append", help="hanya session_id ini (boleh berulang)")
    ap.add_argument("--reset", action="store_true", help="ikutkan fase reset antar soal")
    ap.add_argument("--push", action="store_true", help="kirim langsung ke Neo4j (lihat .env)")
    ap.add_argument("--min-ms", type=int, default=MIN_VISIT_MS, help=f"kunjungan AOI lebih singkat dari ini dibuang (default {MIN_VISIT_MS})")
    a = ap.parse_args()

    sessions, events, patterns = load_dir(a.dir)
    if not (events or patterns):
        sys.exit(f"Tidak ada imu_events.csv / imu_patterns.csv di {a.dir}")
    g = build_graph(sessions, events, patterns, include_reset=a.reset,
                    only_sessions=set(a.session) if a.session else None,
                    aoi=load_aoi(a.dir), min_visit_ms=a.min_ms)
    if not g["soal"]:
        sys.exit("Tidak ada soal yang cocok (cek --session).")
    stmts = statements(g)

    out = a.out or os.path.join(a.dir, "graph.cypher")
    with open(out, "w", encoding="utf-8") as f:
        f.write(to_cypher_text(stmts))
    n = summary(g)
    print(f"{n['peserta']} peserta, {n['soal']} soal, {n['state']} state, {n['transisi']} transisi, "
          f"{n['pola']} pola, {n['langkah']} langkah, {n['zona']} zona, {n['pindah']} pindah tatapan")
    print(f"Ditulis: {out}")
    if a.push:
        push(stmts)


if __name__ == "__main__":
    main()
