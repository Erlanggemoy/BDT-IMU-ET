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
    """Index titik dalam urutan kolom kiri (atas -> bawah), lalu kolom kanan (atas -> bawah).

    Batas kiri/kanan adalah titik tengah antara x terkecil ke-2 dan ke-3.
    """
    xs = sorted(p[0] for p in points)
    mid = (xs[1] + xs[2]) / 2
    return sorted(range(len(points)), key=lambda i: (points[i][0] >= mid, points[i][1]))
