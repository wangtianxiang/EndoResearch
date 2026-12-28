"""Culture plate positions are zero-based, row-major across all plates."""
from collections import defaultdict
from heapq import heapify, heappop, heappush
from random import Random

SHAPES = {6: (2, 3), 12: (3, 4), 24: (4, 6), 48: (6, 8), 96: (8, 12)}


def offsets(design):
    rows, cols = SHAPES[int(design["plate"])]
    margin = int(design.get("plan", {}).get("edge", False))
    return [r * cols + c for r in range(margin, rows - margin) for c in range(margin, cols - margin)]


def capacity(design):
    return len(offsets(design))


def _blocks(design, samples):
    repeats = {g["id"]: int(g.get("repeats") or design["repeats"]) for g in design["groups"]}
    return [(s["id"], repeats[s["group_id"]]) for s in samples]


def aliquots(design, roster):
    return [(key, i) for key, n in _blocks(design, roster["samples"]) for i in range(1, n + 1)]


def required_count(design, samples):
    """Reserve enough plates for complete blocks, even with heterogeneous repeats."""
    room = capacity(design)
    if not room:
        raise ValueError("预留外圈后没有可用孔，请换用更大的板型。")
    plan = design.get("plan", {})
    policy = plan.get("distribution", "normal")
    sizes = [n for _, n in _blocks(design, samples)]
    count = (sum(sizes) + room - 1) // room
    if policy == "separate":
        count = max(count, max(sizes, default=0))
    if policy == "together":
        if any(n > room for n in sizes):
            raise ValueError("单个样本的技术重复数超过每板可用孔数。")
        # First-fit decreasing must use the same rule as the unpinned layout.
        remaining = []
        for n in sorted(sizes, reverse=True):
            plate = next((p for p, free in enumerate(remaining) if free >= n), len(remaining))
            if plate == len(remaining):
                remaining.append(room)
            remaining[plate] -= n
        count = len(remaining)
    if (plan.get("edge") or policy != "normal") and count > 512:
        raise ValueError("启用边缘预留或重复分布时最多支持 512 块板，请分批设计。")
    return count


def _compatible(design, wells):
    size = int(design["plate"])
    usable = set(offsets(design))
    policy = design.get("plan", {}).get("distribution", "normal")
    by_sample = defaultdict(set)
    for i, item in enumerate(wells):
        if item is None:
            continue
        plate, slot = divmod(i, size)
        if slot not in usable:
            return False
        occupied = by_sample[item[0]]
        if policy == "separate" and plate in occupied:
            return False
        if policy == "together" and occupied and plate not in occupied:
            return False
        occupied.add(plate)
    return True


def _distributed(blocks, free, pinned, policy, mode, rng):
    """Assign missing repeats to plates. Fixed repeats constrain the available plates."""
    order = list(range(len(free)))
    if mode == "random":
        rng.shuffle(order)
        rng.shuffle(blocks)
    blocks.sort(key=lambda block: (not pinned[block[0]], -len(block[1])))
    allocated = [[] for _ in free]
    if policy == "together":
        remaining = [len(slots) for slots in free]
        for key, items in blocks:
            choices = pinned[key] or order
            p = next((p for p in choices if len(items) <= remaining[p]), None)
            if p is None:
                raise ValueError("锁孔后无法把同一样本的重复放在同一板。")
            allocated[p].append(items)
            remaining[p] -= len(items)
        if mode == "balanced":
            # Rotate equal-sized blocks across plates without changing the packing.
            pools = defaultdict(list)
            for _, items in reversed(blocks):
                if not pinned[items[0][0]]:
                    pools[len(items)].append(items)
            for idx in range(max(map(len, allocated), default=0)):
                for plate in allocated:
                    if idx < len(plate) and not pinned[plate[idx][0][0]]:
                        plate[idx] = pools[len(plate[idx])].pop()
        return [[item for block in plate for item in block] for plate in allocated]

    # Take the most available plates first. Defer reinsertion until a sample
    # has been placed, ensuring every one of its repeats uses a distinct plate.
    heap = [(-len(free[p]), rank, p) for rank, p in enumerate(order) if free[p]]
    heapify(heap)
    for key, items in blocks:
        held = []
        for item in items:
            while heap and heap[0][2] in pinned[key]:
                held.append(heappop(heap))
            if not heap:
                raise ValueError("锁孔后无法分散同一样本的重复。")
            room, rank, p = heappop(heap)
            allocated[p].append(item)
            if room < -1:
                held.append((room + 1, rank, p))
        for entry in held:
            heappush(heap, entry)
    return allocated


