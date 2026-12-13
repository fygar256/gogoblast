#!/usr/bin/env python3
"""GOGOBLAST - arrow extraction puzzle.

Rule: Each arrow's head points out of the tangle in one of 4 directions.
Click an arrow (head or body) whose path to the board edge is clear to
pull that arrow out, sliding along its own line. Clear every arrow to win the level.
"""

import math
import random
import sys
import pygame

# ---------------------------------------------------------------- config --
WINDOW_W, WINDOW_H = 1000, 760
TOP_BAR = 90
MARGIN = 20
FPS = 60

COLOR_BG = (236, 241, 253)
COLOR_PANEL = (221, 229, 247)
COLOR_ARROW = (15, 15, 20)
COLOR_SPOT = (60, 180, 90)
COLOR_HEART = (225, 55, 75)
COLOR_HEART_LOST = (195, 200, 215)
COLOR_TEXT = (30, 34, 45)
COLOR_SUBTEXT = (90, 98, 120)

REMOVE_DURATION = 0.35
CELL_PX = 12       # on-screen cell size; the board grows visibly with the level
MAX_SIDE = 44      # largest square board: keeps growing through level 40
MAX_HEARTS = 5     # wrong clicks allowed per level
FINAL_LEVEL = 40   # clearing this level wins the game
FREE_RATIO = 0.25  # share of arrows that point straight off the board at the start


# ---------------------------------------------------------------- model ---
class Arrow:
    def __init__(self, idx, cells, direction):
        self.idx = idx
        self.cells = cells  # list of (col, row), tail -> head
        self.cells_set = set(cells)
        self.direction = direction  # (dx, dy)
        self.removed = False
        self.removing = False
        self.remove_t = 0.0
        self.extractable = False
        self.shake_t = 0.0
        self.fixed = False  # a straight line dividing the board: later passes leave it alone

    @property
    def head(self):
        return self.cells[-1]


DIR4 = [(1, 0), (-1, 0), (0, 1), (0, -1)]


def _ring_cells(cols, rows, r):
    """Cells forming the concentric ring at depth `r` (0 = outermost),
    ordered as a walk around the ring. Degenerates to a single row/column
    (or a single cell) once the ring collapses near the board's center."""
    left, right = r, cols - 1 - r
    top, bottom = r, rows - 1 - r
    if left > right or top > bottom:
        return []
    if top == bottom:
        return [(c, top) for c in range(left, right + 1)]
    if left == right:
        return [(left, rr) for rr in range(top, bottom + 1)]
    cells = []
    for c in range(left, right + 1):
        cells.append((c, top))
    for rr in range(top + 1, bottom + 1):
        cells.append((right, rr))
    for c in range(right - 1, left - 1, -1):
        cells.append((c, bottom))
    for rr in range(bottom - 1, top, -1):
        cells.append((left, rr))
    return cells


def _winding(cells):
    """How far a path curls around, in quarter turns: the largest net turn
    in one rotational sense over any stretch of the path (so a C shape still
    counts even if its shaft then bends the other way). >= 2 is a U shape,
    >= 3 wraps around."""
    steps = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(cells, cells[1:])]
    total = lo = hi = 0
    for (x1, y1), (x2, y2) in zip(steps, steps[1:]):
        total += x1 * y2 - y1 * x2
        lo, hi = min(lo, total), max(hi, total)
    return hi - lo


