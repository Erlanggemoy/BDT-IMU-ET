## Instalasi

### 1. Persiapan Environment

Buat dan aktifkan virtual environment (opsional tapi direkomendasikan). Untuk BDT IMU Eye Tracker menggunakan python versi 3.10 dikarenakan library dari Tobii Eye Tracker hanya kompatible dengan versi tersebut. Untuk library tobii eye tracker 5/tobii stream engine ada dilink berikut:

Tobii Stream Engine
[Tobii Stream Engine](https://www.nuget.org/api/v2/package/Tobii.StreamEngine.Native/2.2.2.363)

```bash
# Windows
python -m venv venv
.\venv\Scripts\activate

# Unix/Linux/MacOS
python -m venv venv
source venv/bin/activate
```
# Untuk Python versi 3.10
py -3.10 -m venv venv310
source venv310/Scripts/activate

### 2. Instal Dependensi

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Konfigurasi

1. Salin file `.env.example` ke `.env`:
   ```bash
   copy .env.example .env
   ```
2. Edit file `.env` dan sesuaikan dengan konfigurasi database Anda.

### 4. Unduh File Berukuran Besar (Opsional)

Jika menggunakan Git LFS untuk file-file berukuran besar, jalankan perintah berikut:

```bash
git lfs install
git lfs pull
```

### 5. Setup Library Intel MKL (Windows)

Untuk pengguna Windows dengan processor Intel:
1. Salin file `DLL/svml_dispmd.dll` ke folder `C:\Windows\System32\`

## Menjalankan Aplikasi

Di Windows, klik dua kali `Beyond BDT.bat`. Launcher ini pindah ke folder proyek, mengaktifkan
`venv310`, lalu menjalankan aplikasi.

Atau lewat terminal, dari folder proyek dengan virtual environment aktif:

```bash
python main_rotasi.py
```

`legacy/main.py` adalah versi lama sebelum refactor dan hanya disimpan sebagai referensi
(lihat [legacy/README.md](legacy/README.md)).

## Struktur Kode

| File | Isi |
|---|---|
| `main_rotasi.py` | Titik masuk: setup awal, jendela tes (`TimeIn`), alur level, timer, tatapan, IMU |
| `config.py` | Semua flag dari `.env` dan tabel level |
| `player_input.py` | Form input pemain |
| `camera_pipeline.py` | Pipeline kamera per frame: YOLO, baca sisi balok, tracker, cek level, MediaPipe |
| `result_pages.py` | Halaman hasil, hasil IMU, dan leaderboard |
| `dialogs.py` | Dialog Camera Settings dan Detection Check |
| `session_summary.py` | Perhitungan dan ringkasan hasil sesi |
| `scoring.py` | Usia kognitif dan cognitive fitness |
| `block_layout.py` | Cek susunan persegi dan urutan kuadran balok |
| `rotation_tracker.py` | Hitungan rotasi, flip, dan angkat balok dari kamera |
| `imu_receiver.py` | Penerima blok IMU lewat UDP |
| `aoi.py` | Durasi tatapan per area (AOI) |
| `results.py`, `export_xlsx.py` | `data/sessions.csv`, leaderboard, ekspor Excel |
| `sql_export.py`, `db_sync.py` | File SQL peserta dan pengirimannya ke PostgreSQL |
| `workers.py`, `model_loader.py` | Thread YOLO dan pemuatan model |
| `camera_settings.py`, `assets.py`, `audio.py`, `logging_setup.py` | Setelan kamera, gambar label, audio, log error |
| `tools/` | `bdt_receiver.py` (pantau IMU), `imu_simulator.py` (uji tanpa perangkat) |
| `tests/` | Test pytest, jalankan dengan `python -m pytest` |
###
