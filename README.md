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

`main_rotasi.py` adalah titik masuk (dipanggil oleh `Beyond BDT.bat`): setup awal, jendela tes
(`TimeIn`), alur level, timer, tatapan, dan IMU. Modul lain ada di paket `bdt/`:

| Folder | File | Isi |
|---|---|---|
| `bdt/` | `config.py` | Semua flag dari `.env`, tabel level, dan `BASE_DIR` (folder proyek) |
| | `audio.py`, `logging_setup.py` | Audio dan log error (`runtime_errors.log`) |
| `bdt/ui/` | `game_layout.py` | Layout jendela tes; ukuran per mode tampilan di tabel `LAYOUT` |
| | `result_pages.py` | Halaman hasil, hasil IMU, dan leaderboard |
| | `dialogs.py` | Dialog Camera Settings dan Detection Check |
| | `player_input.py` | Form input pemain |
| `bdt/vision/` | `camera_pipeline.py` | Pipeline kamera per frame: YOLO, baca sisi balok, tracker, cek level, MediaPipe |
| | `block_layout.py` | Cek susunan persegi dan urutan kuadran balok |
| | `rotation_tracker.py` | Hitungan rotasi, flip, dan angkat balok dari kamera |
| | `camera_settings.py`, `assets.py` | Setelan kamera (`camera_settings.json`) dan gambar label sisi |
| | `workers.py`, `model_loader.py` | Thread YOLO dan pemuatan model |
| `bdt/sensors/` | `imu_receiver.py` | Penerima blok IMU lewat UDP |
| | `eyetracker_module.py` | Eye tracker Tobii (DLL di folder `DLL/`) |
| | `aoi.py` | Durasi tatapan per area (AOI) |
| `bdt/data/` | `scoring.py`, `session_summary.py` | Usia kognitif, cognitive fitness, ringkasan sesi |
| | `results.py`, `export_xlsx.py` | `data/sessions.csv`, leaderboard, ekspor Excel |
| | `sql_export.py`, `db_sync.py` | File SQL peserta dan pengirimannya ke PostgreSQL |

Folder lain: `tools/` (`bdt_receiver.py` untuk memantau IMU, `imu_simulator.py` untuk uji tanpa
perangkat), `tests/` (jalankan dengan `python -m pytest`), `cron/` (pengirim SQL), dan `legacy/`
(versi lama sebelum refactor).

###
