from scheduler import find_free_slots, merge_intervals, subtract_intervals


def test_merge_overlapping_and_adjacent():
    raw = [(5, 7), (1, 3), (3, 5)]
    assert merge_intervals(raw) == [(1, 7)]
    assert raw == [(5, 7), (1, 3), (3, 5)]


def test_subtract_basic():
    assert subtract_intervals([(0, 10)], [(2, 4), (6, 8)]) == [(0, 2), (4, 6), (8, 10)]


def test_find_free_slots_exact_duration():
    assert find_free_slots([(2, 5)], (0, 10), min_duration=2) == [(0, 2), (5, 10)]
