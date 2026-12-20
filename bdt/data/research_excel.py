"""Data mode riset (data/research/*.csv) -> satu file Excel yang mudah dibaca (tanpa GUI, mudah dites).

Sheet:
  Overall              satu baris per peserta
  Raport Peserta n     ringkasan tatapan dan IMU per soal
  Timestamp Peserta n  urutan area yang dilihat dan blok yang dimanipulasi per soal

CSV tetap data mentah; file Excel selalu dibuat ulang dari CSV. Satu peserta = nama + usia + gender
yang sama, dan yang dipakai adalah sesi terbarunya. Detik 0 = saat soal dimulai, untuk setiap soal.
"""
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from bdt.config import NORMAL_PATTERN
from bdt.research.summary import device_problems, goal_pattern

BLOCKS = ("A", "B", "C", "D")
OFF_MONITOR = "Di luar monitor"
IMU_DELAY_MS = 300      # STABLE_MS di firmware: gerakan baru dicatat setelah blok diam selama ini
MIN_GAP_MS = 5          # jeda lebih kecil hanya sisa pembulatan milidetik
OFF_TIME_HEAD = "Persentase Waktu di Luar Monitor"      # pembanding untuk OFF_MOVES_HEAD
OFF_MOVES_HEAD = "Gerakan Saat Mata di Luar Monitor"
GENDER_TEXT = {"male": "Laki-laki", "female": "Perempuan"}

NOTE_NO_EYE = "Urutan area tidak terekam di sesi ini."
NOTE_CAMERA = "Selesainya soal di sesi ini ditentukan kamera, bukan IMU: jangan digabung dengan sesi baru."
NOTE_UNSYNCED = ("Detik 0 eye tracker sesi ini belum sama dengan IMU (direkam sebelum sinkronisasi): "
                 "Mata Saat Itu dan persentase gerakan di luar monitor belum akurat.")


def _num(v):
    """'4.10' -> 4.1, '2' -> 2, '' -> None."""
    if v is None or v == "":
        return None
    f = float(v)
    return int(f) if f.is_integer() else f


def _add(*values):
    """Jumlah; None bila ada bagian yang tidak terekam."""
    return None if any(v is None for v in values) else round(sum(values), 2)


def _share(part, total):
    """part / total; None bila tidak terekam atau total 0."""
    return part / total if part is not None and total else None


def _share_fmt(part, total):
    """Format sel persentase yang ikut menampilkan jumlahnya, mis. 55% (6 dari 11). Nilai sel tetap angka."""
    return f'0%" ({part} dari {total})"' if part is not None and total else "0%"


# ---------------------------------------------------------------- peserta

def pick_participants(sessions):
    """Satu sesi (terbaru) per peserta. Mengembalikan ([{no, id, session}], [peringatan])."""
    latest, names = {}, {}
    for s in sorted(sessions, key=lambda s: s["session_id"]):
        name = " ".join(s["name"].split()).casefold()
        key = (name, s["age"], s["gender"])
        latest[key] = s                             # urutan peserta = urutan sesi pertamanya
        if key not in names.setdefault(name, []):
            names[name].append(key)
    warnings = [f"Nama '{latest[keys[0]]['name']}' dipakai dengan usia/gender berbeda: dianggap {len(keys)} "
                "peserta. Bila orangnya sama, samakan usia dan gender di sessions*.csv."
                for keys in names.values() if len(keys) > 1]
    people = [{"no": i, "id": f"P{i:02d}", "session": s} for i, s in enumerate(latest.values(), start=1)]
    return people, warnings


# ---------------------------------------------------------------- urutan kejadian

def gaze_timeline(visits, time_ms):
    """Kunjungan area + jeda di luar monitor, berurutan: [{t_ms, dur_ms, area}]."""
    out, end = [], 0
    for v in sorted(visits, key=lambda v: int(v["seq"])):
        t = int(v["t_ms"])
        dur = min(int(v["dur_ms"]), time_ms - t)        # sesi lama: tatapan lewat dari waktu selesai
        if dur <= 0:
            continue
        if t - end >= MIN_GAP_MS:
            out.append({"t_ms": end, "dur_ms": t - end, "area": OFF_MONITOR})
        out.append({"t_ms": t, "dur_ms": dur, "area": v["zone"]})
        end = max(end, t + dur)
    if time_ms - end >= MIN_GAP_MS:
        out.append({"t_ms": end, "dur_ms": time_ms - end, "area": OFF_MONITOR})
    return out


