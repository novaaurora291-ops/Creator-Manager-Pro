# ported from clipro ec6107c core/drag_files.py (Qt-free drag-out rules, unchanged logic)
"""[DRAG DROP 2026-12-12] Qt-free rules for dragging finished videos out of Clipro.

The Activities Table and Download History let the user drag a finished video row onto
Windows Explorer, a browser upload area (Facebook, ...) or any app that takes files.
This module holds the parts that need no display, so they are unit-tested on Linux:

* ``drag_targets``   which rows a drag carries (the pressed row alone, or every ticked row
                     when the pressed row is one of the ticked rows)
* ``starts_drag``    whether a press may turn into a file drag at all (so drag-selecting
                     rows keeps working)
* ``file_problem``   why a path can not be dragged ('' = it can)
* ``split_files``    good files vs. skipped rows, in order, without duplicates
* ``card_lines``     the two text lines of the drag card ("1 video" / "MP4 · 16.4 MB")
* ``skip_message``   the toast text for skipped rows

Nothing here moves, renames or deletes a file: a drag only ever offers a COPY.
"""
from __future__ import annotations

import os

# files that are still being written by yt-dlp / ffmpeg (never offered to a drop target)
PARTIAL_SUFFIXES = ('.part', '.ytdl', '.tmp', '.temp', '.crdownload', '.download')
PARTIAL_MARKERS = ('.part-frag', '.temp.')

MISSING, NOT_DONE, PARTIAL, EMPTY = 'missing', 'not_done', 'partial', 'empty'


def drag_targets(pressed, ticked) -> list:
    """Rows (or record ids) one drag carries.

    A pressed row that is ticked carries every ticked row (bulk, in the given order); any
    other pressed row carries only itself (single, no tick needed). ``pressed`` None -> []."""
    if pressed is None:
        return []
    ticked = list(dict.fromkeys(ticked or ()))
    if pressed in ticked:
        return ticked
    return [pressed]


def starts_drag(on_check_col: bool, on_title: bool, highlighted: bool, ticked: bool,
                modifiers_held: bool = False) -> bool:
    """May a left press here become a file drag once it moves past startDragDistance?

    * never on the checkbox column (its own click / drag-tick handling stays) and never
      with Ctrl / Shift held (those are selection gestures);
    * always on the Title cell (the video's name / thumbnail is the grab handle);
    * on any other cell only when the row is already highlighted or ticked, so a drag that
      starts on an unselected row outside the Title still drag-selects rows as before."""
    if on_check_col or modifiers_held:
        return False
    return bool(on_title or highlighted or ticked)


def file_problem(path: str, done: bool = True) -> str:
    """'' when *path* is a finished file that may be dragged, else the reason."""
    if not done:
        return NOT_DONE
    try:
        if not path or not os.path.isfile(path):
            return MISSING
        low = os.path.basename(path).lower()
        if low.endswith(PARTIAL_SUFFIXES) or any(m in low for m in PARTIAL_MARKERS):
            return PARTIAL
        if os.path.exists(path + '.part') or os.path.exists(path + '.ytdl'):
            return PARTIAL
        if os.path.getsize(path) <= 0:
            return EMPTY
    except (OSError, ValueError):
        return MISSING
    return ''


def split_files(items) -> tuple:
    """items: iterable of dicts {'path', 'done'(bool), ...}.
    -> (ok, skipped): ok = the dicts whose file may be dragged (each path once, in order,
    with 'path' normalised and 'bytes' set); skipped = [(item, reason)]."""
    ok, skipped, seen = [], [], set()
    for it in items or ():
        path = str(it.get('path') or '')
        why = file_problem(path, bool(it.get('done', True)))
        if why:
            skipped.append((it, why))
            continue
        norm = os.path.normcase(os.path.normpath(os.path.abspath(path)))
        if norm in seen:
            continue
        seen.add(norm)
        good = dict(it)
        good['path'] = os.path.normpath(os.path.abspath(path))
        try:
            good['bytes'] = os.path.getsize(path)
        except OSError:
            good['bytes'] = 0
        ok.append(good)
    return ok, skipped


def fmt_size(n_bytes) -> str:
    """bytes -> '16.4 MB' (same steps as the Activities Size column)."""
    try:
        n = float(n_bytes)
    except (TypeError, ValueError):
        return ''
    if n < 1024 * 1024:
        return f'{max(n, 0) / 1024:.0f} KB'
    mb = n / 1048576
    if mb >= 1024:
        return f'{mb / 1024:.1f} GB'
    if mb >= 100:
        return f'{mb:.0f} MB'
    return f'{mb:.1f} MB'


def ext_label(paths) -> str:
    """'MP4' for one kind of file, 'MP4 / WEBM' for two, 'FILES' for more."""
    exts = list(dict.fromkeys((os.path.splitext(str(p))[1].lstrip('.').upper() or 'FILE') for p in paths))
    if not exts:
        return ''
    if len(exts) <= 2:
        return ' / '.join(exts)
    return 'FILES'


def card_lines(files) -> tuple:
    """files: the ok list of split_files. -> ('1 video', 'MP4 · 16.4 MB')."""
    n = len(files)
    total = sum(int(f.get('bytes') or 0) for f in files)
    head = f'{n} video' if n == 1 else f'{n} videos'
    return head, f'{ext_label([f["path"] for f in files])} \u00b7 {fmt_size(total)}'


def skip_message(n_ok: int, skipped) -> tuple:
    """Toast (title, text) for rows that were left out; ('', '') when none were."""
    n = len(skipped or ())
    if not n:
        return '', ''
    reasons = {why for _it, why in skipped}
    if reasons <= {NOT_DONE}:
        why = 'not finished downloading'
    elif reasons <= {MISSING}:
        why = 'file missing on disk'
    else:
        why = 'file missing or not finished'
    if not n_ok:
        if n == 1:
            return 'Nothing to Drag', f'This video can not be dragged ({why}).'
        return 'Nothing to Drag', f'None of the {n} ticked videos can be dragged ({why}).'
    return ('Some Videos Skipped',
            f'{n} video{"s" if n != 1 else ""} left out ({why}). '
            f'Dragging {n_ok} video{"s" if n_ok != 1 else ""}.')
