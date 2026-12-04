import csv

from bdt.data.sequence_log import (EVENT_FIELDS, EVENTS_FILE, PATTERNS_FILE, pattern_fields,
                                   write_sequence)
from bdt.sensors.imu_receiver import ImuTracker, parse

T0 = 1_700_000_000.0


def feed(t, bid, n, face, code, now):
    t.feed(parse(f"KBS5\t{bid}\t{n}\t{face}\t{code}\t1\tKBX"), f"10.0.0.{bid}", now)


def sample_sequence():
    """Level 1: C dibalik ke merah, lalu A flip putih -> putih (self-loop). Level 5: D diputar."""
    t = ImuTracker()
    for bid, face in zip((1, 2, 3, 4), (3, 2, 0, 0)):
        feed(t, bid, 1, face, 1, T0)
    t.set_level(1, now=T0)
    feed(t, 3, 2, 1, 2, T0 + 1.5)
    feed(t, 1, 2, 0, 1, T0 + 3.0)
    t.set_level(5, now=T0 + 10)
    feed(t, 4, 2, 4, 6, T0 + 11)
    feed(t, 4, 3, 4, 3, T0 + 12)
    return t.finish()


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_tulis_event_dan_pola(tmp_path):
    n = write_sequence("20261203-101500", sample_sequence(), {1: "1b", 5: "5b"}, out_dir=tmp_path)
    assert n == (4, 6)

    ev = read(tmp_path / EVENTS_FILE)
    assert list(ev[0]) == EVENT_FIELDS
    assert [(r["level"], r["variant"], r["seq"], r["block"], r["kind"]) for r in ev] == [
        ("1", "1b", "1", "C", "flip"), ("1", "1b", "2", "A", "flip"),
        ("5", "5b", "1", "D", "flip"), ("5", "5b", "2", "D", "rotate")]
    assert (ev[0]["from_node"], ev[0]["to_node"], ev[0]["t_ms"]) == ("C1", "C2", "1500")
    assert (ev[0]["from_face"], ev[0]["to_face"]) == ("+X", "-X")
    assert ev[1]["self_loop"] == "1" and ev[1]["from_node"] == ev[1]["to_node"] == "A1"
    assert ev[3]["rot_deg"] == "90" and (ev[3]["from_node"], ev[3]["to_node"]) == ("D6", "D3")
    assert ev[0]["session_id"] == "20261203-101500"

    pat = read(tmp_path / PATTERNS_FILE)
    assert list(pat[0]) == pattern_fields("ABCD")
    assert [(r["level"], r["seq"], r["pattern"]) for r in pat] == [
        ("1", "0", "1111"), ("1", "1", "1121"), ("1", "2", "1121"),
        ("5", "0", "1121"), ("5", "1", "1126"), ("5", "2", "1123")]
    assert (pat[1]["A"], pat[1]["B"], pat[1]["C"], pat[1]["D"]) == ("1", "1", "2", "1")


def test_sesi_kedua_ditambahkan_tanpa_header_ulang(tmp_path):
    write_sequence("s1", sample_sequence(), out_dir=tmp_path)
    write_sequence("s2", sample_sequence(), out_dir=tmp_path)
    ev = read(tmp_path / EVENTS_FILE)
    assert [r["session_id"] for r in ev] == ["s1"] * 4 + ["s2"] * 4
    assert ev[0]["variant"] == ""                       # varian tidak diberikan


def test_blok_belum_terbaca_ditulis_kosong(tmp_path):
    t = ImuTracker()
    feed(t, 1, 1, 3, 1, T0)
    t.set_level(1, now=T0)
    write_sequence("s", t.finish(), out_dir=tmp_path)
    pat = read(tmp_path / PATTERNS_FILE)[0]
    assert (pat["A"], pat["B"], pat["pattern"]) == ("1", "", "1---")
    assert not (tmp_path / EVENTS_FILE).exists()         # tanpa event: file tidak dibuat
