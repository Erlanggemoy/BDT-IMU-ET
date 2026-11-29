"""Ringkasan hasil satu sesi tes: angka hasil (fungsi murni) dan cetakan ringkasan ke konsol."""
from bdt.data.scoring import average_cognitive_age, cognitive_fitness


def summarize_scores(level_times, cognitive_ages, real_age):
    """Angka hasil sesi dari waktu tiap level dan usia kognitif tiap level.

    avg_text adalah rata-rata waktu per level dengan 3 desimal (string), sama seperti yang
    dicetak; avg adalah nilai float dari teks itu (dipakai di SQL, CSV, dan halaman hasil).
    """
    avg_text = format(float(sum(level_times) / len(level_times)), ".3f")
    age_real = int(real_age)
    age_cog = average_cognitive_age(cognitive_ages)
    return {
        "total_time": sum(level_times),
        "avg_text": avg_text,
        "avg": float(avg_text),
        "age_real": age_real,
        "age_cog": age_cog,
        "fitness": cognitive_fitness(age_cog, age_real),
    }


def print_summary(name, gender, scores, rotation_tracker, imu_data):
    """Cetak hasil sesi, hitungan rotasi kamera, dan (bila ada) hitungan IMU ke konsol."""
    print("Your name is " + name)
    print("Your gender is " + gender)
    print("Your Average Completed Time is " + scores["avg_text"] + " second")
    print("Your Current Age is " + str(scores["age_real"]) + " years")
    print("Your Cognitive Age is " + str(scores["age_cog"]) + " years")
    print("Your Cognitive Fitness is " + str(scores["fitness"]) + " %")

    rot_total = rotation_tracker.summary()
    for lvl in sorted(rotation_tracker.stats):
        r, f, hd = rotation_tracker.level_counts(lvl)
        print(f"Level {lvl}: {r} rotation(s), {f} flip(s), {hd} lift(s) without visible change")
    print(f"Total rotation: {rot_total['rotations']} ({rot_total['degrees']} degrees), "
          f"total flip: {rot_total['flips']}, total lift without visible change: {rot_total['hidden']}")

    if imu_data is not None:
        for lvl, v in imu_data["levels"].items():
            print(f"[IMU] Level {lvl}: {v['flips']} flip, {v['rots']} rotasi ({v['deg']} derajat)")
        t = imu_data["total"]
        print(f"[IMU] Total flip: {t['flips']}, total rotasi: {t['rots']} ({t['deg']} derajat), "
              f"blok terhubung: {imu_data['seen']}/{imu_data['expected']}")
        if imu_data["dropped"]:
            print(f"[IMU] Blok sempat offline saat tes: {', '.join(imu_data['dropped'])}")
