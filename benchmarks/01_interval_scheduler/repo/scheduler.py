"""Half-open interval scheduler utilities."""

from __future__ import annotations

Interval = tuple[int, int]


def merge_intervals(intervals: list[Interval]) -> list[Interval]:
    if not intervals:
        return []
    intervals.sort()
    merged: list[Interval] = [intervals[0]]
    for start, end in intervals[1:]:
        prev_start, prev_end = merged[-1]
        if start < prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract_intervals(base: list[Interval], busy: list[Interval]) -> list[Interval]:
    clean_base = merge_intervals(base)
    clean_busy = merge_intervals(busy)
    result: list[Interval] = []
    for b_start, b_end in clean_base:
        cur_start = b_start
        for u_start, u_end in clean_busy:
            if u_end <= cur_start:
                continue
            if u_start >= b_end:
                break
            if u_start > cur_start:
                result.append((cur_start, u_start))
            cur_start = u_end
        if cur_start < b_end:
            result.append((cur_start, b_end))
    return result


def find_free_slots(
    busy: list[Interval],
    window: Interval,
    min_duration: int,
) -> list[Interval]:
    w_start, w_end = window
    free = subtract_intervals([(w_start, w_end)], busy)
    return [(s, e) for s, e in free if (e - s) > min_duration]
