# Beyond BDT

Block Design Test (BDT) digital untuk mengukur kemampuan visuospasial. Pemain menyusun empat balok
fisik agar sama dengan pola di layar. Selama tes, aplikasi mencatat:

- **waktu penyelesaian** per level, lewat kamera dan deteksi balok YOLO (di mode riset: lewat blok IMU);
- **ke mana pemain melihat**, lewat eye tracker Tobii (area tatapan atau AOI);
- **cara balok dimanipulasi** (jumlah flip dan rotasi), lewat blok IMU berbasis Arduino Nano 33 IoT.

Hasilnya ditampilkan di layar, disimpan ke CSV dan Excel, dan dapat dikirim ke PostgreSQL.

```
 Form pemain  →  Pengaturan  →  Tes 8 level  →  Halaman hasil  →  Leaderboard
 (nama, usia)    (kamera,       (deteksi        (waktu, AOI,      (Retry /
                 deteksi, IMU)   otomatis)       IMU)              Ganti Pemain)
```

---

## Daftar isi

- [Mulai cepat](#mulai-cepat)
- [Instalasi lengkap](#instalasi-lengkap)
- [Konfigurasi `.env`](#konfigurasi-env)
- [Alur tes](#alur-tes)
- [Mode riset](#mode-riset)
- [Data yang dicatat](#data-yang-dicatat)
- [Struktur kode](#struktur-kode)
- [Alat bantu](#alat-bantu)
- [Pengujian](#pengujian)
- [Pemecahan masalah](#pemecahan-masalah)

---

## Mulai cepat

Untuk Windows, dengan Python 3.10, webcam, dan (opsional) eye tracker Tobii.

```powershell
py -3.10 -m venv venv310
venv310\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Lalu klik dua kali **`Beyond BDT.bat`**. Launcher ini pindah ke folder proyek, mengaktifkan
`venv310`, dan menjalankan `main_rotasi.py`.

> [!NOTE]
> Tanpa eye tracker atau blok IMU, aplikasi tetap berjalan. Data tatapan dan data IMU dibiarkan
> kosong di hasil.

---

## Instalasi lengkap

### 1. Python 3.10

Python yang dipakai harus **3.10**, karena library Tobii Stream Engine hanya kompatibel dengan versi itu.

```powershell
py -3.10 -m venv venv310
venv310\Scripts\activate          # PowerShell / cmd
source venv310/Scripts/activate   # Git Bash
```

### 2. Dependensi

```powershell
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. File pendukung

| File | Sumber | Letak |
|---|---|---|
| `tobii_stream_engine.dll` | [Tobii Stream Engine 2.2.2](https://www.nuget.org/api/v2/package/Tobii.StreamEngine.Native/2.2.2.363) (ekstrak dari paket NuGet) | `DLL/` |
| `svml_dispmd.dll` | Sudah ada di `DLL/` | Salin ke `C:\Windows\System32\` (Windows dengan prosesor Intel) |
| Model YOLO | Sudah ada di repo | `MODEL/exp7/weights/best.pt` (atau `MODEL/bantal/bantal.pt` dengan `MODEL_BANTAL=true`) |

### 4. Konfigurasi

```powershell
copy .env.example .env
```

Isi kredensial database jika memakai sinkronisasi PostgreSQL. Semua flag lain sudah punya nilai
default yang wajar; penjelasannya ada di bagian [berikutnya](#konfigurasi-env).

---

## Konfigurasi `.env`

Semua flag dibaca oleh `bdt/config.py`. Nilai di `.env` menimpa variabel lingkungan yang sudah ada
di terminal.

### Tampilan dan tes

| Flag | Default | Fungsi |
|---|---|---|
| `DISPLAY_HALF` | `true` | `true` = jendela setengah layar (960×560), `false` = layar penuh (1200×800) |
| `HIDE_CAMERA` | `false` | Sembunyikan preview kamera; hanya timer dan soal yang tampil |
| `MAX_LEVEL` | `8` | Jumlah level yang dimainkan (1–8) |
| `CUSTOM_LEVEL` | kosong | Paksa varian soal, mis. `1a,2b,3c,4d,5d,6c,7b,8a`. Kosong = acak dari varian a–d |
| `NORMAL_PATTERN` | `true` | `true` = soal dari `FILES/TEST_RANDOM_1500x1500`, `false` = dari `FILES/TEST_RANDOM_OTAK_ATIK` |
| `COUNTDOWN_SECONDS` | `3` | Hitung mundur sebelum level 1 |
| `SHOW_COGNITIVE_AGE` | `true` | Tampilkan kartu Usia Kognitif di halaman hasil (perhitungan dan SQL tetap jalan) |
| `ENABLE_SOUND` | `false` | Putar audio. Dimatikan secara default karena pemutaran memblokir GUI sampai selesai |

### Deteksi dan performa

| Flag | Default | Fungsi |
|---|---|---|
| `MODEL_BANTAL` | `false` | Pakai model `MODEL/bantal` sebagai pengganti `MODEL/exp7` |
| `YOLO_SKIP_FRAMES` | `2` | YOLO dijalankan tiap N+1 frame (0 = tiap frame) |
| `MEDIAPIPE_SKIP_FRAMES` | `2` | Deteksi tangan MediaPipe tiap N+1 frame |
| `ROTATION_STABLE_FRAMES` | `6` | Nilai awal "Stable frames" di Detection Check |
| `DEBUG_MODE` | `false` | Cetak waktu inferensi dan isi antrean bersama FPS |


### IMU dan database

| Flag | Default | Fungsi |
|---|---|---|
| `ENABLE_IMU` | `false` | Terima data blok IMU lewat UDP |
| `IMU_PORT` | `8800` | Port UDP penerima. Perintah kalibrasi selalu dikirim ke port 8801 di blok |
| `IMU_EXPECTED_BLOCKS` | `4` | Jumlah blok yang diharapkan |
| `IMU_BLOCK_NAMES` | `A,B,C,D` | Nama blok untuk ID firmware 1, 2, 3, 4: kiri-atas, kanan-atas, kiri-bawah, kanan-bawah |
| `ENABLE_DB_SYNC` | `true` | Kirim file SQL di `cron/sql` ke PostgreSQL tiap 5 detik. `false` = file tetap ditulis |
| `DB_HOST`, `DB_PORT`, `DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD` | kosong | Koneksi PostgreSQL |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | `neo4j://127.0.0.1:7687`, `neo4j`, kosong, `neo4j` | Hanya untuk `tools/export_neo4j.py --push` |

### Mode riset

| Flag | Default | Fungsi |
|---|---|---|
| `RESEARCH_MODE` | `false` | Aktifkan mode riset (butuh `ENABLE_IMU=true`). Lihat [Mode riset](#mode-riset) |
| `RESEARCH_LEVELS` | `1b,5b` | Urutan soal. Nomor level tidak boleh kembar |
| `RESEARCH_TIME_LIMITS` | `30,90` | Batas waktu tiap soal (detik), sebanyak jumlah soal |
| `RESEARCH_RESET_HOLD_S` | `1` | Lama semua blok harus cocok dengan initial pattern sebelum soal berikutnya |
| `RESEARCH_ORIENT_TOL_DEG` | `45` | Toleransi arah hadap blok terhadap initial pattern tersimpan |

---

## Alur tes

1. **Form pemain.** Isi nama, usia, dan jenis kelamin. Menutup form tanpa SUBMIT akan keluar dari aplikasi.
2. **Pengaturan (opsional).** Panel kanan atas berisi:
   - **Camera Settings**: brightness, zoom, rotasi, dan mirror, dengan preview langsung. Disimpan ke `camera_settings.json`.
   - **Detection Check**: cek apakah 4 balok terbaca dan membentuk persegi, uji hitungan flip dan rotasi, serta setel ambang deteksi.
   - **Status IMU**: blok yang aktif, yang sisinya belum terbaca, dan yang tidak aktif. Termasuk tombol kalibrasi.
3. **START.** Hitung mundur, lalu level 1 dimulai. Layar dibagi dua: stopwatch di kiri, soal di kanan.
4. **Menyelesaikan level.** Level dianggap selesai otomatis ketika susunan balok di kamera sama dengan
   kunci jawaban. Tekan **Enter** untuk melewati level.
5. **Halaman hasil.** Berisi waktu, area tatapan (AOI), heatmap B1–B4, dan halaman ke-2 untuk hasil IMU.
6. **Leaderboard, Retry, atau Ganti Pemain.** Semua tersedia tanpa menutup aplikasi.

## Mode riset

Untuk pengambilan data tugas akhir: soal tetap, batas waktu, dan semua soal dimulai dari initial
pattern yang sama. Aktif bila `RESEARCH_MODE=true`.

0. **Kalibrasi sisi diagonal.** Firmware menghapus kalibrasi setiap blok menyala, dan tiap blok punya
   dua sisi diagonal yang dikalibrasi terpisah. Letakkan keempat blok dengan sisi diagonal pertama di
   atas dan segitiga merah di kiri-atas (state 6), tekan **Calibrate IMU** (perintah dikirim ke semua
   blok sekaligus), lalu ulangi untuk sisi diagonal kedua. Sisi yang terlewat terbaca state 0: terminal mencetak `PERINGATAN`, layar akhir menampilkannya,
   dan sesi ditandai di kolom `diag_uncalibrated`.
1. **Susun initial pattern.** Atas keempat blok putih, sisi samping merah blok A dan B menghadap ke
   atas layar (jauh dari peserta), blok C dan D menghadap ke bawah layar (ke peserta).
2. **Simpan Initial Pattern** (panel kanan atas). Aplikasi menyimpan sisi atas dan orientasi (Euler)
   tiap blok sebagai acuan. Simpan ulang bila ada blok yang restart.
3. **START** hanya aktif bila keempat blok cocok dengan acuan: sisi atas sama dan selisih arah di bawah
   `RESEARCH_ORIENT_TOL_DEG`. Panel menampilkan status tiap blok.
4. **Soal 1 (1b, 30 dtk).** Selesai bila **IMU** membaca sisi dan arah keempat blok sama dengan kunci jawaban,
   atau timeout bila waktu habis. Kamera tidak ikut menentukan. Waktu selesai = timestamp gerakan terakhir,
   yaitu saat blok sudah diam 0,3 dtk. IMU mengenali blok dari ID-nya, jadi **posisi blok A–D tidak boleh ditukar**.
   Tidak ada skip (Enter mati). Timer menghitung mundur dari batas waktu soal sampai `00:00.00`.
5. **Reset.** Gambar soal diganti gambar initial pattern dengan status tiap blok (✓ / ✗ alasan).
   Timer berhenti dan menampilkan batas waktu soal berikutnya. Tatapan tidak dihitung ke AOI. Gerakan blok tetap dicatat dengan fase `reset`.
   Soal berikutnya dimulai (setelah hitung mundur) bila semua blok cocok selama `RESEARCH_RESET_HOLD_S`.
   Bila ada blok yang tidak terbaca, operator menekan **Ctrl+R** untuk melanjutkan manual (dicatat).
6. **Soal 2 (5b, 90 dtk)**, lalu layar akhir dengan ringkasan, **Ulangi**, atau **Peserta baru**.
7. **Hasil per soal** dari layar akhir:
   - **Hasil Eye Tracker →**: tiap soal berisi lama melihat Timer (AOI 1), Soal (AOI 2), dan balok
     fisik, serta heatmap zona A–D (kuadran gambar soal, sama dengan posisi blok).
   - **Hasil IMU →**: satu tab per soal. Isinya flip, rotasi, dan total derajat per blok A–D, pola awal
     → pola akhir dibanding goal (kunci jawaban), serta runtutan tiap langkah beserta polanya. Rotasi
     dihitung per 90° (180° = 2 kali), sama dengan kolom `s1_rots` di `sessions.csv`.

**Data riset** disimpan terpisah dari mode biasa, di `data/research/` (tidak menulis `data/sessions.csv`,
Excel, maupun SQL):

| File | Isi |
|---|---|
| `sessions.csv` | Satu baris per sesi. Kolom sesi: peserta, skenario (`levels`, `time_limits`, `normal_pattern`, toleransi), jumlah soal selesai, penentu selesai (`solved_by`: `imu`; sesi lama tanpa kolom ini ditentukan kamera), blok IMU yang sempat offline atau restart (`imu_dropped`), blok yang sensornya macet saat soal (`imu_stuck`), sisi diagonal belum dikalibrasi yang sempat dipakai (`diag_uncalibrated`, mis. `C:+Z`; kosong = aman), acuan initial pattern (JSON) dan berapa kali disimpan. Kolom per soal berawalan `s1_`, `s2_`: varian, status (`selesai`/`timeout`), waktu, durasi reset sebelumnya dan apakah manual, flip/rotasi, AOI1/AOI2/B1–B4, waktu melihat balok, serta selisih arah tiap blok terhadap acuan saat soal mulai (`start_ang_A`…`D`) |
| `imu_events.csv` | Langkah tiap blok, termasuk fase `reset` (format sama dengan `data/imu_events.csv`) |
| `imu_patterns.csv` | Pola A B C D sesudah tiap langkah |
| `aoi_events.csv` | Urutan kunjungan tatapan per soal: zona (`Timer`, `A`–`D`), waktu mulai (`t_ms`, dari saat soal dimulai, sama dengan `t_ms` IMU), dan lama (`dur_ms`). Jeda antar kunjungan = di luar monitor. Data mentah tanpa filter; fase reset dan tatapan sesudah waktu selesai tidak dicatat. Hanya ada bila eye tracker aktif |

Keempatnya terhubung lewat kolom `session_id`. Bila jumlah soal di `.env` atau susunan kolom berubah, baris baru
ditulis ke file lain (`sessions_<n>soal.csv`, `sessions_<n>soal_2.csv`, ...) agar kolom file lama tidak bergeser.

**Menjaga validitas hasil IMU:**

- START dan reset terkunci bila sensor blok macet (Euler tepat 0, 0, 0; status `sensor macet`). Nyalakan ulang
  blok itu, kalibrasi lagi sisi diagonalnya, lalu simpan ulang initial pattern.
- Bila sensor macet, atau blok terputus/restart, saat tes berjalan, peringatan muncul di layar akhir dan di kolom
  **Catatan Alat** laporan Excel. Timeout di sesi seperti itu belum tentu kegagalan peserta.
- Tidak bisa diperiksa program: blok tertukar posisi, dan kalibrasi diagonal yang meleset 90° (soal tidak akan
  pernah selesai). Beri label A–D, dan setelah kalibrasi coba susun goal 5b sekali sebelum peserta mulai.

> `aoi_events.csv` yang direkam sebelum 16 Desember 2026 memakai detik 0 = tatapan pertama ke monitor, jadi
> belum sinkron dengan IMU. Jangan dipakai untuk membandingkan waktu tatapan dan gerakan blok.

**Laporan Excel** dibuat dari CSV di atas:

```bash
python tools/export_excel.py      # tulis data/research/Hasil Riset BDT.xlsx
```

| Sheet | Isi |
|---|---|
| `Overall` | Satu baris per peserta: waktu, status, lama melihat soal/timer/luar monitor, flip, rotasi |
| `Raport Peserta n` | Per soal: lama melihat tiap bagian, flip dan rotasi per blok, runtutan pola (*Sequence*) |
| `Timestamp Peserta n` | Per soal: urutan area yang dilihat dan blok yang dimanipulasi. Detik 0 = soal itu dimulai |

- Peserta dengan nama, usia, dan gender yang sama memakai sesi **terbarunya**; CSV tetap menyimpan semua sesi.
  Nama sama dengan usia atau gender berbeda dianggap peserta berbeda dan diberi peringatan.
- **Mata Saat Itu** = area yang dilihat 0,3 detik sebelum timestamp blok, karena blok harus diam selama itu
  sebelum gerakannya dicatat. **Gerakan Saat Mata di Luar Monitor** = persentase gerakan yang terjadi saat
  peserta tidak melihat monitor (dasar asumsi "tidak melihat monitor = memanipulasi blok").
- **Persentase Waktu di Luar Monitor** = waktu di luar monitor ÷ waktu penyelesaian, sebagai pembanding. Asumsi di
  atas baru didukung bila persentase gerakan jelas lebih tinggi daripada persentase waktu. Kalau hampir sama, gerakan
  terjadi kapan saja dan tidak terkait arah mata. Keduanya ada di `Raport` (per soal) dan `Overall` (gabungan soal).
- File Excel dibuat ulang setiap kali, jadi jangan mengetik catatan di dalamnya. Tutup file itu di Excel
  sebelum menjalankan skrip.

### Area tatapan (AOI)

```
┌──────────────────────┬───────────────────────┐
│                      │   B1      ┆      B2   │
│        AOI 1         │           ┆           │
│      Stopwatch       │ ┄┄┄┄┄┄┄┄┄┄┼┄┄┄┄┄┄┄┄┄┄ │
│                      │   B3      ┆      B4   │
│                      │           ┆           │
└──────────────────────┴───────────────────────┘
                         AOI 2 = B1 + B2 + B3 + B4
```

- **AOI 1** adalah belahan kiri layar (stopwatch).
- **AOI 2** adalah belahan kanan layar (soal).
- **B1–B4** membagi AOI 2 menjadi empat kuadran sama besar (480×540 px pada layar 1920×1080). Gambar soal diletakkan tepat di tengah AOI 2 dan tes berjalan full screen, sehingga garis silang gambar berimpit dengan batas kuadran. Tekan Esc untuk keluar dari full screen, Ctrl+F untuk bolak-balik full screen.
- **Waktu melihat balok fisik** dihitung sebagai total waktu − AOI 1 − AOI 2.

---

## Data yang dicatat

| Keluaran | Lokasi | Isi |
|---|---|---|
| CSV sesi | `data/sessions.csv` | Satu baris per sesi: waktu per level, AOI total dan per level, B1–B4, IMU per level, level yang dilewati |
| Excel | `data/Data BDT IMU ET.xlsx` | Dibuat ulang dari CSV setiap sesi selesai. Tiga sheet: **Overall**, **Eye Tracker**, **IMU** |
| Langkah IMU | `data/imu_events.csv` | Satu baris per flip/rotasi: level, varian, blok, state lama → baru (`A1 → A2`), sisi, arah rotasi, self-loop |
| Pola IMU | `data/imu_patterns.csv` | Pola A B C D sesudah tiap langkah, mulai dari pola awal (seq 0). Untuk graph per peserta per level |
| SQL | `cron/sql/participant_*.sql` | Data peserta untuk `bdt.participant_data` dan `_history`, dikirim oleh thread `db_sync` |
| Log error | `runtime_errors.log` | Traceback dari callback GUI dan thread |

**Label sisi balok** (dipakai kamera, firmware IMU, kunci jawaban, dan semua file data):

| Kode | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Sisi atas | Putih | Merah | Segitiga merah kanan-atas | kanan-bawah | kiri-bawah | kiri-atas |

Blok A, B, C, D berada di kiri-atas, kanan-atas, kiri-bawah, kanan-bawah. Node graph ditulis blok + kode,
misalnya `C2` = blok C merah. Flip dari satu sisi putih ke sisi putih lain tercatat `A1 → A1` (self-loop).

> [!IMPORTANT]
> Folder `data/` tidak masuk git. Cadangkan secara terpisah. Data dengan definisi AOI B1–B4 lama
> diarsipkan di `data/sessions_aoi_v1.csv` dan tidak bisa dibandingkan langsung dengan data baru.

---

## Struktur kode

```
main_rotasi.py            Titik masuk: setup, jendela tes (TimeIn), alur level, timer, tatapan, IMU
Beyond BDT.bat            Launcher Windows
bdt/
├── config.py             Semua flag .env, tabel level, BASE_DIR
├── audio.py              Audio (opsional)
├── logging_setup.py      Penangkap error global → runtime_errors.log
├── ui/
│   ├── game_layout.py    Layout pra-game dan in-game; ukuran per mode di tabel LAYOUT
│   ├── result_pages.py   Halaman hasil, hasil IMU, leaderboard
│   ├── research_flow.py  Mode riset di jendela tes: status pra-tes, layar reset, akhir sesi
│   ├── research_pages.py Mode riset: halaman hasil eye tracker dan IMU per soal
│   ├── dialogs.py        Camera Settings dan Detection Check
│   └── player_input.py   Form pemain
├── vision/
│   ├── camera_pipeline.py   Per frame: YOLO → baca sisi balok → tracker → cek jawaban → MediaPipe
│   ├── block_layout.py      Cek susunan persegi dan urutan kuadran
│   ├── rotation_tracker.py  Hitungan rotasi, flip, dan angkat balok dari kamera
│   ├── camera_settings.py   Setelan kamera (camera_settings.json)
│   ├── workers.py           Thread inferensi YOLO
│   ├── model_loader.py      Pemuatan model YOLO
│   └── assets.py            Gambar label sisi balok
├── research/
│   ├── session.py        Logika mode riset: urutan soal, batas waktu, reset, cek initial pattern
│   ├── orientation.py    Selisih orientasi blok dari Euler BNO055
│   └── summary.py        Ringkasan hasil per soal (AOI, flip/rotasi per blok, runtutan pola)
├── graph/
│   └── neo4j_export.py   CSV sequence riset → node/edge → Cypher (tools/export_neo4j.py)
├── sensors/
│   ├── imu_receiver.py      Penerima dan parser paket IMU (KBS4/KBS5)
│   ├── eyetracker_module.py Wrapper Tobii Stream Engine (ctypes)
│   └── aoi.py               Akumulasi durasi tatapan per AOI dan per level
└── data/
    ├── scoring.py           Usia kognitif dan cognitive fitness
    ├── session_summary.py   Angka hasil sesi dan ringkasan di konsol
    ├── results.py           sessions.csv dan leaderboard
    ├── sequence_log.py      Log urutan langkah IMU dan tatapan (imu_events, imu_patterns, aoi_events)
    ├── research_results.py  Hasil sesi mode riset (data/research/sessions.csv)
    ├── research_excel.py    Laporan Excel mode riset (tools/export_excel.py)
    ├── export_xlsx.py       Ekspor Excel tiga sheet
    ├── sql_export.py        File SQL peserta
    └── db_sync.py           Koneksi PostgreSQL dan thread pengirim SQL
tools/                    Alat bantu IMU dan graph Neo4j (lihat di bawah)
tests/                    Test pytest
cron/                     execute_sql.py (pengirim SQL) dan antrean cron/sql/
FILES/  MODEL/  AUDIO/    Gambar soal dan label, model YOLO, suara
legacy/                   main.py versi lama, hanya sebagai referensi
```

`TimeIn` di `main_rotasi.py` mewarisi tiga mixin: `GameLayoutMixin`, `CameraPipelineMixin`, dan
`ResultPagesMixin`. Docstring tiap mixin mencantumkan atribut `TimeIn` yang dibutuhkannya.

---

## Alat bantu

### Memantau blok IMU

Tampilkan tabel langsung dari paket UDP blok, tanpa menjalankan aplikasi utama.

```bash
python tools/bdt_receiver.py                  # tabel langsung
python tools/bdt_receiver.py --log sesi1.csv  # sekaligus simpan semua paket ke CSV
python tools/bdt_receiver.py --raw            # cetak paket mentah
```

> [!WARNING]
> Port 8800 hanya bisa dipakai satu program. Tutup `main_rotasi.py` (atau set `ENABLE_IMU=false`)
> sebelum menjalankan `bdt_receiver.py`.

### Simulator IMU

Kirim paket palsu ke aplikasi yang sedang berjalan dengan `ENABLE_IMU=true`, untuk menguji tanpa perangkat.

```bash
python tools/imu_simulator.py              # 4 blok, kejadian acak tiap ~3 detik
python tools/imu_simulator.py --blocks 3   # uji "blok kurang"
python tools/imu_simulator.py --silent 2   # B2 berhenti mengirim (uji "offline")
```

Jangan jalankan simulator bersamaan dengan blok asli. Paket keduanya akan bercampur karena memakai ID yang sama.

### Graph sequence di Neo4j

Ubah `imu_events.csv`, `imu_patterns.csv`, `aoi_events.csv`, dan `sessions*.csv` di `data/research/`
menjadi graph Neo4j, satu graph per peserta per soal. Fase reset antar soal tidak ikut, kecuali dengan `--reset`.

```bash
python tools/export_neo4j.py                              # tulis data/research/graph.cypher
python tools/export_neo4j.py --push                       # sekaligus kirim ke Neo4j
python tools/export_neo4j.py --session 20261204-091418    # hanya satu sesi
python tools/export_neo4j.py --min-ms 150                 # ambang kunjungan tatapan (default 100 ms)
```

- **Tanpa library tambahan:** buka `graph.cypher`, salin isinya ke Neo4j Query / Browser, lalu jalankan.
- **`--push`:** butuh `pip install neo4j` dan `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` di `.env`.
- Impor ulang aman. Node dan edge di-MERGE dengan kunci unik, jadi data tidak dobel.

Model graph:

| Node / edge | Isi |
|---|---|
| `(:Peserta)` | `session_id`, `nama`, `umur`, `gender`, `diag_uncalibrated` |
| `(:Peserta)-[:MENGERJAKAN]->(:Soal)` | `level`, `variant`, `pola_goal` (pola gambar soal, misalnya `5643`), `status`, `time_s`, `flips`, `rots`, `reset_before_s` |
| `(:State)-[:TRANSISI]->(:State)` | Graph per blok. Node `A1`..`D6`; edge berisi `seq`, `t_ms`, `kind`, `rot_deg`, `self_loop`. Self-loop = edge ke node sendiri |
| `(:Soal)-[:AWAL]->(:State)` | State tiap blok saat soal mulai |
| `(:Soal)-[:BLOK]->(:Blok)` | Node `Block`, pusat graph per blok. Berisi `perpindahan` (jumlah flip/rotasi semua blok) |
| `(:Blok)-[:AWAL]->(:State)` | `Block` menuju state awal tiap blok saat soal mulai, normalnya `A1`–`D1` |
| `(:Pola)-[:LANGKAH]->(:Pola)` | Graph pola papan, misalnya `1111 → 5111 → … → 5643`. Node berisi `awal`, `akhir`, `goal`, `kunjungan`; edge berisi blok yang digerakkan |
| `(:Soal)-[:POLA_AWAL]->(:Pola)` | Pola saat soal mulai |
| `(:Zona)-[:PINDAH]->(:Zona)` | Graph tatapan, misalnya `Timer → A → D`. Node berisi `total_ms`, `kunjungan`, `awal`, `akhir`; edge berisi `seq`, `t_ms` (waktu tiba), `dur_ms` (lama di zona asal) |
| `(:Soal)-[:ZONA_AWAL]->(:Zona)` | Zona pertama yang dilihat |
| `(:Soal)-[:MONITOR]->(:Area)` | Area `Monitor`: total waktu melihat layar, jumlah perpindahan, jumlah zona yang dilihat |
| `(:Area)-[:MEMUAT]->(:Area)` / `(:Zona)` | Hierarki: `Monitor` memuat `Timer` dan `Soal`; `Soal` memuat `A`–`D` |

Contoh query di Neo4j Browser:

```cypher
// graph per blok peserta tertentu, soal 5b
MATCH (n:State {session_id: "20261204-091418", level: 5, fase: "soal"})
OPTIONAL MATCH (n)-[t:TRANSISI]->(m) RETURN n, t, m
```

```cypher
// urutan perpindahan tatapan satu peserta, soal 5b
MATCH (a:Zona {session_id: "<session_id>", level: 5})-[p:PINDAH]->(b)
RETURN p.seq AS urutan, a.zona AS dari, b.zona AS ke, p.t_ms AS tiba_ms ORDER BY urutan
```

**Membaca graph tatapan:**

- Node `Zona` adalah `Timer` (AOI 1) dan `A`–`D` (B1–B4, dinamai sama dengan blok di posisi yang sama).
- Node `Area` adalah gabungan: `Soal` (AOI 2 = A + B + C + D) dan `Monitor` (Timer + Soal). Node ini berbeda
  dari node `:Soal`, yaitu soal tes yang dikerjakan.
- Edge `PINDAH` adalah perpindahan tatapan. Edge `MEMUAT` hanya menunjukkan hierarki.
- Kunjungan di bawah 100 ms dibuang saat ekspor, lalu kunjungan berurutan di zona yang sama digabung. Karena
  itu totalnya bisa sedikit berbeda dari AOI di `sessions.csv`.
- Ambang diatur dengan `--min-ms`. Sebelum mengirim ulang dengan ambang berbeda, hapus graph tatapan lama:
  `MATCH (n) WHERE n:Zona OR n:Area DETACH DELETE n`.
- Tatapan ke luar layar, misalnya ke balok fisik, tidak dicatat sebagai zona. `Timer → A` berarti A adalah zona
  layar berikutnya yang dilihat, meskipun di antaranya peserta sempat melihat balok.

**Viewer:** buka `tools/graph_viewer.html` di browser (butuh internet untuk memuat library). Data diambil
dengan neo4j-driver lalu digambar dengan vis-network, library gambar yang juga dipakai neovis.js. neovis 2.1.0
sendiri tidak dipakai karena bisa menghilangkan edge.
Isi password, klik **Hubungkan**, pilih peserta/soal dan jenis graph (per blok, pola papan,
atau tatapan), lalu klik **Tampilkan**.
Password tidak disimpan.

- **Per blok:** node digambar sesuai State Labelling (1 putih, 2 merah, 3–6 segitiga merah) dan diletakkan seperti
  gambar Initial Pattern: A B di atas, C D di bawah, `Block` di tengah, sisi luar (A6, B3, C5, D4) di samping state 1.
  Letak node hanya tata gambar; panah adalah gerakan yang benar-benar terekam, dengan nomor urutnya.
- **Pola papan:** tiap pola digambar sebagai papan 2×2 mini.
- **Tatapan:** `A`–`D` digambar sebagai potongan gambar soal di kuadran itu, `Soal` sebagai gambar soal utuh, `Timer` dan
  `Monitor` sebagai ikon. Yang digambar adalah apa yang dilihat di monitor, **bukan** state blok fisik, jadi gambarnya
  tetap sama selama satu soal. Kalau `A`–`D` berwarna abu-abu, node `:Soal` belum punya `pola_goal`: jalankan lagi
  `tools/export_neo4j.py --push`.
- Tepi hijau = awal (atau zona pertama dilihat), emas = state akhir / goal (atau zona terakhir dilihat), oranye = pola
  akhir yang belum goal.

---

## Pengujian

```bash
python -m pytest
```

Test mencakup scoring, AOI, parser dan tracker IMU, `sessions.csv` dan Excel, geometri balok,
pembuatan SQL, dan ringkasan sesi. Test tidak membutuhkan kamera, eye tracker, atau database.

---

## Pemecahan masalah

| Gejala | Penyebab dan solusi |
|---|---|
| `tobii_stream_engine.dll tidak ditemukan` | Letakkan DLL di `DLL/` (lihat [file pendukung](#3-file-pendukung)) dan pastikan memakai Python 3.10 |
| `Port UDP 8800 tidak bisa dibuka` | Port dipakai program lain, biasanya `bdt_receiver.py` atau instance aplikasi lain. Tutup salah satunya |
| Status IMU "belum ada paket masuk" | Blok belum menyala, belum satu jaringan, atau `IMU_PORT` berbeda dengan firmware |
| Balok tidak terbaca atau level tidak selesai | Buka **Detection Check**: atur pencahayaan dan brightness sampai semua sisi terbaca, lalu cek "Blocks form a square" |
| FPS rendah | Naikkan `YOLO_SKIP_FRAMES` dan `MEDIAPIPE_SKIP_FRAMES`, atau set `DEBUG_MODE=true` untuk melihat waktu inferensi |
| Hasil tidak masuk database | Cek `DB_*` di `.env` dan `ENABLE_DB_SYNC=true`. File yang belum terkirim tetap ada di `cron/sql/` |
| Aplikasi menutup tanpa pesan | Lihat `runtime_errors.log` di folder proyek |
