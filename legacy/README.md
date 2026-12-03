# legacy/

`main.py` adalah versi lama aplikasi Block Design Test sebelum refactor. File ini disimpan hanya
sebagai referensi dan tidak lagi dipelihara. Aplikasi yang dipakai sekarang adalah `main_rotasi.py`
di folder proyek.

Kalau tetap perlu menjalankannya, jalankan dari folder proyek (bukan dari dalam `legacy/`), karena
file ini membaca `.env`, `AUDIO/`, dan `cron/sql` relatif terhadap folder kerja:

```bash
python legacy/main.py
```

**Catatan label sisi balok:** `main.py` masih memakai format lama, yaitu kode 1 = merah,
2 = putih, dan kunci jawaban berurutan kiri-atas, kiri-bawah, kanan-atas, kanan-bawah. Aplikasi
sekarang memakai label yang sama dengan firmware IMU: 1 = putih, 2 = merah, urutan blok A B C D
(kiri-atas, kanan-atas, kiri-bawah, kanan-bawah). File label di `FILES/LABEL_*` sudah mengikuti
format baru, jadi gambar label di preview kamera `main.py` akan tertukar antara merah dan putih.
