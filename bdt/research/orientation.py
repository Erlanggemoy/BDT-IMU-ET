"""Selisih orientasi blok dari sudut Euler BNO055 (paket KBS4), tanpa numpy.

Euler tidak dibandingkan angka per angka: di dekat roll +-90 derajat (gimbal lock) angka heading dan
pitch bisa melompat walau orientasi fisiknya sama. Euler diubah dulu ke matriks rotasi, lalu
selisihnya dihitung sebagai satu sudut putar (0 = identik, 90 = seperempat putaran, 180 = terbalik).

Konvensi BNO055 (mode bawaan): x = heading 0..360 (searah jarum jam dilihat dari atas, sumbu Z),
y = roll +-90 (sumbu Y), z = pitch +-180 (sumbu X). Urutan putar heading -> roll -> pitch; roll di
tengah (rentangnya hanya +-90), sehingga gimbal lock terjadi di roll +-90 seperti pada BNO055.
Konvensi ini perlu dicek dengan blok asli (putar 90 derajat di meja -> selisih ~90).
"""
import math


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return ((1, 0, 0), (0, c, -s), (0, s, c))


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, 0, s), (0, 1, 0), (-s, 0, c))


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0), (s, c, 0), (0, 0, 1))


def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def euler_to_matrix(euler):
    """(heading, roll, pitch) dalam derajat -> matriks rotasi 3x3 (tuple of tuples)."""
    heading, roll, pitch = (math.radians(v) for v in euler)
    return _mul(_mul(_rz(-heading), _ry(roll)), _rx(pitch))


def angle_between(euler_a, euler_b):
    """Sudut putar (derajat, 0..180) yang memindahkan orientasi a ke b."""
    ra, rb = euler_to_matrix(euler_a), euler_to_matrix(euler_b)
    # trace(Ra^T Rb) = 1 + 2 cos(theta)
    tr = sum(ra[k][i] * rb[k][i] for i in range(3) for k in range(3))
    c = max(-1.0, min(1.0, (tr - 1.0) / 2.0))
    return math.degrees(math.acos(c))
