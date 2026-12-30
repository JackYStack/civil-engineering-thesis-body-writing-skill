"""Bind linked views to the same observations. No chart, palette or display order is prescribed.

Selection, cell binding and histogram checks adapted from CCFA-Skills 093dc3b3,
ccf-visual-composer/resources/python/ccfa_figure_{data,layouts}.py, MIT.
Civil accepts explicit in-memory records, never discovers files or executes a spec.
"""
# MIT License
#
# Copyright (c) 2026 Chaoyue Li
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import math
import re


class DataBindingError(ValueError):
    """An explicit data source or binding cannot be used as declared."""


def _fail(message):
    raise DataBindingError(message)


def _name(value, context):
    if not isinstance(value, str) or not value.strip():
        _fail(f"{context} must be a nonempty column or source name")
    return value


def _number(value, context):
    if isinstance(value, bool) or value is None:
        _fail(f"{context} requires a finite number, received {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isfinite(value):
            return value
    elif isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"[+-]?\d+", text):
            return int(text)
        if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", text):
            result = float(text)
            if math.isfinite(result):
                return result
    _fail(f"{context} requires a finite number, received {value!r}")


def _column(rows, name, context):
    name = _name(name, context)
    for number, row in enumerate(rows, 1):
        if name not in row:
            _fail(f"{context}: column {name!r} is missing from selected row {number}")
    return [row[name] for row in rows]


def _category(value, context):
    if type(value) not in (int, float, str) or isinstance(value, str) and not value.strip():
        _fail(f"{context} requires non-null scalar category identifiers")
    if isinstance(value, float) and not math.isfinite(value):
        _fail(f"{context} contains a non-finite category")
    return ("number" if type(value) in (int, float) else "string", value)


def _order(values, context):
    if not isinstance(values, list) or not values:
        _fail(f"{context} must be a nonempty explicit axis order")
    keys = [_category(value, context) for value in values]
    if len(set(keys)) != len(keys):
        _fail(f"{context} contains duplicate category identifiers")
    return keys


def _matrix(binding, rows, context):
    required = {"row", "column", "value", "row_order", "column_order"}
    if not isinstance(binding, dict) or set(binding) != required:
        _fail(f"{context}.matrix needs row, column, value, row_order and column_order")
    row_keys = _order(binding["row_order"], context + ".matrix.row_order")
    column_keys = _order(binding["column_order"], context + ".matrix.column_order")
    row_values = _column(rows, binding["row"], context)
    column_values = _column(rows, binding["column"], context)
    values = _column(rows, binding["value"], context)
    cells = {}
    for row, column, value in zip(row_values, column_values, values):
        key = (_category(row, context), _category(column, context))
        if key[0] not in row_keys or key[1] not in column_keys:
            _fail(f"{context}: matrix axis orders omit an observed category")
        if key in cells:
            _fail(f"{context}: duplicate matrix cell at {row!r}, {column!r}; provide an explicit aggregate instead")
        cells[key] = _number(value, context)
    missing = [(r, c) for r in row_keys for c in column_keys if (r, c) not in cells]
    if missing:
        _fail(f"{context}: missing matrix cell at {missing[0][0][1]!r}, {missing[0][1][1]!r}")
    return [[cells[(r, c)] for c in column_keys] for r in row_keys]


def _bin_counts(values, edges, name):
    import numpy as np
    edges = np.array([_number(v, name) for v in edges], dtype=float)
    if len(edges) < 2 or np.any(np.diff(edges) <= 0):
        _fail(f"{name} must be strictly increasing")
    if np.any(values < edges[0]) or np.any(values > edges[-1]):
        _fail(f"Every observation must fall inside {name}")
    return edges, np.histogram(values, bins=edges)[0]


def _roles(names):
    if not names or len(set(_name(n, "role") for n in names)) != len(names):
        _fail("Name each distinct field once")


def _rows(records):
    rows = list(records)
    if not rows or not all(isinstance(row, dict) for row in rows):
        _fail("Supply records from one explicitly selected population")
    return rows


def _linked(records, key, fields):
    rows = _rows(records)
    keys = [key] if isinstance(key, str) else list(key)
    if not keys:
        _fail("Supply the observation identity, including any repeat or frame")
    _roles(keys)
    _roles(fields)
    identities = [tuple(_category(row[k], "key") for k in keys) for row in rows
                  if all(k in row for k in keys)]
    if len(identities) != len(rows) or len(set(identities)) != len(rows):
        _fail("Missing or duplicate observation identity")
    return {field: [_number(v, field) for v in _column(rows, field, "view")] for field in fields}


def joint_marginals(records, *, key, x, y, x_edges, y_edges):
    """Return XY and both sets of raw counts. No independent dropping or clipping."""
    import numpy as np
    columns = _linked(records, key, [x, y])
    a, b = (np.asarray(columns[name], dtype=float) for name in (x, y))
    ex, nx = _bin_counts(a, x_edges, "x_edges")
    ey, ny = _bin_counts(b, y_edges, "y_edges")
    xy = np.histogram2d(a, b, bins=[ex, ey])[0].astype(int)
    if not np.array_equal(xy.sum(1), nx) or not np.array_equal(xy.sum(0), ny):
        _fail("Inconsistent margins")
    return dict(x=a, y=b, nx=nx, ny=ny, counts=xy)


def aligned_tracks(records, *, key, position, channels):
    """Each row supplies the same position to all channels. Keep recorded path order."""
    if not isinstance(channels, dict) or not channels:
        _fail("Name the channels and their units")
    for unit in channels.values():
        _name(unit, "unit")
    values = _linked(records, key, [position, *channels])
    return dict(x=values.pop(position), tracks=values, units=dict(channels))


def matrix_slices(records, *, row, column, value, row_order, column_order, at):
    """Select by actual axis keys, not insertion order or an inferred optimum."""
    _roles([row, column, value])
    rows = _rows(records)
    binding = dict(row=row, column=column, value=value,
                   row_order=list(row_order), column_order=list(column_order))
    grid = _matrix(binding, rows, "view")
    if not isinstance(at, dict) or set(at) != {row, column}:
        _fail("Name the row and column of the shared cell")
    indices = []
    for name, order in [(row, binding["row_order"]), (column, binding["column_order"])]:
        keys = _order(order, name)
        selected = _category(at[name], name)
        if selected not in keys:
            _fail("Requested coordinate is outside the matrix")
        indices.append(keys.index(selected))
    i, j = indices
    return dict(matrix=grid, row=list(grid[i]), column=[r[j] for r in grid], shared=grid[i][j])
