import numpy as np

# Tabel waktu rata-rata per level (detik) -> usia kognitif (tahun), dipakai lewat interpolasi linear.
# Titik 9-50 detik adalah data asli; 7 dtk (usia 15) dan 60 dtk (usia 90) adalah titik ujung untuk
# rentang 15-90. Tabel selalu naik, jadi pemain yang lebih lambat tidak pernah mendapat usia lebih muda.
# Di luar tabel nilainya tetap di ujung (15 atau 90).
_X_TIME = np.array([7, 9, 10, 11, 12, 14, 16, 18, 20, 25, 30, 35, 40, 45, 50, 60])
_Y_AGE = np.array([15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90])

MIN_AGE, MAX_AGE = int(_Y_AGE[0]), int(_Y_AGE[-1])      # rentang usia kognitif: 15-90


def estimate_cognitive_age(seconds):
    """Usia kognitif (bilangan bulat, dipotong ke bawah) dari waktu rata-rata per level."""
    return int(np.interp(seconds, _X_TIME, _Y_AGE))


def average_cognitive_age(ages):
    return int(sum(ages) / len(ages))

def cognitive_fitness(age_cog, age_real):
    if age_cog <= age_real:
        return 100
    return 100 - (age_cog - age_real)