def _cut_run(run, rng, min_chunk, max_chunk, wrap_prob=0.0):
    if len(run) < min_chunk:
        return [run]
    chunks = []
    i, n = 0, len(run)
    while i < n:
        remaining = n - i
        if rng.random() < wrap_prob and remaining > max_chunk:
            # an occasional long piece that runs around the ring's corners,
            # giving a C-shaped arrow that wraps around the inner rings
            take = rng.randint(max_chunk, max(max_chunk, remaining * 2 // 3))
        else:
            take = min(rng.randint(min_chunk, max_chunk), remaining)
        if 0 < remaining - take < min_chunk:
            take = remaining
        chunks.append(run[i:i + take])
        i += take
    return chunks


def _ring_corners(cols, rows, r):
    left, right, top, bottom = r, cols - 1 - r, r, rows - 1 - r
    return {(left, top), (right, top), (right, bottom), (left, bottom)}


def _fill_board(cols, rows, rng, min_chunk, max_chunk, wrap_prob=0.0):
    """Tile the whole board as concentric rings, each cut into chunks whose
    heads point along the ring (so the last segment is the shaft).

    A head's exit is a straight line along its ring's side and then on
    through the outer rings, so every arrow only ever waits on arrows
    further along its own ring or on outer rings. Each ring is walked in a
    random direction and cut so that one chunk ends exactly on a corner,
    pointing straight out of the ring; that breaks the only possible
    waiting loop (all the way round a ring), so the board is always
    clearable from the outside in. On a full board the only arrows free at
    the start are outer-ring chunks ending on a board corner -- usually
    just one or two."""
    arrows = []
    carry = []  # a ring too small to cut (the lone center cell of an odd board)
    for r in range(min(cols, rows) // 2, -1, -1):
        ring = _ring_cells(cols, rows, r)
        if not ring:
            continue
        if len(ring) < min_chunk:
            carry = ring
            continue
        if rng.random() < 0.5:
            ring = ring[::-1]
        if r < cols - 1 - r and r < rows - 1 - r:
            corners = _ring_corners(cols, rows, r)
            k = rng.choice([i for i, c in enumerate(ring) if c in corners])
            ring = ring[k + 1:] + ring[:k + 1]  # the walk ends exactly on that corner
        if carry:
            # the walk now starts on the cell right after a corner, which on
            # the 3x3 ring around an odd board's center touches that center
            (cx, cy), (fx, fy) = carry[-1], ring[0]
            if abs(cx - fx) + abs(cy - fy) != 1:
                return None
            ring = carry + ring
            carry = []
        for chunk in _cut_run(ring, rng, min_chunk, max_chunk, wrap_prob):
            (px, py), (hx, hy) = chunk[-2], chunk[-1]
            arrows.append(Arrow(len(arrows), chunk, (hx - px, hy - py)))
    if carry:
        return None
    return arrows


def _cut_line(arrows, line):
    """Lay the straight `line` over the board as a new arrow, cutting every
    arrow it crosses into the runs left on either side of it. A run of two
    or more cells becomes its own arrow, pointing along its last segment; a
    lone cell is given to a neighbouring arrow whose tail it touches (so
    that arrow keeps its head). Returns a new arrow list (the given arrows
    are left untouched), or None if a lone cell has nowhere to go."""
    on_line = set(line)
    kept, pieces = [], []
    for a in arrows:
        if not a.cells_set & on_line:
            b = Arrow(0, list(a.cells), a.direction)
            b.fixed = a.fixed
            kept.append(b)
            continue
        run = []
        for c in a.cells + [None]:
            if c is None or c in on_line:
                if run:
                    pieces.append(run)
                run = []
            else:
                run.append(c)
    out = list(kept)
    lone = []
    for cells in pieces:
        if len(cells) == 1:
            lone.append(cells[0])
        else:
            (px, py), (hx, hy) = cells[-2], cells[-1]
            out.append(Arrow(0, cells, (hx - px, hy - py)))
    (px, py), (hx, hy) = line[-2], line[-1]
    divider = Arrow(0, list(line), (hx - px, hy - py))
    divider.fixed = True
    for x, y in lone:
        for b in out:
            if b.fixed:
                continue
            tx, ty = b.cells[0]
            if abs(tx - x) + abs(ty - y) == 1:
                b.cells = [(x, y)] + b.cells
                b.cells_set = set(b.cells)
                break
        else:
            return None
    return out + [divider]


def _frame_path(x, y, w, h, rng):
    """A big arrow running round the inside edge of the rectangle: it
    starts on the cell after a corner, goes all the way round three sides
    and most of the fourth, and stops 2-4 cells short of where it began,
    so it curls three quarters of the way round (and more) with the
    rectangle's inside enclosed. The gap always takes in the corner just
    before the start, so the head's exit runs out through the gap rather
    than into its own tail. None if the fourth side is too short."""
    ring = [(c + x, r + y) for c, r in _ring_cells(w, h, 0)]
    if rng.random() < 0.5:
        ring = ring[::-1]
    corners = _ring_corners(w, h, 0)
    corners = {(c + x, r + y) for c, r in corners}
    k = rng.choice([i for i, c in enumerate(ring) if c in corners])
    ring = ring[k + 1:] + ring[:k + 1]  # ends on that corner
    n = len(ring)
    p = max(i for i, c in enumerate(ring[:-1]) if c in corners)
    room = n - p - 2  # cells of the fourth side the gap may take, corner included
    if room < 2:
        return None
    return ring[:n - rng.randint(2, min(4, room))]


def _add_dividers(cols, rows, arrows, rng, count, min_side=2, tries=8, nest=0.8,
                  nest_min=10, frame_prob=0.4):
    """Split the board with up to `count` long arrows, cut into an already
    clearable board one at a time (see _cut_line). Most are straight lines
    across the whole of a rectangle (wall to wall), across its longer side
    and pointing either way along it, splitting it in two. Some (chance
    `frame_prob`, in rectangles at least 6 cells each way) are frames
    instead: a big arrow curling round the rectangle's inside edge (see
    _frame_path), leaving the rectangle inside it as the next section.
    Usually (chance `nest`) the next arrow goes into a section the last
    one just made, so sections nest inside one another many levels deep
    and the frames end up wrapped round smaller sections; otherwise, or
    once those are narrower than `nest_min` (small rectangles leave no
    room for arrows to curl), the biggest rectangle is split next. A cut
    is kept only if the board can still be fully cleared, with stuck
    arrows reversed if need be (see _untangle). The dividing arrows are
    marked fixed so the later passes keep them whole; since no other arrow
    can join across them, the sections stay apart."""
    regions = [(0, 0, cols, rows)]
    focus = []  # the sections made by the last arrow
    for _ in range(count):
        order = sorted(regions, key=lambda g: -g[2] * g[3])
        focus = [g for g in focus if min(g[2], g[3]) >= nest_min]
        if focus and rng.random() < nest:
            # either part, the bigger one more often
            focus.sort(key=lambda g: -g[2] * g[3] * rng.random())
            order = focus + [g for g in order if g not in focus]
        done = False
        for x, y, w, h in order:
            axes = []
            if w >= 2 * min_side + 1:
                axes.append('v')
            if h >= 2 * min_side + 1:
                axes.append('h')
            if len(axes) == 2 and w != h:
                axes = ['v' if w > h else 'h']
            for _ in range(tries if axes else 0):
                line = None
                if w >= 6 and h >= 6 and rng.random() < frame_prob:
                    line = _frame_path(x, y, w, h, rng)
                    parts = [(x + 1, y + 1, w - 2, h - 2)]
                if line is None:
                    if rng.choice(axes) == 'v':
                        c = rng.randint(x + min_side, x + w - min_side - 1)
                        line = [(c, r) for r in range(y, y + h)]
                        parts = [(x, y, c - x, h), (c + 1, y, x + w - c - 1, h)]
                    else:
                        r = rng.randint(y + min_side, y + h - min_side - 1)
                        line = [(c, r) for c in range(x, x + w)]
                        parts = [(x, y, w, r - y), (x, r + 1, w, y + h - r - 1)]
                    if rng.random() < 0.5:
                        line = line[::-1]
                cut = _cut_line(arrows, line)
                if cut is None:
                    continue
                if not _untangle(cols, rows, cut, rng, max_steps=60):
                    continue
                arrows = cut
                regions.remove((x, y, w, h))
                regions += parts
                focus = parts
                done = True
                break
            if done:
                break
        if not done:
            break
    return arrows


def _reverse(a):
    a.cells = a.cells[::-1]
    (px, py), (hx, hy) = a.cells[-2], a.cells[-1]
    a.direction = (hx - px, hy - py)


def _ray_clear(cols, rows, head, direction, occ):
    x, y = head
    dx, dy = direction
    x += dx
    y += dy
    while 0 <= x < cols and 0 <= y < rows:
        if (x, y) in occ:
            return False
        x += dx
        y += dy
    return True


def _untangle(cols, rows, arrows, rng, max_steps=300):
    """With many dividing lines, the parts left between them easily block
    each other in a loop. Reverse stuck arrows one at a time (any arrow,
    dividing lines included) until the board can be fully cleared: first
    one whose reversed exit runs clear of the stuck arrows (so it can be
    pulled out once the others are gone), otherwise a random one, kept
    when fewer arrows are left stuck (and now and then when it's no worse,
    to get past plateaus)."""
    stuck = _stuck_arrows(cols, rows, arrows)
    for _ in range(max_steps):
        if not stuck:
            return True
        occ = set().union(*(a.cells_set for a in stuck))
        rng.shuffle(stuck)
        for a in stuck:
            (hx, hy), (px, py) = a.cells[0], a.cells[1]
            if _ray_clear(cols, rows, (hx, hy), (hx - px, hy - py), occ):
                _reverse(a)
                stuck = _stuck_arrows(cols, rows, arrows)
                break
        else:
            a = stuck[0]
            _reverse(a)
            now = _stuck_arrows(cols, rows, arrows)
            if len(now) < len(stuck) or (len(now) == len(stuck) and rng.random() < 0.3):
                stuck = now
            else:
                _reverse(a)
    return not stuck


def _is_valid_board(cols, rows, arrows):
    seen = set()
    for a in arrows:
        if len(a.cells) < 2 or len(a.cells_set) != len(a.cells):
            return False
        for (x1, y1), (x2, y2) in zip(a.cells, a.cells[1:]):
            if abs(x1 - x2) + abs(y1 - y2) != 1:
                return False
        (px, py), (hx, hy) = a.cells[-2], a.cells[-1]
        if (hx - px, hy - py) != a.direction:
            return False
        if seen & a.cells_set:
            return False
        seen |= a.cells_set
    return len(seen) == cols * rows and _is_fully_solvable(cols, rows, arrows)


def _merge_arrows(cols, rows, arrows, rng, max_len, attempts, wrap_bias=0.0,
                  wrap_len_bonus=0):
    """Grow long, winding arrows by joining neighbours: when arrow A's tail
    touches either end of arrow B, B is spliced in front of A (A keeps its
    head, direction and shaft; B's head becomes ordinary body). A join is
    kept only if the board can still be fully cleared, since a merged arrow
    can tie together dependencies that used to be resolvable separately.

    A join may exceed max_len by up to wrap_len_bonus cells, but only when
    it makes the arrow wrap around further (>= 270 degrees) -- that lets
    spirals form without turning every arrow into a long one."""
    owner = {c: a for a in arrows for c in a.cells}
    for _ in range(attempts):
        a = rng.choice(arrows)
        if a.fixed:
            continue
        tx, ty = a.cells[0]
        options = []
        for dx, dy in DIR4:
            b = owner.get((tx + dx, ty + dy))
            if (b is None or b is a or b.fixed
                    or len(a.cells) + len(b.cells) > max_len + wrap_len_bonus):
                continue
            if b.cells[-1] == (tx + dx, ty + dy):
                joined = b.cells + a.cells
            elif b.cells[0] == (tx + dx, ty + dy):
                joined = b.cells[::-1] + a.cells
            else:
                continue
            if len(joined) > max_len:
                w = _winding(joined)
                if w < 3 or w <= max(_winding(a.cells), _winding(b.cells)):
                    continue
            options.append((b, joined))
        if not options:
            continue
        if rng.random() < wrap_bias:
            # favour the join that curls the arrow around the most
            b, joined = max(options, key=lambda o: _winding(o[1]))
        else:
            b, joined = rng.choice(options)
        old_cells = a.cells
        a.cells, a.cells_set = joined, set(joined)
        arrows.remove(b)
        if _is_fully_solvable(cols, rows, arrows):
            for c in b.cells:
                owner[c] = a
        else:
            a.cells, a.cells_set = old_cells, set(old_cells)
            arrows.append(b)
    return arrows


def _grow_spirals(cols, rows, arrows, max_len, min_winding=2):
    """Targeted pass after random joining: take arrows that already curl
    (U shape or more; with min_winding=1, L shapes too) and keep splicing a
    tail neighbour onto them as long as that makes them wrap around
    further, turning L shapes into U shapes and C shapes into spirals.
    Each join is kept only if the board stays fully clearable."""
    owner = {c: a for a in arrows for c in a.cells}
    improved = True
    while improved:
        improved = False
        for a in sorted(arrows, key=lambda x: -_winding(x.cells)):
            if a not in arrows:
                continue
            wa = _winding(a.cells)
            if wa < min_winding:
                continue
            tx, ty = a.cells[0]
            options = []
            for dx, dy in DIR4:
                b = owner.get((tx + dx, ty + dy))
                if b is None or b is a or b.fixed or len(a.cells) + len(b.cells) > max_len:
                    continue
                if b.cells[-1] == (tx + dx, ty + dy):
                    joined = b.cells + a.cells
                elif b.cells[0] == (tx + dx, ty + dy):
                    joined = b.cells[::-1] + a.cells
                else:
                    continue
                if _winding(joined) > wa:
                    options.append((b, joined))
            for b, joined in sorted(options, key=lambda o: -_winding(o[1])):
                old_cells = a.cells
                a.cells, a.cells_set = joined, set(joined)
                arrows.remove(b)
                if _is_fully_solvable(cols, rows, arrows):
                    for c in b.cells:
                        owner[c] = a
                    improved = True
                    break
                a.cells, a.cells_set = old_cells, set(old_cells)
                arrows.append(b)
    return arrows


def _curl_arrows(cols, rows, arrows, rng, long_len, max_len):
    """Bend arrows into U shapes and further by taking cells off a
    neighbour's end: when the cell next to arrow A's tail is an end of
    arrow B, that cell moves over to A if it makes A curl around further.
    B keeps at least two cells (taking its head gives it a new head
    pointing along its new last segment), so both stay proper arrows;
    two arrows lying side by side become a hairpin after two moves. A move
    must raise the two arrows' curl taken together, so cells can't pass
    back and forth for ever. When that isn't possible, A may instead take
    in the whole of a neighbouring arrow that doesn't curl, if that bends
    A into a U shape or more (up to `max_len` + 10 cells). Long
    straight arrows (and the dividing lines) are left alone, on both
    sides. Each move is kept only if the board stays fully clearable."""
    def locked(a):
        return a.fixed or (len(a.cells) >= long_len and _is_straight(a.cells))

    owner = {c: a for a in arrows for c in a.cells}
    improved = True
    while improved:
        improved = False
        order = list(arrows)
        rng.shuffle(order)
        for a in order:
            if a not in arrows or locked(a) or len(a.cells) >= max_len:
                continue
            wa = _winding(a.cells)
            tx, ty = a.cells[0]
            options = []
            for dx, dy in DIR4:
                n = (tx + dx, ty + dy)
                b = owner.get(n)
                if b is None or b is a or locked(b) or len(b.cells) < 3:
                    continue
                if b.cells[0] == n:
                    rest = b.cells[1:]
                elif b.cells[-1] == n:
                    rest = b.cells[:-1]
                else:
                    continue
                grown = [n] + a.cells
                w = _winding(grown)
                if w + _winding(rest) > wa + _winding(b.cells):
                    options.append((w, b, grown, rest))
            if not options and wa < 2:
                for dx, dy in DIR4:
                    n = (tx + dx, ty + dy)
                    b = owner.get(n)
                    if (b is None or b is a or locked(b) or _winding(b.cells) >= 2
                            or len(a.cells) + len(b.cells) > max_len + 10):
                        continue
                    if b.cells[-1] == n:
                        joined = b.cells + a.cells
                    elif b.cells[0] == n:
                        joined = b.cells[::-1] + a.cells
                    else:
                        continue
                    if _winding(joined) >= 2:
                        options.append((_winding(joined), b, joined, None))
            for w, b, grown, rest in sorted(options, key=lambda o: -o[0]):
                if rest is None:
                    old_a = a.cells
                    a.cells, a.cells_set = grown, set(grown)
                    arrows.remove(b)
                    if _is_fully_solvable(cols, rows, arrows):
                        for c in b.cells:
                            owner[c] = a
                        improved = True
                        break
                    a.cells, a.cells_set = old_a, set(old_a)
                    arrows.append(b)
                    continue
                old_a, old_b, old_dir = a.cells, b.cells, b.direction
                a.cells, a.cells_set = grown, set(grown)
                (px, py), (hx, hy) = rest[-2], rest[-1]
                b.cells, b.cells_set, b.direction = rest, set(rest), (hx - px, hy - py)
                if _is_fully_solvable(cols, rows, arrows):
                    owner[grown[0]] = a
                    improved = True
                    break
                a.cells, a.cells_set = old_a, set(old_a)
                b.cells, b.cells_set, b.direction = old_b, set(old_b), old_dir
    return arrows


def _split_arrows(cols, rows, arrows, rng, frac):
    """Make short arrows by snipping a 2-4 cell piece off the tail of arrows
    that don't curl into a U shape (U shapes and spirals are left intact). The piece becomes its
    own arrow pointing along its last segment, so it has a shaft by
    construction; the rest keeps the original head and shaft. A split is
    kept only if the board can still be fully cleared."""
    for a in list(arrows):
        if a.fixed or len(a.cells) < 6 or _winding(a.cells) >= 2 or rng.random() >= frac:
            continue
        k = rng.randint(2, min(4, len(a.cells) - 2))
        piece, rest = a.cells[:k], a.cells[k:]
        (px, py), (hx, hy) = piece[-2], piece[-1]
        short = Arrow(len(arrows), piece, (hx - px, hy - py))
        old_cells = a.cells
        a.cells, a.cells_set = rest, set(rest)
        arrows.append(short)
        if not _is_fully_solvable(cols, rows, arrows):
            arrows.remove(short)
            a.cells, a.cells_set = old_cells, set(old_cells)
    return arrows


def _is_straight(cells):
    (x0, y0), (x1, y1) = cells[0], cells[-1]
    return (x0 == x1 or y0 == y1) and len(cells) == abs(x1 - x0) + abs(y1 - y0) + 1


def _long_kinds(arrows, long_len):
    """Count long straight arrows and long wrapping (U shape or more) ones."""
    straight = wrap = 0
    for a in arrows:
        if len(a.cells) < long_len:
            continue
        if _is_straight(a.cells):
            straight += 1
        elif _winding(a.cells) >= 2:
            wrap += 1
    return straight, wrap


def _carve_straights(cols, rows, arrows, rng, long_len, share=0.5):
    """Keep some long straight arrows next to the long wrapping ones: while
    the straight ones number less than `share` of the wrapping ones (the
    dividing lines count as straight), cut a straight stretch of at
    least `long_len` cells out of some arrow as its own arrow (pointing
    either way along the stretch). The part after the stretch keeps the
    old head; the part before it gets a head of its own. Arrows that don't
    wrap are tried first so spirals are kept where possible. A cut is kept
    only if it brings the two counts closer and the board stays fully
    clearable."""
    def make(cells):
        (px, py), (hx, hy) = cells[-2], cells[-1]
        return Arrow(0, cells, (hx - px, hy - py))

    while True:
        straight, wrap = _long_kinds(arrows, long_len)
        gap = share * wrap - straight
        if gap <= 0:
            return arrows
        sources = [a for a in arrows if len(a.cells) > long_len
                   and not a.fixed and not _is_straight(a.cells)]
        rng.shuffle(sources)
        sources.sort(key=lambda a: _winding(a.cells) >= 2)
        changed = False
        for a in sources:
            cells = a.cells
            n = len(cells)
            # maximal straight runs of cells, as [start, end) index ranges
            steps = [(b[0] - c[0], b[1] - c[1]) for c, b in zip(cells, cells[1:])]
            runs, s = [], 0
            for k in range(1, len(steps) + 1):
                if k == len(steps) or steps[k] != steps[s]:
                    if k + 1 - s >= long_len:
                        runs.append((s, k + 1))
                    s = k
            cuts = []
            for s, e in runs:
                for i in range(s, e - long_len + 1):
                    for j in range(i + long_len, e + 1):
                        if 0 < i < 2 or 0 < n - j < 2:
                            continue
                        cuts.append((i, j))
            rng.shuffle(cuts)
            for i, j in cuts[:12]:
                piece, left, right = cells[i:j], cells[:i], cells[j:]
                if rng.random() < 0.5:
                    piece = piece[::-1]
                new_parts = [make(piece)] + ([make(left)] if left else [])
                old = a.cells
                if right:
                    a.cells, a.cells_set = right, set(right)
                else:
                    arrows.remove(a)
                arrows.extend(new_parts)
                s2, w2 = _long_kinds(arrows, long_len)
                if abs(share * w2 - s2) < gap and _is_fully_solvable(cols, rows, arrows):
                    changed = True
                    break
                for p in new_parts:
                    arrows.remove(p)
                if right:
                    a.cells, a.cells_set = old, set(old)
                else:
                    arrows.append(a)
            if changed:
                break
        if not changed:
            return arrows


def _free_arrows(cols, rows, arrows):
    """Arrows whose exit is already clear. On a fully packed board these
    are exactly the ones sitting on the edge and pointing straight out."""
    occ = set().union(*(a.cells_set for a in arrows))
    free = []
    for a in arrows:
        x, y = a.head
        dx, dy = a.direction
        x += dx
        y += dy
        while 0 <= x < cols and 0 <= y < rows and (x, y) not in occ:
            x += dx
            y += dy
        if not (0 <= x < cols and 0 <= y < rows):
            free.append(a)
    return free


def _reduce_free(cols, rows, arrows, rng, keep, max_len=60):
    """Cut down the arrows that point straight off the board at the start,
    until only `keep` remain (or nothing more can be done). Each one is
    either spliced into a neighbour whose tail touches one of its ends (the
    neighbour's head is kept, so this head disappears into a body), or
    flipped so its old tail becomes the head (its last segment is then the
    new shaft). A change is kept only if the board stays fully clearable
    and the number of straight-out arrows actually drops."""
    owner = {c: a for a in arrows for c in a.cells}
    while True:
        free = _free_arrows(cols, rows, arrows)
        if len(free) <= keep:
            return arrows
        rng.shuffle(free)
        changed = False
        for b in free:
            options = [('flip', b, b.cells[::-1])]
            hx, hy = b.cells[-1]
            if b.fixed:
                pass  # a dividing line may only be flipped
            elif len(b.cells) >= 3:
                for dx, dy in DIR4:
                    a = owner.get((hx + dx, hy + dy))
                    if (a is not None and a is not b and not a.fixed
                            and a.cells[0] == (hx + dx, hy + dy)):
                        options.append(('trim', a, [(hx, hy)] + a.cells))
            for end, seq in (() if b.fixed else
                             ((b.cells[-1], b.cells), (b.cells[0], b.cells[::-1]))):
                ex, ey = end
                for dx, dy in DIR4:
                    a = owner.get((ex + dx, ey + dy))
                    if (a is None or a is b or a.fixed or a.cells[0] != (ex + dx, ey + dy)
                            or len(a.cells) + len(b.cells) > max_len):
                        continue
                    options.append(('join', a, seq + a.cells))
            rng.shuffle(options)
            for kind, a, cells in options:
                if kind == 'join':
                    old = a.cells
                    a.cells, a.cells_set = cells, set(cells)
                    arrows.remove(b)
                    if (_is_fully_solvable(cols, rows, arrows)
                            and len(_free_arrows(cols, rows, arrows)) < len(free)):
                        for c in b.cells:
                            owner[c] = a
                        changed = True
                        break
                    a.cells, a.cells_set = old, set(old)
                    arrows.append(b)
                elif kind == 'trim':
                    # hand b's head cell to a's tail; b's new head is the
                    # cell before it, pointing along b's new last segment
                    old_a, old_b, old_dir = a.cells, b.cells, b.direction
                    new_b = b.cells[:-1]
                    (px, py), (qx, qy) = new_b[-2], new_b[-1]
                    a.cells, a.cells_set = cells, set(cells)
                    b.cells, b.cells_set, b.direction = new_b, set(new_b), (qx - px, qy - py)
                    if (_is_fully_solvable(cols, rows, arrows)
                            and len(_free_arrows(cols, rows, arrows)) < len(free)):
                        owner[cells[0]] = a
                        changed = True
                        break
                    a.cells, a.cells_set = old_a, set(old_a)
                    b.cells, b.cells_set, b.direction = old_b, set(old_b), old_dir
                else:
                    old, old_dir = b.cells, b.direction
                    (px, py), (hx, hy) = cells[-2], cells[-1]
                    b.cells, b.cells_set, b.direction = cells, set(cells), (hx - px, hy - py)
                    if (_is_fully_solvable(cols, rows, arrows)
                            and len(_free_arrows(cols, rows, arrows)) < len(free)):
                        changed = True
                        break
                    b.cells, b.cells_set, b.direction = old, set(old), old_dir
            if changed:
                break
        if not changed:
            return arrows


def _on_edge_outward(cols, rows, head, direction):
    x, y = head[0] + direction[0], head[1] + direction[1]
    return not (0 <= x < cols and 0 <= y < rows)


def _raise_free(cols, rows, arrows, rng, ratio, min_piece=2, max_piece=4):
    """Add arrows that point straight off the board until they make up
    `ratio` of all arrows (or nothing more can be done):

    - flip: an arrow whose tail sits on the edge and steps straight inward
      is reversed, so its old tail becomes a head pointing straight out.
      An arrow that is free from the start can always be pulled first, so
      this never makes the board unsolvable.
    - split: where an arrow's line runs from an edge cell straight inward,
      a 2-4 cell piece ending on that edge cell is cut out as a short
      straight-out arrow; what's left on either side keeps or gets its own
      head. Kept only if the board stays fully clearable."""
    def short_of_target():
        return len(_free_arrows(cols, rows, arrows)) < round(ratio * len(arrows))

    def make(cells):
        (px, py), (hx, hy) = cells[-2], cells[-1]
        return Arrow(0, cells, (hx - px, hy - py))

    progress = True
    while short_of_target() and progress:
        progress = False
        free_ids = {id(a) for a in _free_arrows(cols, rows, arrows)}
        candidates = [a for a in arrows if id(a) not in free_ids and not a.fixed]
        rng.shuffle(candidates)

        for a in candidates:
            rev = a.cells[::-1]
            (px, py), (hx, hy) = rev[-2], rev[-1]
            if _on_edge_outward(cols, rows, (hx, hy), (hx - px, hy - py)):
                a.cells, a.cells_set, a.direction = rev, set(rev), (hx - px, hy - py)
                progress = True
                break
        if progress:
            continue

        # extend: an arrow with an end just inside an edge cell grows into
        # that cell, which becomes a head pointing straight out; the edge
        # arrow that owned the cell is split around it
        owner = {c: a for a in arrows for c in a.cells}
        edge = [(c, r) for c in range(cols) for r in range(rows)
                if (c in (0, cols - 1)) != (r in (0, rows - 1))]  # edges, no corners
        rng.shuffle(edge)
        for e in edge:
            ex, ey = e
            inner = ((ex, 1) if ey == 0 else (ex, rows - 2) if ey == rows - 1
                     else (1, ey) if ex == 0 else (cols - 2, ey))
            b, c = owner[e], owner.get(inner)
            if c is None or c is b or b.fixed or c.fixed or id(c) in free_ids:
                continue
            if c.cells[-1] == inner:
                grown = c.cells + [e]
            elif c.cells[0] == inner:
                grown = c.cells[::-1] + [e]
            else:
                continue
            k = b.cells.index(e)
            before, after = b.cells[:k], b.cells[k + 1:]
            if 0 < len(before) < 2 or 0 < len(after) < 2:
                continue
            old_c, old_c_dir = c.cells, c.direction
            old_b, old_b_dir = b.cells, b.direction
            c.cells, c.cells_set, c.direction = grown, set(grown), (ex - inner[0], ey - inner[1])
            extra = None
            if after:
                b.cells, b.cells_set = after, set(after)  # keeps its head
                if before:
                    extra = make(before)
                    arrows.append(extra)
            else:
                nb = make(before)
                b.cells, b.cells_set, b.direction = nb.cells, nb.cells_set, nb.direction
            if _is_fully_solvable(cols, rows, arrows):
                progress = True
                break
            if extra is not None:
                arrows.remove(extra)
            b.cells, b.cells_set, b.direction = old_b, set(old_b), old_b_dir
            c.cells, c.cells_set, c.direction = old_c, set(old_c), old_c_dir
        if progress:
            continue

        for a in candidates:
            cells = a.cells
            n = len(cells)
            for i, c in enumerate(cells):
                for step in (1, -1):  # inward neighbour is the next / previous cell
                    j = i + step
                    if not 0 <= j < n:
                        continue
                    out = (c[0] - cells[j][0], c[1] - cells[j][1])
                    if not _on_edge_outward(cols, rows, c, out):
                        continue
                    size = rng.randint(min_piece, max_piece)
                    if step == 1:
                        piece = cells[i:i + size][::-1]
                        left, right = cells[:i], cells[i + size:]
                    else:
                        piece = cells[max(0, i - size + 1):i + 1]
                        left, right = cells[:max(0, i - size + 1)], cells[i + 1:]
                    if len(piece) < min_piece or 0 < len(left) < 2 or 0 < len(right) < 2:
                        continue
                    new_parts = [make(piece)] + ([make(left)] if left else [])
                    old_cells = a.cells
                    if right:
                        a.cells, a.cells_set = right, set(right)
                        arrows.extend(new_parts)
                    else:
                        arrows.remove(a)
                        arrows.extend(new_parts)
                    if _is_fully_solvable(cols, rows, arrows):
                        progress = True
                        break
                    for p in new_parts:
                        arrows.remove(p)
                    if right:
                        a.cells, a.cells_set = old_cells, set(old_cells)
                    else:
                        arrows.append(a)
                if progress:
                    break
            if progress:
                break
    return arrows


def _dependency_depth(cols, rows, arrows):
    """Rounds needed to clear the board if every currently-free arrow is
    pulled at once each round -- roughly how many moves ahead the player
    has to read. None if the board can't be cleared."""
    remaining = list(arrows)
    rounds = 0
    while remaining:
        occ = set().union(*(a.cells_set for a in remaining))
        free = []
        for a in remaining:
            x, y = a.head
            dx, dy = a.direction
            x += dx
            y += dy
            while 0 <= x < cols and 0 <= y < rows and (x, y) not in occ:
                x += dx
                y += dy
            if not (0 <= x < cols and 0 <= y < rows):
                free.append(a)
        if not free:
            return None
        remaining = [a for a in remaining if a not in free]
        rounds += 1
    return rounds


def _build_board(cols, rows, rng, max_chunk, max_len, free_ratio, long_len,
                 dividers, max_retries=50):
    """Ring tiling -> long straight arrows and frames dividing the board into
    nested sections -> grow spirals -> random winding joins -> grow L and U
    shapes further and curl arrows into U shapes -> snip short arrows off
    the ones that don't curl -> cut long straight arrows out until they
    reach half the long wrapping ones -> curl more arrows into U shapes ->
    bring the arrows that point straight off the board to `free_ratio` of
    the total. The result mixes short arrows, long straight and winding
    ones, spirals and frames, and is re-validated."""
    for _ in range(max_retries):
        board = _fill_board(cols, rows, rng, 2, max_chunk, wrap_prob=0.7)
        if board is None:
            continue
        board = _add_dividers(cols, rows, board, rng, dividers)
        board = _grow_spirals(cols, rows, board, max_len=40)
        board = _merge_arrows(cols, rows, board, rng, max_len,
                              attempts=max(300, 2 * cols * rows),
                              wrap_bias=1.0, wrap_len_bonus=20)
        board = _grow_spirals(cols, rows, board, max_len=40, min_winding=1)
        board = _curl_arrows(cols, rows, board, rng, long_len, max_len)
        board = _split_arrows(cols, rows, board, rng, frac=0.8)
        board = _carve_straights(cols, rows, board, rng, long_len)
        board = _curl_arrows(cols, rows, board, rng, long_len, max_len)
        board = _raise_free(cols, rows, board, rng, free_ratio)
        board = _reduce_free(cols, rows, board, rng,
                             keep=max(1, round(free_ratio * len(board))))
        if _is_valid_board(cols, rows, board):
            return board
    return None


def generate_level(level_number, rng, candidates=12):
    """Difficulty ramps with the level: the board grows, and among several
    generated boards the one whose dependency depth is closest to a
    level-based target is chosen (depth varies a lot between boards with
    identical settings, so picking is what makes the curve smooth)."""
    cols = rows = min(4 + level_number, MAX_SIDE)   # 5x5 at level 1, +1 per level
    max_chunk = max(3, 6 - level_number // 6)   # shorter chunks -> more turns
    max_len = min(12 + level_number // 3, 24)   # long, winding arrows
    target_depth = min(4 + level_number, 14)
    long_len = max(4, cols // 3)   # "long" for balancing straight vs. wrapping arrows
    dividers = 1 + level_number // 2   # straight arrows cutting the board, nested deeper and deeper
    # big boards take long to build: fewer candidates once past 24x24
    candidates = max(3, candidates * 24 * 24 // (cols * rows))

    best, best_gap = None, None
    for _ in range(candidates):
        board = _build_board(cols, rows, rng, max_chunk, max_len, FREE_RATIO, long_len,
                             dividers)
        if board is None:
            continue
        gap = abs(_dependency_depth(cols, rows, board) - target_depth)
        if best is None or gap < best_gap:
            best, best_gap = board, gap
        if gap == 0:
            break
    if best is None:
        raise RuntimeError("could not generate a valid board")
    for new_idx, a in enumerate(best):
        a.idx = new_idx
    return cols, rows, best


def _is_fully_solvable(cols, rows, arrows):
    """Greedy-remove simulation used as a safety net to verify a generated
    board can always be fully cleared."""
    return not _stuck_arrows(cols, rows, arrows)


def _stuck_arrows(cols, rows, arrows):
    """Arrows left over once every arrow that can be pulled out has been,
    over and over. Each arrow waits on the first arrow its exit runs into;
    when that one is pulled out, only the arrows waiting on it are looked
    at again. Works on positions in the list, not idx, since idx values go
    stale while boards are being merged and split."""
    live = [a for a in arrows if not a.removed]
    owner = {}
    for i, a in enumerate(live):
        for c in a.cells:
            owner[c] = i

    def blocker(i):
        a = live[i]
        x, y = a.cells[-1]
        dx, dy = a.direction
        x += dx
        y += dy
        while 0 <= x < cols and 0 <= y < rows:
            j = owner.get((x, y))
            if j is not None:
                return j  # its own body too: a self-pointing arrow is stuck
            x += dx
            y += dy
        return None

    waiting = [[] for _ in live]
    ready = []
    for i in range(len(live)):
        j = blocker(i)
        if j is None:
            ready.append(i)
        elif j != i:
            waiting[j].append(i)
    removed = [False] * len(live)
    while ready:
        i = ready.pop()
        removed[i] = True
        for c in live[i].cells:
            del owner[c]
        for k in waiting[i]:
            j = blocker(k)
            if j is None:
                ready.append(k)
            elif j != k:
                waiting[j].append(k)
    return [a for i, a in enumerate(live) if not removed[i]]


def _arc_lengths(points):
    cum = [0.0]
    for i in range(1, len(points)):
        dx = points[i][0] - points[i - 1][0]
        dy = points[i][1] - points[i - 1][1]
        cum.append(cum[-1] + math.hypot(dx, dy))
    return cum


def _point_at_arc(points, cum, u):
    if u <= 0:
        return points[0]
    if u >= cum[-1]:
        return points[-1]
    for i in range(1, len(cum)):
        if u <= cum[i]:
            seg = cum[i] - cum[i - 1]
            t = (u - cum[i - 1]) / seg if seg > 0 else 0.0
            x = points[i - 1][0] + (points[i][0] - points[i - 1][0]) * t
            y = points[i - 1][1] + (points[i][1] - points[i - 1][1]) * t
            return (x, y)
    return points[-1]


# ------------------------------------------------------------------ game --
class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("GOGOBLAST")
        self.screen = pygame.display.set_mode((WINDOW_W, WINDOW_H))
        self.clock = pygame.time.Clock()
        self.font_big = pygame.font.SysFont(None, 42)
        self.font_mid = pygame.font.SysFont(None, 28)
        self.font_small = pygame.font.SysFont(None, 22)
        self.rng = random.Random()

        self.level = 1
        self.score = 0
        self.selecting = False  # the level select screen is open
        self.select_button = pygame.Rect(0, 0, 0, 0)
        self.cleared_overlay_t = 0.0
        self.heart_flash_t = 0.0
        self.start_level(self.level)

    # -- level setup --------------------------------------------------
    def start_level(self, level_number, keep_hearts=False):
        self.level = level_number
        if not keep_hearts:
            self.hearts = MAX_HEARTS
            self.level_start_score = self.score
        self.game_over = False
        self.won = False
        self.over_t = 0.0
        self.cols, self.rows, self.arrows = generate_level(level_number, self.rng)
        self._layout()
        self.level_cleared = False
        self.cleared_overlay_t = 0.0
        self._refresh_extractable()

    def _layout(self):
        area_w = WINDOW_W - 2 * MARGIN
        area_h = WINDOW_H - TOP_BAR - 2 * MARGIN
        self.cell = min(area_w // self.cols, area_h // self.rows, CELL_PX)
        grid_w = self.cell * self.cols
        grid_h = self.cell * self.rows
        self.ox = MARGIN + (area_w - grid_w) // 2
        self.oy = TOP_BAR + MARGIN + (area_h - grid_h) // 2
        self.board_rect = pygame.Rect(self.ox - 10, self.oy - 10, grid_w + 20, grid_h + 20)

    def _remaining_cells(self):
        cells = set()
        for a in self.arrows:
            if not a.removed and not a.removing:
                cells |= a.cells_set
        return cells

    def _refresh_extractable(self):
        remaining = self._remaining_cells()
        for a in self.arrows:
            if a.removed or a.removing:
                continue
            x, y = a.head
            dx, dy = a.direction
            x += dx
            y += dy
            ok = True
            while 0 <= x < self.cols and 0 <= y < self.rows:
                if (x, y) in remaining:  # its own body blocks it too
                    ok = False
                    break
                x += dx
                y += dy
            a.extractable = ok

    def cell_center(self, c, r):
        return (self.ox + c * self.cell + self.cell / 2,
                self.oy + r * self.cell + self.cell / 2)

    # -- input ----------------------------------------------------------
    def handle_click(self, pos):
        if self.level_cleared or self.game_over:
            return
        mx, my = pos
        if not (self.ox <= mx < self.ox + self.cols * self.cell and
                self.oy <= my < self.oy + self.rows * self.cell):
            return
        c = int((mx - self.ox) // self.cell)
        r = int((my - self.oy) // self.cell)
        for a in self.arrows:
            if a.removed or a.removing:
                continue
            if (c, r) in a.cells_set:
                if a.extractable:
                    a.removing = True
                    a.remove_t = 0.0
                else:
                    a.shake_t = 0.25
                    self.hearts -= 1
                    self.heart_flash_t = 0.5
                    if self.hearts <= 0:
                        self.game_over = True
                return

    # -- update -----------------------------------------------------------
    def update(self, dt):
        any_finished = False
        for a in self.arrows:
            if a.shake_t > 0:
                a.shake_t = max(0.0, a.shake_t - dt)
            if a.removing:
                a.remove_t += dt / REMOVE_DURATION
                if a.remove_t >= 1.0:
                    a.removing = False
                    a.removed = True
                    any_finished = True
                    self.score += 100

        if any_finished:
            self._refresh_extractable()

        if not self.level_cleared and all(a.removed for a in self.arrows):
            self.level_cleared = True
            self.score += 500
            if self.level >= FINAL_LEVEL:
                self.won = True

        if self.level_cleared:
            self.cleared_overlay_t += dt
        if self.game_over:
            self.over_t += dt
        if self.heart_flash_t > 0:
            self.heart_flash_t = max(0.0, self.heart_flash_t - dt)

    def next_level(self):
        if self.won:
            self.score = 0  # start a brand-new game
            self.start_level(1)
        elif self.level_cleared:
            self.start_level(self.level + 1)

    def choose_level(self, level_number):
        """Jump straight to any level from the level select screen, with
        full hearts and the score carried over."""
        self.selecting = False
        self.won = False
        self.start_level(level_number)

    def _level_buttons(self):
        """Rects of the level select screen's buttons, as (level, rect)."""
        per_row, size, gap = 8, 60, 12
        n_rows = (FINAL_LEVEL + per_row - 1) // per_row
        x0 = (WINDOW_W - (per_row * size + (per_row - 1) * gap)) // 2
        y0 = (WINDOW_H - (n_rows * size + (n_rows - 1) * gap)) // 2 + 20
        return [(n, pygame.Rect(x0 + (n - 1) % per_row * (size + gap),
                                y0 + (n - 1) // per_row * (size + gap), size, size))
                for n in range(1, FINAL_LEVEL + 1)]

    def handle_select_click(self, pos):
        for n, rect in self._level_buttons():
            if rect.collidepoint(pos):
                self.choose_level(n)
                return

    def retry(self):
        """After losing all hearts: same level, fresh board, score rolled
        back to what it was when the level started."""
        self.score = self.level_start_score
        self.start_level(self.level)

    def reshuffle(self):
        # a new layout doesn't refill hearts, so it can't be used to dodge them
        if self.game_over:
            self.retry()
        else:
            self.start_level(self.level, keep_hearts=True)

    # -- draw ---------------------------------------------------------
    def line_width(self):
        return max(2, round(self.cell * 0.18))

    def draw_line(self, surface, color, points):
        width = self.line_width()
        if len(points) >= 2:
            pygame.draw.lines(surface, color, False, points, width)
        for p in points:
            pygame.draw.circle(surface, color, (int(p[0]), int(p[1])), width // 2)

    def draw_arrowhead(self, surface, color, head_point, direction):
        """Triangle stays inside the head's own cell (tip reaches at most
        the cell boundary) so it never overlaps a neighboring arrow or
        pokes past the board edge."""
        hx, hy = head_point
        dx, dy = direction
        tip = (hx + dx * self.cell * 0.30, hy + dy * self.cell * 0.30)
        base = (hx, hy)
        px, py = -dy, dx
        half = self.line_width() * 1.6  # wide enough to stand out from the line
        left = (base[0] + px * half, base[1] + py * half)
        right = (base[0] - px * half, base[1] - py * half)
        pygame.draw.polygon(surface, color, [tip, left, right])

    def draw_arrow(self, surface, a, color, points):
        self.draw_line(surface, color, points)
        self.draw_arrowhead(surface, color, points[-1], a.direction)

    def _removal_points(self, a):
        """Points for the still-visible portion of the line, as it is pulled
        out through the exit, following its own bends (not a straight slide).
        Keeps every corner vertex inside the visible window so the drawn
        polyline never cuts a diagonal chord across a bend."""
        base_points = [self.cell_center(c, r) for c, r in a.cells]
        dx, dy = a.direction
        hc, hr = a.head
        if dx == 1:
            cells_to_edge = self.cols - 1 - hc
        elif dx == -1:
            cells_to_edge = hc
        elif dy == 1:
            cells_to_edge = self.rows - 1 - hr
        else:
            cells_to_edge = hr
        exit_len = (cells_to_edge + 1) * self.cell
        far_point = (base_points[-1][0] + dx * exit_len, base_points[-1][1] + dy * exit_len)
        virtual_points = base_points + [far_point]
        cum = _arc_lengths(virtual_points)
        total_virtual = cum[-1]
        path_len = cum[len(base_points) - 1]
        shift = a.remove_t * total_virtual

        u_lo = shift
        u_hi = min(shift + path_len, total_virtual)
        if u_lo >= total_virtual or u_lo >= u_hi:
            return []

        visible = [_point_at_arc(virtual_points, cum, u_lo)]
        for k in range(1, len(virtual_points) - 1):
            if u_lo < cum[k] < u_hi:
                visible.append(virtual_points[k])
        visible.append(_point_at_arc(virtual_points, cum, u_hi))
        return visible

    def draw(self):
        self.screen.fill(COLOR_BG)
        pygame.draw.rect(self.screen, COLOR_PANEL, self.board_rect, border_radius=14)
        spot_r = self.line_width()  # a bit wider than the line, so spots stay visible under it
        for r in range(self.rows):
            for c in range(self.cols):
                x, y = self.cell_center(c, r)
                pygame.draw.circle(self.screen, COLOR_SPOT, (int(x), int(y)), spot_r)

        remaining = sum(1 for a in self.arrows if not a.removed)
        title = self.font_big.render("GOGOBLAST", True, COLOR_TEXT)
        self.screen.blit(title, (MARGIN, 14))
        info = self.font_mid.render(
            f"Level {self.level}/{FINAL_LEVEL}   Score {self.score}   Remaining {remaining}",
            True, COLOR_SUBTEXT)
        self.screen.blit(info, (MARGIN, 54))
        self.draw_hearts()
        label = self.font_small.render("Select Level (L)", True, COLOR_TEXT)
        self.select_button = label.get_rect(center=(WINDOW_W // 2, 40)).inflate(24, 14)
        pygame.draw.rect(self.screen, COLOR_PANEL, self.select_button, border_radius=8)
        self.screen.blit(label, label.get_rect(center=self.select_button.center))

        for a in self.arrows:
            if a.removed:
                continue
            if a.removing:
                points = self._removal_points(a)
                if points:
                    self.draw_line(self.screen, COLOR_ARROW, points)
            else:
                points = [self.cell_center(c, r) for c, r in a.cells]
                if a.shake_t > 0:
                    offset = math.sin(a.shake_t * 60) * self.cell * 0.12 * (a.shake_t / 0.25)
                    perp = (-a.direction[1], a.direction[0])
                    points = [(x + perp[0] * offset, y + perp[1] * offset) for x, y in points]
                self.draw_arrow(self.screen, a, COLOR_ARROW, points)

        hint = self.font_small.render(
            "Click an arrow whose path out is clear (a wrong click costs a heart)  |  R: reshuffle  |  L: level  |  Esc: quit",
            True, COLOR_SUBTEXT)
        self.screen.blit(hint, (MARGIN, WINDOW_H - 28))

        if self.won:
            overlay = pygame.Surface((WINDOW_W, WINDOW_H), pygame.SRCALPHA)
            overlay.fill((10, 40, 25, int(min(200, self.cleared_overlay_t * 400))))
            self.screen.blit(overlay, (0, 0))
            msg = self.font_big.render("YOU WIN!", True, (255, 255, 255))
            sub = self.font_mid.render(
                f"All {FINAL_LEVEL} levels cleared. Final score {self.score}. "
                "Click or press SPACE to play again",
                True, (225, 240, 230))
            self.screen.blit(msg, msg.get_rect(center=(WINDOW_W // 2, WINDOW_H // 2 - 10)))
            self.screen.blit(sub, sub.get_rect(center=(WINDOW_W // 2, WINDOW_H // 2 + 30)))
        elif self.level_cleared:
            overlay = pygame.Surface((WINDOW_W, WINDOW_H), pygame.SRCALPHA)
            alpha = int(min(180, self.cleared_overlay_t * 400))
            overlay.fill((20, 22, 30, alpha))
            self.screen.blit(overlay, (0, 0))
            msg = self.font_big.render("LEVEL CLEAR!", True, (255, 255, 255))
            sub = self.font_mid.render("Click anywhere or press SPACE for next level",
                                        True, (230, 230, 230))
            self.screen.blit(msg, msg.get_rect(center=(WINDOW_W // 2, WINDOW_H // 2 - 10)))
            self.screen.blit(sub, sub.get_rect(center=(WINDOW_W // 2, WINDOW_H // 2 + 30)))

        if self.game_over:
            overlay = pygame.Surface((WINDOW_W, WINDOW_H), pygame.SRCALPHA)
            overlay.fill((40, 10, 20, int(min(190, self.over_t * 400))))
            self.screen.blit(overlay, (0, 0))
            msg = self.font_big.render("GAME OVER", True, (255, 255, 255))
            sub = self.font_mid.render(
                f"Out of hearts. Click anywhere or press SPACE to retry level {self.level}",
                True, (235, 225, 230))
            self.screen.blit(msg, msg.get_rect(center=(WINDOW_W // 2, WINDOW_H // 2 - 10)))
            self.screen.blit(sub, sub.get_rect(center=(WINDOW_W // 2, WINDOW_H // 2 + 30)))

        if self.selecting:
            self.draw_level_select()

        pygame.display.flip()

    def draw_level_select(self):
        overlay = pygame.Surface((WINDOW_W, WINDOW_H), pygame.SRCALPHA)
        overlay.fill((20, 22, 30, 200))
        self.screen.blit(overlay, (0, 0))
        buttons = self._level_buttons()
        msg = self.font_big.render("SELECT LEVEL", True, (255, 255, 255))
        self.screen.blit(msg, msg.get_rect(center=(WINDOW_W // 2, buttons[0][1].top - 50)))
        mouse = pygame.mouse.get_pos()
        for n, rect in buttons:
            current = n == self.level
            hover = rect.collidepoint(mouse)
            color = COLOR_SPOT if current else (255, 255, 255) if hover else COLOR_PANEL
            pygame.draw.rect(self.screen, color, rect, border_radius=10)
            num = self.font_big.render(str(n), True, COLOR_TEXT)
            self.screen.blit(num, num.get_rect(center=rect.center))
        sub = self.font_mid.render("Click a level to play it  |  L or Esc: back",
                                   True, (230, 230, 230))
        self.screen.blit(sub, sub.get_rect(center=(WINDOW_W // 2, buttons[-1][1].bottom + 40)))

    def draw_heart(self, cx, cy, size, color):
        r = size / 4
        pygame.draw.circle(self.screen, color, (int(cx - r), int(cy - r / 2)), int(r) + 1)
        pygame.draw.circle(self.screen, color, (int(cx + r), int(cy - r / 2)), int(r) + 1)
        pygame.draw.polygon(self.screen, color, [
            (cx - 2 * r - 1, cy - r / 4), (cx + 2 * r + 1, cy - r / 4), (cx, cy + 2 * r)])

    def draw_hearts(self):
        size, gap = 28, 10
        x0 = WINDOW_W - MARGIN - MAX_HEARTS * (size + gap) + gap + size / 2
        for i in range(MAX_HEARTS):
            alive = i < self.hearts
            color = COLOR_HEART if alive else COLOR_HEART_LOST
            s = size
            # the heart that was just lost pops briefly
            if i == self.hearts and self.heart_flash_t > 0:
                s = size * (1 + 0.6 * self.heart_flash_t)
                color = COLOR_HEART
            self.draw_heart(x0 + i * (size + gap), 44, s, color)

    # -- main loop ------------------------------------------------------
    def run(self):
        while True:
            dt = self.clock.tick(FPS) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    pygame.quit()
                    sys.exit()
                elif event.type == pygame.KEYDOWN and self.selecting:
                    if event.key in (pygame.K_ESCAPE, pygame.K_l):
                        self.selecting = False
                elif event.type == pygame.MOUSEBUTTONDOWN and self.selecting:
                    if event.button == 1:
                        self.handle_select_click(event.pos)
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_l:
                        self.selecting = True
                    elif event.key == pygame.K_ESCAPE:
                        pygame.quit()
                        sys.exit()
                    elif event.key == pygame.K_r:
                        self.reshuffle()
                    elif event.key == pygame.K_SPACE:
                        if self.game_over:
                            self.retry()
                        else:
                            self.next_level()
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self.select_button.collidepoint(event.pos):
                        self.selecting = True
                    elif self.game_over:
                        self.retry()
                    elif self.level_cleared:
                        self.next_level()
                    else:
                        self.handle_click(event.pos)

            self.update(dt)
            self.draw()


def main():
    Game().run()


if __name__ == "__main__":
    main()
