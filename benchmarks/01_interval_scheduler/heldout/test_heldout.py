import pytest

from scheduler import find_free_slots, merge_intervals, subtract_intervals


def test_merge_filters_empty_and_inverted():
    assert merge_intervals([(3, 3), (5, 2), (1, 4), (4, 6)]) == [(1, 6)]
    assert merge_intervals([(2, 2), (5, 1)]) == []


def test_subtract_unsorted_and_contained():
    base = [(10, 20), (0, 5)]
    busy = [(15, 25), (12, 16), (-5, 6)]
    assert subtract_intervals(base, busy) == [(10, 12)]


def test_find_free_slots_validation():
    with pytest.raises(ValueError):
        find_free_slots([], (0, 10), min_duration=0)
    with pytest.raises(ValueError):
        find_free_slots([], (10, 10), min_duration=1)
    with pytest.raises(ValueError):
        find_free_slots([], (12, 10), min_duration=1)


def test_inputs_not_mutated():
    base = [(10, 20), (0, 5)]
    busy = [(6, 7), (1, 2)]
    subtract_intervals(base, busy)
    assert base == [(10, 20), (0, 5)]
    assert busy == [(6, 7), (1, 2)]