def area_at(timeline, t_ms):
    """Area yang dilihat pada t_ms; None bila tidak ada data tatapan."""
    area = None
    for row in timeline:
        if row["t_ms"] > t_ms and area is not None:
            break
        area = row["area"]
    return area


def move_text(e):
    states = f"{e['from_node']} → {e['to_node']}"
    if e["kind"] == "flip":
        return f"flip {states}"
    return f"rotasi {abs(int(e['rot_deg'] or 0))}° {states}"


def trial_data(session, i, events, patterns, visits, has_eye):
    """Semua isi Raport dan Timestamp untuk soal ke-i (mulai 1) dari satu sesi."""
    g = lambda k: session.get(f"s{i}_{k}", "")
    lvl, sid = g("level"), session["session_id"]
    mine = lambda rows: [r for r in rows if r["session_id"] == sid and r["level"] == lvl
                         and r.get("phase", "soal") == "soal"]
    time_s = _num(g("time_s"))
    timeline = gaze_timeline(mine(visits), round((time_s or 0) * 1000)) if has_eye else []

    has_imu = _num(g("flips")) is not None
    flips, rots = dict.fromkeys(BLOCKS, 0), dict.fromkeys(BLOCKS, 0)
    moves = []
    for e in sorted(mine(events), key=lambda e: int(e["seq"])):
        if e["kind"] == "flip":
            flips[e["block"]] += 1
        else:
            rots[e["block"]] += abs(int(e["rot_deg"] or 0)) // 90        # 180 derajat = 2 kali
        t = int(e["t_ms"])
        moves.append({"t_ms": t, "block": e["block"], "text": move_text(e),
                      "area": area_at(timeline, max(t - IMU_DELAY_MS, 0))})

    pats = {int(p["seq"]): p["pattern"] for p in mine(patterns)}
    seq = " → ".join(pats[k] for k in sorted(pats))
    if pats and int(session["normal_pattern"]) == int(NORMAL_PATTERN):   # kunci jawaban set gambar ini
        if pats[max(pats)] == goal_pattern(g("variant")):
            seq += " (goal)"
    off_moves = sum(m["area"] == OFF_MONITOR for m in moves) if has_eye and has_imu else None
    off_s = _num(g("block_time"))
    return {"variant": g("variant"), "status": g("status"), "time_s": time_s,
            "zones": [_num(g(k)) for k in ("b1", "b2", "b3", "b4")],
            "timer": _num(g("aoi1")), "soal": _num(g("aoi2")), "off": off_s,
            "flips": [flips[b] if has_imu else None for b in BLOCKS],
            "rots": [rots[b] if has_imu else None for b in BLOCKS],
            "n_flips": _num(g("flips")), "n_rots": _num(g("rots")), "sequence": seq,
            "off_time_share": _share(off_s, time_s),
            "off_moves": off_moves, "off_share": _share(off_moves, len(moves)),
            "timeline": timeline, "moves": moves}


def session_problems(s):
    """Catatan alat satu sesi (kosong = tidak ada masalah tercatat)."""
    split = lambda k: [x for x in s.get(k, "").split(";") if x]
    out = device_problems({"stuck": split("imu_stuck"), "dropped": split("imu_dropped")})
    if split("diag_uncalibrated"):
        out.append("sisi diagonal belum dikalibrasi: " + ", ".join(split("diag_uncalibrated")))
    return out


def participant_data(person, events, patterns, visits):
    """Tambahkan 'trials' dan 'notes' ke satu peserta."""
    s = person["session"]
    mine = [v for v in visits if v["session_id"] == s["session_id"]]
    problems = session_problems(s)
    notes = ["Catatan alat: " + "; ".join(problems) + "."] if problems else []
    if s.get("solved_by") != "imu":
        notes.append(NOTE_CAMERA)
    if not mine:
        notes.append(NOTE_NO_EYE)
    elif all(int(v["t_ms"]) == 0 for v in mine if int(v["seq"]) == 1):
        # sebelum sinkronisasi, detik 0 = tatapan pertama, jadi kunjungan pertama selalu 0
        notes.append(NOTE_UNSYNCED)
    n = int(s["n_trials"])
    trials = [trial_data(s, i, events, patterns, mine, bool(mine)) for i in range(1, n + 1)]
    return {**person, "trials": trials, "notes": notes, "problems": problems}


# ---------------------------------------------------------------- Excel

