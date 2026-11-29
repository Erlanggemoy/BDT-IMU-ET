import pytest
from bdt.data.scoring import (
    MAX_AGE,
    MIN_AGE,
    estimate_cognitive_age,
    average_cognitive_age,
    cognitive_fitness,
)


# Interpolasi linear antar titik tabel (lihat scoring._X_TIME / _Y_AGE).
@pytest.mark.parametrize("seconds, expected", [
    (0, 15),     # di bawah tabel -> ujung bawah
    (5, 15),
    (7, 15),     # titik ujung bawah
    (8, 17),     # 17,5 dipotong
    (9, 20),     # titik asli
    (12, 35),
    (13, 37),    # antara 12 (35) dan 14 (40): 37,5 dipotong
    (20, 55),
    (33, 68),    # antara 30 (65) dan 35 (70)
    (50, 85),    # titik asli
    (55, 87),    # antara 50 (85) dan 60 (90): 87,5 dipotong
    (60, 90),    # titik ujung atas
    (100, 90),   # di atas tabel -> ujung atas
])
def test_estimate_cognitive_age(seconds, expected):
    assert estimate_cognitive_age(seconds) == expected


def test_estimate_returns_int():
    assert isinstance(estimate_cognitive_age(20), int)
    assert isinstance(estimate_cognitive_age(20.7), int)


def test_estimate_range_15_90():
    assert (MIN_AGE, MAX_AGE) == (15, 90)
    for s in range(0, 300):
        assert 15 <= estimate_cognitive_age(s) <= 90


def test_estimate_tidak_pernah_turun_saat_waktu_naik():
    ages = [estimate_cognitive_age(s / 2) for s in range(0, 400)]       # 0 - 200 detik
    assert ages == sorted(ages)


@pytest.mark.parametrize("ages, expected", [
    ([30, 41], 35),      # 35.5 dipotong, bukan dibulatkan
    ([30, 31], 30),      # 30.5 -> 30
    ([50], 50),
    ([20, 20, 21], 20),  # 20.33 -> 20
])
def test_average_cognitive_age_truncates(ages, expected):
    assert average_cognitive_age(ages) == expected


@pytest.mark.parametrize("age_cog, age_real, expected", [
    (40, 40, 100),   # sama -> 100
    (30, 40, 100),   # lebih muda -> 100
    (41, 40, 99),
    (90, 20, 30),
])
def test_cognitive_fitness(age_cog, age_real, expected):
    assert cognitive_fitness(age_cog, age_real) == expected