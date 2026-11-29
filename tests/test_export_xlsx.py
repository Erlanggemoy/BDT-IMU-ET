import datetime
import os

from openpyxl import load_workbook

from bdt.data import export_xlsx
from bdt.data.export_xlsx import build_workbook, export_xlsx as export, overall_rows
from bdt.data.results import append_session, load_sessions, make_session_row

NOW = datetime.datetime(2026, 11, 17, 10, 30, 5)


def data(name="Budi", n=2, total=60.0, aoi1=5.0, aoi2=20.0, imu=True, age=20, skipped=(), eye=True):
    aoi = {"AOI1": aoi1, "AOI2": aoi2, "B1": 1.0, "B2": 2.0, "B3": 3.0, "B4": 4.0}
    if not eye:
        aoi = {k: 0.0 for k in aoi}
    return {
        "name": name, "age_real": age, "total_time": total, "skipped": list(skipped),
        "levels": [round(total / n, 2)] * n, "aoi": aoi,
        "aoi_levels": {i: {"AOI2": aoi2 / n} for i in range(1, n + 1)},
        "imu": {"total": {"flips": 6, "rots": 4, "deg": 360},
                "levels": {1: {"flips": 5, "rots": 1, "deg": 90}}} if imu else None,
    }


def sessions_from(tmp_path, *datas):
    path = str(tmp_path / "s.csv")
    for i, d in enumerate(datas):
        append_session(make_session_row(d, "male", now=NOW + datetime.timedelta(seconds=i)), path)
    return load_sessions(path)


def cell(ws, ref):
    return ws[ref].value


def test_tiga_sheet_dan_posisi_header(tmp_path):
    wb = build_workbook(sessions_from(tmp_path, data()))
    assert wb.sheetnames == ["Overall", "Eye Tracker", "IMU"]
    ws = wb["Overall"]
    assert cell(ws, "A1") is None and cell(ws, "A2") is None            # margin seperti draf
    assert [cell(ws, f"{c}2") for c in "BCDEF"] == ["No", "ID Sesi", "Nama", "Usia", "Gender"]
    assert cell(ws, "G2") == "Waktu Level 1"


def test_overall_isi_baris(tmp_path):
    ws = build_workbook(sessions_from(tmp_path, data(skipped=[2])))["Overall"]
    row = {ws.cell(row=2, column=c).value: ws.cell(row=3, column=c).value for c in range(2, 40)
           if ws.cell(row=2, column=c).value}
    assert row["No"] == 1 and row["Nama"] == "Budi" and row["ID Sesi"] == "20261117-103005"
    assert (row["Waktu Level 1"], row["Waktu Level 2"], row["Waktu Level 3"]) == (30.0, 30.0, None)
    assert row["Total Waktu Penyelesaian"] == 60.0 and row["Rata-rata waktu"] == 30.0
    assert (row["Total waktu melihat Soal"], row["Rata-rata waktu melihat soal"]) == (20.0, 10.0)
    assert row["Total waktu melihat timer"] == 5.0
    assert row["Total waktu melihat balok"] == 35.0                    # 60 - 5 - 20
    assert (row["Total Rotasi"], row["Total Flip"], row["Level dilewati"]) == (4, 6, "2")


def test_eye_tracker_sheet_dan_tabel_b_di_samping(tmp_path):
    ws = build_workbook(sessions_from(tmp_path, data(), data("Sari", age=30)))["Eye Tracker"]
    heads = [ws.cell(row=2, column=c).value for c in range(2, 40)]
    assert "Waktu melihat soal Level 1" in heads and "Total waktu melihat blok" in heads
    left_end = 2 + 5 + 8 + 4                                          # kolom setelah tabel kiri
    assert ws.cell(row=2, column=left_end).value is None              # satu kolom pemisah
    assert [ws.cell(row=2, column=left_end + 1 + j).value for j in range(3)] == ["No", "ID Sesi", "Nama"]
    assert [ws.cell(row=3, column=left_end + 4 + j).value for j in range(4)] == [1.0, 2.0, 3.0, 4.0]
    assert [ws.cell(row=4, column=left_end + 2).value] == [ws.cell(row=4, column=3).value]   # ID sesi sama
    assert sum(1 for r in range(1, 30) for c in range(1, 40) if ws.cell(row=r, column=c).value == "Waktu melihat B1") == 1


def test_imu_sheet(tmp_path):
    ws = build_workbook(sessions_from(tmp_path, data()))["IMU"]
    heads = [ws.cell(row=2, column=c).value for c in range(2, 30)]
    assert heads[5] == "Flip Level 1" and "Total Flip" in heads and "Rotasi Level 8" in heads and "Total Rotasi" in heads
    flip1 = heads.index("Flip Level 1") + 2
    assert [ws.cell(row=3, column=flip1 + j).value for j in range(3)] == [5, 0, None]
    assert all(h == h.strip() for h in heads if h)                    # tanpa spasi di ujung


def test_tanpa_imu_dan_tanpa_eye_tracker_kosong(tmp_path):
    ss = sessions_from(tmp_path, data(imu=False, eye=False))
    head, rows = overall_rows(ss)
    r = dict(zip(head, rows[0]))
    assert r["Total Rotasi"] is None and r["Total Flip"] is None
    assert r["Total waktu melihat Soal"] is None and r["Total waktu melihat balok"] is None
    assert r["Total Waktu Penyelesaian"] == 60.0


def test_catatan_pada_header_balok(tmp_path):
    ws = build_workbook(sessions_from(tmp_path, data()))["Overall"]
    c = next(ws.cell(row=2, column=i) for i in range(2, 40) if ws.cell(row=2, column=i).value == "Total waktu melihat balok")
    assert c.comment is not None and "Perkiraan" in c.comment.text


def test_export_menulis_file_dan_bisa_dibuka(tmp_path):
    out = str(tmp_path / "data" / "x.xlsx")
    assert export(sessions_from(tmp_path, data(), data("Sari")), out) is True
    wb = load_workbook(out)
    assert wb["Overall"].cell(row=4, column=4).value == "Sari"
    assert not os.path.exists(out + ".tmp")


def test_export_gagal_bila_file_terkunci_tidak_merusak(tmp_path, monkeypatch, capsys):
    out = str(tmp_path / "x.xlsx")
    ss = sessions_from(tmp_path, data())
    assert export(ss, out)
    before = open(out, "rb").read()

    def locked(*a, **k):
        raise PermissionError("file dipakai Excel")
    monkeypatch.setattr(export_xlsx.os, "replace", locked)
    assert export(ss + ss, out) is False
    assert open(out, "rb").read() == before                           # file lama utuh
    assert not os.path.exists(out + ".tmp")
    assert "Gagal menyimpan Excel" in capsys.readouterr().out


def test_tanpa_sesi_tetap_menghasilkan_header(tmp_path):
    out = str(tmp_path / "kosong.xlsx")
    assert export([], out)
    assert load_workbook(out)["IMU"]["B2"].value == "No"