def arrange(design, roster, mode="balanced", previous=None):
    if roster["errors"] or mode not in ("balanced", "sequential", "random"):
        raise ValueError
    size = int(design["plate"])
    count = roster["plates"]
    rows, cols = SHAPES[size]
    wells = [None] * (size * count)
    locked = [] if not previous else list(previous["locked"])
    expected = aliquots(design, roster)
    fixed, blocked = set(), set(locked)
    pinned = defaultdict(set)
    usable = offsets(design)
    if locked and (previous["rows"], previous["cols"]) != (rows, cols):
        raise ValueError("锁孔与新板型冲突。")
    for index in locked:
        if type(index) is not int or not 0 <= index < len(wells) or index >= len(previous["wells"]):
            raise ValueError("锁定位置已超出新板型。")
        if index % size not in usable:
            raise ValueError("请先解锁外圈孔，再启用外圈预留。")
        item = wells[index] = previous["wells"][index]
        if item:
            fixed.add(tuple(item))
            pinned[item[0]].add(index // size)
    if not fixed.issubset(expected) or not _compatible(design, wells):
        raise ValueError("锁孔与样本或排板规则冲突。")
    plan = design.get("plan", {})
    policy = plan.get("distribution", "normal")
    rng = Random(plan.get("seed", 42))
    if policy == "normal":
        order = [p * size + offset for p in range(count) for offset in usable if p * size + offset not in blocked]
        if mode == "balanced":
            order.sort(key=lambda i: i % size)
        elif mode == "random":
            rng.shuffle(order)
        pending = [item for item in expected if item not in fixed]
        if len(pending) > len(order):
            raise ValueError("锁孔后位置不足。")
        for i, item in zip(order, pending):
            wells[i] = list(item)
    else:
        free = [[p * size + j for j in usable if p * size + j not in blocked] for p in range(count)]
        parts = defaultdict(list)
        for item in expected:
            if item not in fixed:
                parts[item[0]].append(item)
        assigned = _distributed(list(parts.items()), free, pinned, policy, mode, rng)
        for slots, items in zip(free, assigned, strict=True):
            if mode == "random" and policy == "separate":
                rng.shuffle(slots)
            for i, item in zip(slots, items):
                wells[i] = list(item)
    if sorted(tuple(w) for w in wells if w) != sorted(expected) or not _compatible(design, wells):
        raise ValueError("锁孔与重复分布规则冲突。")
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
    valid = set(offsets(design))
    if (any(i % size not in valid for i in locked) or
            (saved["rows"], saved["cols"]) != SHAPES[size] or
            len(wells) != roster["plates"] * size or
            sorted(tuple(w) for w in wells if w is not None) != sorted(aliquots(design, roster)) or
            not _compatible(design, wells)):
        return None
    return saved


def _batch(design, layout, batch):
    if not isinstance(batch, dict):
        raise ValueError
    action = batch.get("action")
    move = action in ("swap", "assign")
    if not move and action not in ("lock", "unlock"):
        raise ValueError
    fields = {"action", "sources", "targets"} if move else {"action", "sources"}
    if set(batch) != fields:
        raise ValueError
    wells = layout["wells"].copy()
    locked = set(layout["locked"])
    size = int(design["plate"])
    usable = set(offsets(design))
    for key in fields - {"action"}:
        indexes = batch[key]
        if (not isinstance(indexes, list) or not 1 <= len(indexes) <= len(wells)
                or any(type(i) is not int or not 0 <= i < len(wells) or i % size not in usable for i in indexes)
                or len(set(indexes)) != len(indexes)):
            raise ValueError("批量操作含重复、越界或预留孔。")
    sources = batch["sources"]
    if not move:
        if action == "lock":
            locked.update(sources)
        else:
            locked.difference_update(sources)
        return dict(layout, locked=sorted(locked))

    targets = batch["targets"]
    a, b = set(sources), set(targets)
    if len(sources) != len(targets) or locked & (a | b):
        raise ValueError("起点和目标必须等长且都未锁定。")
    if action == "swap" and a & b:
        raise ValueError("批量交换的起点和目标不得重叠。")
    if action == "assign" and any(wells[i] is None for i in sources):
        raise ValueError("只能从已分配样本的孔位发起分配。")
    # A simultaneous assignment may contain cycles. Use the original snapshot
    # for both the selected samples and the displaced target-only occupants.
    for s, t in zip(sources, targets, strict=True):
        wells[t] = layout["wells"][s]
    for s, t in zip((i for i in sources if i not in b), (i for i in targets if i not in a), strict=True):
        wells[s] = layout["wells"][t]
    if not _compatible(design, wells):
        raise ValueError("调整后违反技术重复的板间分布规则。")
    return dict(layout, wells=wells)


def change(current, request):
    layout = current["layout"]
    op = request["op"]
    if op == "plate.arrange":
        if layout is None and request.get("reset") is not True:
            raise ValueError
        return arrange(current["design"], current["roster"], request["mode"], layout)
    if layout is None:
        raise ValueError
    if op == "plate.batch":
        batch = request["batch"]
    elif op == "plate.swap":
        batch = dict(action="swap", sources=[request["source"]], targets=[request["target"]])
    elif op == "plate.lock":
        i = request["source"]
        batch = dict(action="unlock" if i in layout["locked"] else "lock", sources=[i])
    else:
        raise ValueError
    return _batch(current["design"], layout, batch)
