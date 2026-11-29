from bdt.data.session_summary import summarize_scores, print_summary


def test_scores_basic():
    s = summarize_scores([10.0, 20.0, 15.5], [30, 40, 35], "25")
    assert s["total_time"] == 45.5
    assert s["avg_text"] == "15.167"
    assert s["avg"] == 15.167
    assert s["age_real"] == 25
    assert s["age_cog"] == 35          # int(105 / 3)
    assert s["fitness"] == 90          # 100 - (35 - 25)


def test_fitness_capped_at_100_when_younger():
    s = summarize_scores([9.0], [20], 40)
    assert s["fitness"] == 100


class _Tracker:
    stats = {1: None}

    def summary(self):
        return {"rotations": 2, "degrees": 180, "flips": 1, "hidden": 0}

    def level_counts(self, lvl):
        return 2, 1, 0


def test_print_summary_with_imu(capsys):
    s = summarize_scores([12.0], [30], 30)
    imu = {"levels": {1: {"flips": 1, "rots": 2, "deg": 180}},
           "total": {"flips": 1, "rots": 2, "deg": 180}, "seen": 3, "expected": 4, "dropped": ["B2"]}
    print_summary("Bintang", "male", s, _Tracker(), imu)
    out = capsys.readouterr().out
    assert "Your Average Completed Time is 12.000 second" in out
    assert "Level 1: 2 rotation(s), 1 flip(s)" in out
    assert "blok terhubung: 3/4" in out
    assert "Blok sempat offline saat tes: B2" in out
