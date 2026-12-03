import math
import random

from bdt.vision.block_layout import blocks_form_square, quadrant_order


def _old_is_square(px, py):
    """Salinan logika lama di _check_level (len_0..len_5)."""
    pairs = [(0, 1), (1, 2), (2, 3), (3, 0), (0, 2), (1, 3)]
    r = sorted(int(math.sqrt((px[a] - px[b]) ** 2 + (py[a] - py[b]) ** 2)) for a, b in pairs)
    return all(abs(r[i] - r[j]) < 100 for i in range(4) for j in range(i + 1, 4))


def _old_order(px, py):
    idx = [(px[i], py[i], i) for i in range(len(px))]
    xs = sorted(px)
    mid = (xs[1] + xs[2]) / 2
    idx.sort(key=lambda p: (p[0] >= mid, p[1]))
    a, c, b, d = [i for (_, _, i) in idx]      # urutan lama: kolom kiri lalu kanan
    return [a, b, c, d]                        # disusun ulang ke A B C D


def test_square_and_order_match_old_logic():
    rng = random.Random(0)
    for _ in range(5000):
        px = [rng.randint(0, 640) for _ in range(4)]
        py = [rng.randint(0, 480) for _ in range(4)]
        pts = list(zip(px, py))
        assert blocks_form_square(pts) == _old_is_square(px, py)
        assert quadrant_order(pts) == _old_order(px, py)


def test_square_grid_is_square():
    assert blocks_form_square([(100, 100), (300, 100), (100, 300), (300, 300)])


def test_line_is_not_square():
    assert not blocks_form_square([(0, 0), (200, 0), (400, 0), (600, 0)])


def test_needs_four_points():
    assert not blocks_form_square([(0, 0), (100, 0), (0, 100)])


def test_quadrant_order_is_a_b_c_d():
    # index: 0 kanan-bawah, 1 kiri-atas, 2 kanan-atas, 3 kiri-bawah
    pts = [(300, 300), (100, 100), (300, 100), (100, 300)]
    assert quadrant_order(pts) == [1, 2, 3, 0]   # A=kiri-atas, B=kanan-atas, C=kiri-bawah, D=kanan-bawah