_HEAD = PatternFill("solid", fgColor="DCE6F1")
_OFF = PatternFill("solid", fgColor="FFF2CC")
_LINE = Border(*[Side(style="thin", color="BFBFBF")] * 4)
_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _put(ws, row, col, value, fmt=None, head=False, fill=None):
    c = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str):
        c.data_type = "s"                       # nama berawalan '=' bukan rumus
    c.alignment, c.border = _CENTER, _LINE
    if head:
        c.font, c.fill = Font(bold=True), _HEAD
    elif fill is not None:
        c.fill = fill
    if fmt:
        c.number_format = fmt
    return c


def _table(ws, row, columns):
    """Satu baris judul + satu baris isi mulai kolom B. columns: [(judul, nilai, format)]."""
    for i, (title, value, fmt) in enumerate(columns, start=2):
        _put(ws, row, i, title, head=True)
        _put(ws, row + 1, i, value, fmt)


def _title(ws, row, text, size=12):
    c = ws.cell(row=row, column=2, value=text)
    c.data_type = "s"
    c.font = Font(bold=True, size=size)


def _widths(ws, widths):
    ws.column_dimensions["A"].width = 3
    for i, w in enumerate(widths, start=2):
        ws.column_dimensions[get_column_letter(i)].width = w


def _page(ws):
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _heading(ws, p):
    """Identitas peserta dan catatan; mengembalikan baris kosong berikutnya."""
    s = p["session"]
    _title(ws, 1, f"{p['id']} · {s['name']}", 14)
    ws.cell(row=2, column=2, value=f"Sesi {s['session_id']}")
    row = 3
    for note in p["notes"]:
        ws.cell(row=row, column=2, value=note).font = Font(italic=True, color="C00000")
        row += 1
    return row + 1


def _overall(ws, people):
    n = max(len(p["trials"]) for p in people)
    soal = range(1, n + 1)
    heads = (["ID", "Nama", "Usia", "Gender"]
             + [f"Waktu Penyelesaian Soal {i}" for i in soal] + [f"Status Soal {i}" for i in soal]
             + [f"Total Waktu Melihat Soal {i}" for i in soal]
             + [h for i in soal for h in (f"Total Flip Soal {i}", f"Total Rotasi Soal {i}")]
             + ["Total Waktu Melihat Soal", "Total Waktu Melihat Timer", "Total Waktu di Luar Monitor",
                OFF_TIME_HEAD, OFF_MOVES_HEAD, "Catatan Alat"])
    for c, h in enumerate(heads, start=2):
        _put(ws, 3, c, h, head=True)
    _title(ws, 1, "Overall (waktu dalam detik)", 14)
    for r, p in enumerate(people, start=4):
        s, t = p["session"], p["trials"]
        pad = [None] * (n - len(t))
        off, time_s = (_add(*(x[k] for x in t)) for k in ("off", "time_s"))
        off_moves, n_moves = _add(*(x["off_moves"] for x in t)), sum(len(x["moves"]) for x in t)
        row = ([p["id"], s["name"], _num(s["age"]), GENDER_TEXT.get(s["gender"], s["gender"])]
               + [x["time_s"] for x in t] + pad + [x["status"] for x in t] + pad
               + [x["soal"] for x in t] + pad
               + [v for x in t for v in (x["n_flips"], x["n_rots"])] + pad * 2
               + [_add(*(x[k] for x in t)) for k in ("soal", "timer", "off")]
               + [_share(off, time_s), _share(off_moves, n_moves), "; ".join(p["problems"]) or "-"])
        fmts = {OFF_TIME_HEAD: "0%", OFF_MOVES_HEAD: _share_fmt(off_moves, n_moves)}
        for c, (h, v) in enumerate(zip(heads, row), start=2):
            _put(ws, r, c, v, fmts.get(h, "0.00" if "Waktu" in h else None))
    _widths(ws, [7, 20, 7, 12] + [21] * (len(heads) - 5) + [40])
    ws.row_dimensions[3].height = 34
    ws.freeze_panes = "D4"
    _page(ws)


