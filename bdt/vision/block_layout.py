"""Geometri susunan 4 balok: cek bentuk persegi dan urutan kuadran untuk dicocokkan dengan kunci jawaban."""
import math

SQUARE_TOLERANCE_PX = 100   # selisih maksimum antar empat jarak terpendek (sisi persegi)


def blocks_form_square(points, tol=SQUARE_TOLERANCE_PX):
    """True bila 4 titik membentuk kira-kira persegi.

    Dari 6 jarak antar-titik (dibulatkan ke bawah ke piksel), empat terpendek dianggap sisi;
    selisih tiap pasangan sisi harus < tol.
    """
    if len(points) != 4:
        return False
    lens = sorted(int(math.hypot(points[i][0] - points[j][0], points[i][1] - points[j][1]))
                  for i in range(4) for j in range(i + 1, 4))
    sides = lens[:4]
    return all(abs(sides[i] - sides[j]) < tol for i in range(4) for j in range(i + 1, 4))


def quadrant_order(points):
    """Index 4 titik dalam urutan blok A, B, C, D (kiri-atas, kanan-atas, kiri-bawah, kanan-bawah).

    Titik dibagi dulu ke kolom kiri/kanan (batas = titik tengah antara x terkecil ke-2 dan ke-3),
    tiap kolom diurutkan atas -> bawah, lalu disusun A B C D. Cara membagi kolom sama dengan versi
    lama (kolom kiri lalu kanan) sehingga hasilnya tetap stabil saat susunan balok sedikit miring.
    """
    xs = sorted(p[0] for p in points)
    mid = (xs[1] + xs[2]) / 2
    a, c, b, d = sorted(range(len(points)), key=lambda i: (points[i][0] >= mid, points[i][1]))
    return [a, b, c, d]
