"""Kunci jawaban LEVEL_ANSWERS dikonversi ke label IMU (urutan A B C D, 1 putih, 2 merah).

Salinan tabel LAMA (urutan kamera A C B D, 1 merah, 2 putih) dibekukan di sini. Test membuktikan
bahwa untuk setiap varian, susunan balok yang dulu dianggap benar oleh kamera tetap dianggap benar,
dan susunan lain tetap dianggap salah.
"""
import itertools
import random
import re

import pytest

from bdt.config import BASE_DIR
from bdt.vision.block_layout import quadrant_order

# Tabel lama sebelum label disamakan (NORMAL_PATTERN=true lalu false)
OLD_NORMAL = {
    '1a': [2,1,1,1], '1b': [2,1,1,2], '1c': [1,1,1,2], '1d': [1,2,2,1],
    '2a': [2,1,6,1], '2b': [3,2,1,2], '2c': [2,2,5,6], '2d': [6,2,2,6],
    '3a': [3,5,1,1], '3b': [1,5,1,6], '3c': [2,3,4,1], '3d': [6,5,3,4],
    '4a': [6,2,1,6], '4b': [3,2,2,5], '4c': [1,5,3,1], '4d': [4,2,2,6],
    '5a': [6,3,5,4], '5b': [5,4,6,3], '5c': [3,5,6,4], '5d': [4,4,6,6],
    '6a': [1,4,3,1], '6b': [6,1,5,5], '6c': [5,1,1,4], '6d': [5,4,4,5],
    '7a': [4,5,5,5], '7b': [4,5,5,6], '7c': [2,5,1,5], '7d': [1,2,3,6],
    '8a': [6,5,6,3], '8b': [6,3,4,2], '8c': [5,6,3,5], '8d': [3,6,5,4],
}
OLD_OTAK_ATIK = {
    '1a': [1,2,1,2], '1b': [2,1,2,1], '1c': [2,1,1,2], '1d': [1,2,2,1],
    '2a': [2,4,1,1], '2b': [1,6,2,2], '2c': [1,2,2,4], '2d': [2,1,1,6],
    '3a': [4,1,5,1], '3b': [6,2,3,2], '3c': [5,1,4,1], '3d': [3,2,6,2],
    '4a': [4,1,1,6], '4b': [6,2,2,4], '4c': [1,5,3,1], '4d': [2,3,5,2],
    '5a': [4,3,5,6], '5b': [6,5,3,4], '5c': [6,6,6,6], '5d': [4,4,4,4],
    '6a': [5,3,4,6], '6b': [3,5,6,4], '6c': [6,6,4,4], '6d': [4,4,6,6],
    '7a': [3,4,6,5], '7b': [5,6,4,3], '7c': [3,6,4,5], '7d': [5,4,6,3],
    '8a': [5,4,4,5], '8b': [3,6,6,3], '8c': [4,5,3,6], '8d': [6,3,5,4],
}

SWAP = {1: 2, 2: 1}


def _new_tables():
    """Baca kedua tabel LEVEL_ANSWERS dari config.py (hanya satu yang aktif saat import)."""
    import os
    src = open(os.path.join(BASE_DIR, "bdt", "config.py"), encoding="utf-8").read()
    tables = []
    for body in re.findall(r"LEVEL_ANSWERS = \{(.*?)\}", src, re.S):
        tables.append({k: [int(x) for x in v.split(",")]
                       for k, v in re.findall(r"'(\d[a-d])': \[([\d,]+)\]", body)})
    return tables


NEW_NORMAL, NEW_OTAK_ATIK = _new_tables()
PAIRS = [(OLD_NORMAL, NEW_NORMAL), (OLD_OTAK_ATIK, NEW_OTAK_ATIK)]

# Papan 2x2: posisi A B C D -> koordinat titik tengah di kamera
POS = {"A": (100, 100), "B": (300, 100), "C": (100, 300), "D": (300, 300)}


def _old_solved(layout, answer):
    """Pipeline lama: kode kamera 1=merah 2=putih, urutan kolom kiri lalu kanan (A C B D)."""
    a, b, c, d = layout
    return [SWAP.get(v, v) for v in (a, c, b, d)] == answer


def _new_solved(layout, answer, perm):
    """Pipeline baru lewat quadrant_order sungguhan, dengan balok terdeteksi dalam urutan acak."""
    names = "ABCD"
    pts = [POS[names[i]] for i in perm]
    design = [layout[i] for i in perm]
    return [design[i] for i in quadrant_order(pts)] == answer


def test_kedua_tabel_lengkap_32_varian():
    for _, new in PAIRS:
        assert sorted(new) == sorted(OLD_NORMAL)


@pytest.mark.parametrize("old,new", PAIRS, ids=["normal", "otak_atik"])
def test_jawaban_benar_tetap_benar(old, new):
    for key, ans in new.items():
        for perm in itertools.permutations(range(4)):
            assert _old_solved(ans, old[key]), key
            assert _new_solved(ans, ans, perm), key


@pytest.mark.parametrize("old,new", PAIRS, ids=["normal", "otak_atik"])
def test_semua_susunan_hasilnya_sama_dengan_lama(old, new):
    rng = random.Random(1)
    for key in new:
        for layout in itertools.product(range(1, 7), repeat=4):
            perm = rng.sample(range(4), 4)
            assert _old_solved(layout, old[key]) == _new_solved(layout, new[key], perm), (key, layout)


def test_1b_dan_5b_sesuai_gambar_soal():
    # dibaca manual dari FILES/TEST_RANDOM_1500x1500 dan FILES/TEST_RANDOM_OTAK_ATIK
    assert NEW_NORMAL["1b"] == [1, 2, 2, 1]      # papan catur, merah di kanan-atas dan kiri-bawah
    assert NEW_NORMAL["5b"] == [5, 6, 4, 3]      # kincir angin
    assert NEW_OTAK_ATIK["1b"] == [1, 1, 2, 2]   # atas putih, bawah merah
    assert NEW_OTAK_ATIK["5b"] == [6, 3, 5, 4]   # belah ketupat putih
