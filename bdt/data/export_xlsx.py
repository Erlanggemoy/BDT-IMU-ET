"""Ekspor sessions.csv ke Excel: tiga sheet (Overall, Eye Tracker, IMU), satu baris per sesi.

File Excel dibuat ulang seluruhnya dari data sesi, jadi aman bila format diubah. Bila file sedang
terbuka di Excel (Windows mengunci file), penyimpanan dilewati dan dicoba lagi pada sesi berikutnya;
data tetap aman di sessions.csv.
"""
import os

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from bdt.config import BASE_DIR
from bdt.data.results import MAX_LEVELS, load_sessions

XLSX_PATH = os.path.join(BASE_DIR, "data", "Data BDT IMU ET.xlsx")
FIRST_ROW, FIRST_COL = 2, 2        # tabel mulai di B2 (kolom A dan baris 1 kosong, seperti draf)
BLOCK_NOTE = ("Perkiraan: waktu penyelesaian dikurangi waktu melihat timer (AOI 1) dan soal (AOI 2). "
              "Termasuk saat berkedip atau melihat di luar layar.")
_HEAD_FILL = PatternFill("solid", fgColor="DDEBF7")


def _levels(prefix):
    return [f"{prefix} Level {i}" for i in range(1, MAX_LEVELS + 1)]


def _ident(s, no):
    return [no, s["session_id"], s["name"], s["age"], s["gender"]]


IDENT_HEAD = ["No", "ID Sesi", "Nama", "Usia", "Gender"]


def _div(a, b):
    return None if a is None or not b else round(a / b, 2)


def _block_time(s):
    """Perkiraan waktu melihat balok = total - AOI1 - AOI2 (None bila eye tracker tidak aktif)."""
    if s["aoi1_time"] is None or s["aoi2_time"] is None:
        return None
    return round(max(s["total_time"] - s["aoi1_time"] - s["aoi2_time"], 0.0), 2)


def _sum_cells(values):
    got = [v for v in values if v is not None]
    return round(sum(got), 2) if got else None


def overall_rows(sessions):
    head = (IDENT_HEAD + _levels("Waktu") + [
        "Total Waktu Penyelesaian", "Rata-rata waktu", "Total waktu melihat Soal",
        "Rata-rata waktu melihat soal", "Total waktu melihat timer", "Total waktu melihat balok",
        "Total Rotasi", "Total Flip", "Level dilewati"])
    rows = []
    for no, s in enumerate(sessions, 1):
        n = s["n_levels"]
        skipped = ", ".join(str(x) for x in s["skipped"])
        rows.append(_ident(s, no) + s["level_times"] + [
            s["total_time"], _div(s["total_time"], n), s["aoi2_time"], _div(s["aoi2_time"], n),
            s["aoi1_time"], _block_time(s), s["rots"], s["flips"], skipped or None])
    return head, rows


def eye_rows(sessions):
    head = (IDENT_HEAD + [f"Waktu melihat soal Level {i}" for i in range(1, MAX_LEVELS + 1)] + [
        "Total waktu melihat soal", "Total waktu melihat timer", "Total waktu melihat blok",
        "Total waktu penyelesaian"])
    rows = []
    for no, s in enumerate(sessions, 1):
        rows.append(_ident(s, no) + s["aoi2_levels"] + [
            s["aoi2_time"], s["aoi1_time"], _block_time(s), s["total_time"]])
    head_b = ["No", "ID Sesi", "Nama", "Waktu melihat B1", "Waktu melihat B2", "Waktu melihat B3", "Waktu melihat B4"]
    rows_b = [[no, s["session_id"], s["name"]] + s["b"] for no, s in enumerate(sessions, 1)]
    return head, rows, head_b, rows_b


def imu_rows(sessions):
    head = (IDENT_HEAD + _levels("Flip") + ["Total Flip"] + _levels("Rotasi") + ["Total Rotasi"])
    rows = [_ident(s, no) + s["flips_levels"] + [s["flips"]] + s["rots_levels"] + [s["rots"]]
            for no, s in enumerate(sessions, 1)]
    return head, rows


def _write_table(ws, head, rows, col0=FIRST_COL, row0=FIRST_ROW, note_on=None):
    for j, h in enumerate(head):
        c = ws.cell(row=row0, column=col0 + j, value=h)
        c.font = Font(bold=True)
        c.fill = _HEAD_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if note_on and h == note_on[0]:
            c.comment = Comment(note_on[1], "BDT")
        width = 20 if h == "Nama" else (18 if h == "ID Sesi" else 14)
        ws.column_dimensions[get_column_letter(col0 + j)].width = width
    ws.row_dimensions[row0].height = 45
    for i, r in enumerate(rows, 1):
        for j, v in enumerate(r):
            c = ws.cell(row=row0 + i, column=col0 + j, value=v)
            if isinstance(v, float):
                c.number_format = "0.00"


def build_workbook(sessions):
    wb = Workbook()
    ws = wb.active
    ws.title = "Overall"
    head, rows = overall_rows(sessions)
    _write_table(ws, head, rows, note_on=("Total waktu melihat balok", BLOCK_NOTE))
    ws.freeze_panes = "E3"

    ws = wb.create_sheet("Eye Tracker")
    head, rows, head_b, rows_b = eye_rows(sessions)
    _write_table(ws, head, rows, note_on=("Total waktu melihat blok", BLOCK_NOTE))
    _write_table(ws, head_b, rows_b, col0=FIRST_COL + len(head) + 1)      # tabel B1-B4 di samping
    ws.freeze_panes = "E3"

    ws = wb.create_sheet("IMU")
    head, rows = imu_rows(sessions)
    _write_table(ws, head, rows)
    ws.freeze_panes = "E3"
    return wb


def export_xlsx(sessions=None, path=XLSX_PATH):
    """Buat ulang file Excel dari sesi. True bila tersimpan; False bila gagal (mis. file terbuka di Excel)."""
    if sessions is None:
        sessions = load_sessions()
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        build_workbook(sessions).save(tmp)
        os.replace(tmp, path)
        return True
    except OSError as e:
        print(f">>> Gagal menyimpan Excel ({e}). Tutup file di Excel; akan dicoba lagi pada sesi berikutnya. "
              f"Data aman di sessions.csv.")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
