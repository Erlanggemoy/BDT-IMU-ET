# legacy/

`main.py` adalah versi lama aplikasi Block Design Test sebelum refactor. File ini disimpan hanya
sebagai referensi dan tidak lagi dipelihara. Aplikasi yang dipakai sekarang adalah `main_rotasi.py`
di folder proyek.

Kalau tetap perlu menjalankannya, jalankan dari folder proyek (bukan dari dalam `legacy/`), karena
file ini membaca `.env`, `AUDIO/`, dan `cron/sql` relatif terhadap folder kerja:

```bash
python legacy/main.py
```
