"""Check a prespecified two-condition contrast. No fitting or imputation."""
import math


def _key(x):
    if not isinstance(x, str) or not x.strip():
        raise ValueError("empty or non-string ID")
    return x


def _number(x):
    if isinstance(x, bool) or not isinstance(x, (str, int, float)) or not math.isfinite(float(x)):
        raise ValueError("non-finite measurement")
    return float(x)


def compare(records, roster, runs, *, tolerance=None):
    """One measure and unit per call. Roster maps unit ID to (A ID, B ID).
    Use None only for an explicitly missing side. Input tuples contain
    (unit ID, side ID, run ID, reference[, prediction]). A run is a repeat.
    No tolerance means numeric sign only. Caller justifies any supplied band.
    """
    runs = tuple(_key(r) for r in runs)
    if not roster or not runs or len(set(runs)) != len(runs):
        raise ValueError("empty or duplicate runs/units")
    band = 0 if tolerance is None else _number(tolerance)
    if band < 0:
        raise ValueError("negative tolerance")
    expected = {}
    incomplete = {}
    for unit, ids in roster.items():
        if not isinstance(ids, (list, tuple)) or len(ids) != 2 or ids[0] == ids[1]:
            raise ValueError("two distinct side IDs required")
        if None in ids:
            incomplete[unit] = "A" if ids[0] is None else "B"
        for i in ids:
            if i is None:
                continue
            if _key(i) in expected:
                raise ValueError("observation ID reused")
            expected[i] = _key(unit)
    values, refs, width = {}, {}, None
    for row in records:
        if len(row) not in (4, 5) or (width is not None and width != len(row)):
            raise ValueError("inconsistent record shape")
        width = len(row)
        unit, side, run = map(_key, row[:3])
        if expected.get(side) != unit or run not in runs:
            raise ValueError("record outside roster: " + side)
        if (side, run) in values:
            raise ValueError("duplicate record: " + side)
        vals = tuple(map(_number, row[3:]))
        if refs.setdefault(side, vals[0]) != vals[0]:
            raise ValueError("reference changed across repeats: " + side)
        values[side, run] = vals
    if len(values) != len(expected) * len(runs):
        raise ValueError("missing record in planned comparison")
    pairs = []
    for unit in sorted(roster):
        if unit in incomplete:
            continue
        a, b = roster[unit]
        for run in runs:
            left, right = values[a, run], values[b, run]
            diff = _number(right[0] - left[0])
            direction = 0 if abs(diff) <= band else (1 if diff > 0 else -1)
            item = dict(unit=unit, a=a, b=b, run=run, delta=diff, direction=direction)
            if width == 5:
                pred = _number(right[1] - left[1])
                status = ("undecided" if not direction else "tie" if abs(pred) <= band
                          else "same" if pred * direction > 0 else "opposite")
                item.update(predicted=pred, error=_number(pred - diff), status=status)
            pairs.append(item)
    return dict(units=len(roster), complete=len(roster)-len(incomplete),
                missing=incomplete, repeats=len(runs), tolerance=tolerance, pairs=pairs)
