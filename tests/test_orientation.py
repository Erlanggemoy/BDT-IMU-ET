import pytest

from bdt.research.orientation import angle_between, euler_to_matrix


def is_rotation(m):
    for i in range(3):
        for j in range(3):
            dot = sum(m[k][i] * m[k][j] for k in range(3))
            assert dot == pytest.approx(1.0 if i == j else 0.0, abs=1e-9)


@pytest.mark.parametrize("e", [(0, 0, 0), (91, -0.1, 1.1), (354.3, 0.9, -91.4),
                               (1.2, 88.2, 1.3), (354.1, 86.0, 177.9)])
def test_matriks_selalu_rotasi_sah(e):
    is_rotation(euler_to_matrix(e))


def test_orientasi_sama_selisih_nol():
    e = (354.1, 86.0, 177.9)
    assert angle_between(e, e) == pytest.approx(0.0, abs=1e-4)


def test_data_blok_asli_dua_waktu_berbeda_hampir_sama():
    # B1..B4 dari dua tangkapan bdt_receiver (blok tidak dipindah, B1 sempat di-flip lalu kembali)
    pairs = [((0.6, -0.1, 90.9), (1.1, -0.1, 91.0)),
             ((354.0, 0.9, -91.4), (354.3, 0.9, -91.4)),
             ((0.1, 88.2, 1.2), (1.2, 88.2, 1.3)),
             ((353.6, 85.9, 177.9), (354.1, 86.0, 177.9))]
    for a, b in pairs:
        assert angle_between(a, b) < 3.0


@pytest.mark.parametrize("dh,expected", [(90, 90), (180, 180), (270, 90), (30, 30), (-45, 45)])
def test_putar_di_meja_dengan_atas_tetap(dh, expected):
    flat = (10.0, 0.0, 0.0)
    assert angle_between(flat, ((10.0 + dh) % 360, 0.0, 0.0)) == pytest.approx(expected, abs=1e-6)


def test_flip_seperempat_dan_terbalik():
    flat = (0.0, 0.0, 0.0)
    assert angle_between(flat, (0.0, 0.0, 90.0)) == pytest.approx(90.0, abs=1e-6)   # pitch
    assert angle_between(flat, (0.0, 90.0, 0.0)) == pytest.approx(90.0, abs=1e-6)   # roll
    assert angle_between(flat, (0.0, 0.0, 180.0)) == pytest.approx(180.0, abs=1e-6)


def test_simetris():
    a, b = (12.0, 40.0, -70.0), (200.0, -10.0, 33.0)
    assert angle_between(a, b) == pytest.approx(angle_between(b, a), abs=1e-9)


def test_dekat_gimbal_lock_heading_dan_pitch_berpasangan():
    # roll tepat 90: hanya jumlah heading + pitch yang menentukan orientasi -> (20, 30) = (40, 10)
    a = (20.0, 90.0, 30.0)
    b = (40.0, 90.0, 10.0)
    assert angle_between(a, b) == pytest.approx(0.0, abs=1e-4)
    assert angle_between(a, (40.0, 90.0, 30.0)) == pytest.approx(20.0, abs=1e-4)
