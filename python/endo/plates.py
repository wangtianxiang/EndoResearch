"""Culture plate positions are zero-based, row-major across all plates."""

SHAPES = {6: (2, 3), 12: (3, 4), 24: (4, 6), 48: (6, 8), 96: (8, 12)}


def aliquots(design, roster):
    return [(sample["id"], repeat) for sample in roster["samples"]
            for repeat in range(1, int(design["repeats"]) + 1)]


def arrange(design, roster, mode="balanced", previous=None):
    if roster["errors"] or mode not in ("balanced", "sequential"):
        raise ValueError
    size = int(design["plate"])
    count = roster["plates"]
    rows, cols = SHAPES[size]
    wells = [None] * (size * count)
    locked = [] if not previous else previous["locked"]
    fixed = set()
    for index in locked:
        wells[index] = previous["wells"][index]
        if wells[index] is not None:
            fixed.add(tuple(wells[index]))
    # Round-robin over plates spreads each contiguous group across plates.
    order = range(len(wells))
    if mode == "balanced":
        order = (plate * size + offset for offset in range(size) for plate in range(count))
    set_locked = set(locked)
    available = (index for index in order if index not in set_locked)
    for item in aliquots(design, roster):
        if item not in fixed:
            wells[next(available)] = list(item)
    return dict(rows=rows, cols=cols, mode=mode, wells=wells, locked=locked)


def restore(design, roster, saved):
    if roster["errors"]:
        return None
    if saved is None:
        return arrange(design, roster)
    if not isinstance(saved, dict) or not isinstance(saved.get("wells"), list):
        raise ValueError
    size = int(design["plate"])
    wells = saved["wells"]
    locked = saved["locked"]
    if (not isinstance(locked, list) or any(type(i) is not int or not 0 <= i < len(wells)
                                           for i in locked) or len(set(locked)) != len(locked)):
        raise ValueError
    if ((saved["rows"], saved["cols"]) != SHAPES[size] or
            len(wells) != roster["plates"] * size or
            sorted(tuple(w) for w in wells if w is not None) != sorted(aliquots(design, roster))):
        return None
    return saved


def change(current, request):
    layout = current["layout"]
    op = request["op"]
    if op == "plate.arrange":
        if layout is None and request.get("reset") is not True:
            raise ValueError
        return arrange(current["design"], current["roster"], request["mode"], layout)
    if layout is None:
        raise ValueError
    wells = layout["wells"]
    locked = layout["locked"]

    def position(field):
        value = request[field]
        if type(value) is not int or not 0 <= value < len(wells):
            raise ValueError
        return value

    source = position("source")
    if op == "plate.lock":
        if source in locked:
            locked.remove(source)
        else:
            locked.append(source)
    elif op == "plate.swap":
        target = position("target")
        if source == target or source in locked or target in locked:
            raise ValueError
        wells[source], wells[target] = wells[target], wells[source]
    else:
        raise ValueError
    return layout