def _raport(ws, p):
    row = _heading(ws, p)
    for i, t in enumerate(p["trials"], start=1):
        _title(ws, row, f"Soal {i} ({t['variant']}), waktu dalam detik")
        _table(ws, row + 1,
               [(f"Waktu Penyelesaian Soal {i}", t["time_s"], "0.00"), (f"Status Soal {i}", t["status"], None)]
               + [(f"Waktu Melihat Soal Bagian {b}", v, "0.00") for b, v in zip(BLOCKS, t["zones"])]
               + [("Waktu Melihat Timer", t["timer"], "0.00"), ("Total Waktu Melihat Soal", t["soal"], "0.00"),
                  ("Waktu di Luar Monitor", t["off"], "0.00"),
                  (OFF_TIME_HEAD, t["off_time_share"], "0%"),
                  (OFF_MOVES_HEAD, t["off_share"], _share_fmt(t["off_moves"], len(t["moves"])))])
        _table(ws, row + 4,
               [(f"Flip Block {b}", v, None) for b, v in zip(BLOCKS, t["flips"])]
               + [(f"Rotasi Block {b}", v, None) for b, v in zip(BLOCKS, t["rots"])]
               + [("Total Flip", t["n_flips"], None), ("Total Rotasi", t["n_rots"], None),
                  ("Sequence", t["sequence"], None)])
        ws.row_dimensions[row + 1].height = ws.row_dimensions[row + 4].height = 34
        ws.row_dimensions[row + 5].height = 15 * (len(t["sequence"]) // 60 + 1)
        row += 8
    for text in ("Rotasi dihitung per 90° (180° = 2 kali).",
                 f"{OFF_TIME_HEAD} = Waktu di Luar Monitor ÷ Waktu Penyelesaian, pembanding untuk {OFF_MOVES_HEAD}."):
        ws.cell(row=row, column=2, value=text).font = Font(italic=True)
        row += 1
    _widths(ws, [17] * 10 + [62])
    _page(ws)


def _timestamp(ws, p):
    row = _heading(ws, p)
    for i, t in enumerate(p["trials"], start=1):
        _title(ws, row, f"Soal {i} ({t['variant']}), detik sejak Soal {i} dimulai")
        row += 1
        for c, h in ((2, "Timestamp"), (3, "Area Yang Dilihat"), (4, "Durasi"), (6, "Timestamp"),
                     (7, "Block Yang Dimanipulasi"), (8, "Gerakan"), (9, "Mata Saat Itu")):
            _put(ws, row, c, h, head=True)
        for k, v in enumerate(t["timeline"], start=1):
            fill = _OFF if v["area"] == OFF_MONITOR else None
            _put(ws, row + k, 2, v["t_ms"] / 1000, "0.00", fill=fill)
            _put(ws, row + k, 3, v["area"], fill=fill)
            _put(ws, row + k, 4, v["dur_ms"] / 1000, "0.00", fill=fill)
        for k, m in enumerate(t["moves"], start=1):
            fill = _OFF if m["area"] == OFF_MONITOR else None
            _put(ws, row + k, 6, m["t_ms"] / 1000, "0.00", fill=fill)
            _put(ws, row + k, 7, m["block"], fill=fill)
            _put(ws, row + k, 8, m["text"], fill=fill)
            _put(ws, row + k, 9, m["area"] if m["area"] in (None, OFF_MONITOR) else f"Melihat {m['area']}",
                 fill=fill)
        row += max(len(t["timeline"]), len(t["moves"])) + 3     # Soal berikutnya di bawah daftar terpanjang
    for text in ("Kedua daftar berdiri sendiri: baris yang sejajar tidak berarti waktunya sama.",
                 f"Mata Saat Itu dilihat {IMU_DELAY_MS} milidetik sebelum timestamp blok, karena IMU baru "
                 "mencatat gerakan setelah blok diam selama itu."):
        ws.cell(row=row, column=2, value=text).font = Font(italic=True)
        row += 1
    _widths(ws, [12, 20, 10, 4, 12, 18, 24, 18])
    _page(ws)


def build_workbook(sessions, events, patterns, visits):
    """Mengembalikan (Workbook, daftar data peserta, daftar peringatan)."""
    picked, warnings = pick_participants(sessions)
    people = [participant_data(p, events, patterns, visits) for p in picked]
    if not people:
        raise ValueError("tidak ada sesi riset")
    wb = Workbook()
    wb.active.title = "Overall"
    _overall(wb.active, people)
    for p in people:
        _raport(wb.create_sheet(f"Raport Peserta {p['no']}"), p)
        _timestamp(wb.create_sheet(f"Timestamp Peserta {p['no']}"), p)
        warnings += [f"{p['id']} {p['session']['name']}: {n}" for n in p["notes"]]
    return wb, people, warnings
