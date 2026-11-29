"""Sinkronisasi ke PostgreSQL: koneksi DB dan thread latar yang mengirim file SQL di cron/sql."""
import os
import sys
import threading
import time
import traceback
from pathlib import Path

import psycopg2

from bdt.config import BASE_DIR, ENABLE_DB_SYNC

SQL_DIR = Path(BASE_DIR) / 'cron' / 'sql'
POLL_SECONDS = 5


def get_db_connection():
    """Buat koneksi PostgreSQL dari variabel lingkungan DB_*. Kembalikan None jika gagal."""
    try:
        conn = psycopg2.connect(
            dbname=os.getenv('DB_DATABASE'),
            user=os.getenv('DB_USERNAME'),
            password=os.getenv('DB_PASSWORD'),
            host=os.getenv('DB_HOST'),
            port=os.getenv('DB_PORT'),
        )
        conn.autocommit = True
        with conn.cursor() as cursor:
            cursor.execute("SET timezone = 'Asia/Jakarta';")   # UTC+7 (WIB)
        print(">>> PostgreSQL database connected successfully.")
        print(">>> Timezone set to Asia/Jakarta (UTC+7)")
        return conn
    except Exception as e:
        print(">>> Error connecting to PostgreSQL database:")
        print(f"Error: {e}")
        return None


def sql_executor_worker():
    """Setiap 5 detik, kirim file .sql di cron/sql ke database (lewat cron/execute_sql.py)."""
    try:
        sys.path.insert(0, os.path.join(BASE_DIR, 'cron'))
        from execute_sql import process_sql_files

        while True:
            try:
                if SQL_DIR.exists() and list(SQL_DIR.glob('*.sql')):
                    process_sql_files(get_db_connection_func=get_db_connection, sql_dir=SQL_DIR)
            except Exception as e:
                print(f">>> SQL Executor error: {e}")
            time.sleep(POLL_SECONDS)
    except Exception as e:
        print(f">>> SQL Executor thread failed to start: {e}")
        traceback.print_exc()


def start_sql_executor():
    """Jalankan thread pengirim SQL jika ENABLE_DB_SYNC=true. Kembalikan thread-nya atau None."""
    if not ENABLE_DB_SYNC:
        print(">>> SQL Executor disabled (ENABLE_DB_SYNC=false). File SQL tetap ditulis ke cron/sql.")
        return None
    thread = threading.Thread(target=sql_executor_worker, daemon=True, name="SQLExecutor")
    thread.start()
    print(">>> SQL Executor background thread started (checking every 5 seconds)")
    return thread
