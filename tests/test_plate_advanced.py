from collections import defaultdict
from uuid import uuid4

import pytest

from python.endo import design, plates


def scenario(distribution="normal", edge=True, size="24"):
    experiment = str(uuid4())
    draft = design.defaults(experiment)
    draft.update(n="3", repeats="2", plate=size, plan=dict(distribution=distribution, edge=edge, seed=40))
    draft["groups"][0].update(n="1", repeats="", prefix="Ctrl")
    draft["groups"][1]["repeats"] = "3"
    return draft, design.generate(experiment, design.check_shape(draft))


def batch(draft, layout, action, sources, **params):
    return plates.change(dict(layout=layout, design=draft), dict(
        op="plate.batch", batch=dict(action=action, sources=sources, **params)))


@pytest.mark.parametrize("policy", ["normal", "together", "separate"])
def test_seeded_edge_aware_layout(policy):
    draft, roster = scenario(policy)
    assert not roster["errors"] and roster["wells"] == 23
    assert plates.capacity(draft) == 8
    assert roster["plates"] == 3 and roster["spare"] == 1
    first = plates.arrange(draft, roster, "random")
    assert first == plates.arrange(draft, roster, "random")
    draft["plan"]["seed"] += 1
    assert first != plates.arrange(draft, roster, "random")
    for mode in ["balanced", "sequential", "random"]:
        layout = plates.arrange(draft, roster, mode)
        assert plates.restore(draft, roster, layout) == layout
        occupied = defaultdict(list)
        for i, well in enumerate(layout["wells"]):
            if well:
                assert i % 24 in (7, 8, 9, 10, 13, 14, 15, 16)
                occupied[well[0]].append(i // 24)
        if policy == "separate":
            assert all(len(set(locations)) == len(locations) for locations in occupied.values())
        if policy == "together":
            assert all(len(set(locations)) == 1 for locations in occupied.values())
        with pytest.raises(ValueError):
            batch(draft, layout, "lock", [0])


def test_count_accounts_for_packing_and_unusable_boards():
    draft, roster = scenario("separate", False, "96")
    assert roster["plates"] == 3
    assert scenario("normal", True, "6")[1]["errors"]
    assert scenario("together", True, "12")[1]["errors"]
    draft, roster = scenario("together", False, "6")
    draft["groups"][1]["repeats"] = "4"
    # Three four-well blocks cannot share a plate with one another.
    assert plates.required_count(draft, roster["samples"][1:4]) == 3
    with pytest.raises(ValueError, match="512"):
        plates.required_count(draft, roster["samples"][1:4] * 172)


@pytest.mark.parametrize("policy", ["separate", "together"])
def test_pins_and_manual_moves_obey_policy(policy):
    draft, roster = scenario(policy, False, "96")
    if policy == "together":
        draft["plate"] = "12"
        roster = design.generate(str(uuid4()), draft)
    size = int(draft["plate"])
    layout = plates.arrange(draft, roster)
    fixed = batch(draft, layout, "lock", [0])
    randomized = plates.arrange(draft, roster, "random", fixed)
    assert randomized["wells"][0] == layout["wells"][0]
    other = next(i // size for i, w in enumerate(layout["wells"]) if i and w and w[0] == layout["wells"][0][0])
    board = other if policy == "separate" else 1
    target = next(i for i in range(board * size, (board + 1) * size)
                  if layout["wells"][i] is None or layout["wells"][i][0] != layout["wells"][0][0])
    with pytest.raises(ValueError, match="分布"):
        batch(draft, layout, "swap", [0], targets=[target])
    malformed = dict(layout, wells=layout["wells"].copy())
    malformed["wells"][0], malformed["wells"][target] = malformed["wells"][target], malformed["wells"][0]
    assert plates.restore(draft, roster, malformed) is None


def test_cross_plate_batch_permutation_and_locks():
    draft, roster = scenario(edge=False, size="12")
    layout = plates.arrange(draft, roster, "sequential")
    wells = layout["wells"]
    locked = batch(draft, layout, "lock", [23, 12])
    assert locked["locked"] == [12, 23]
    assert batch(draft, locked, "unlock", [12, 23]) == layout
    with pytest.raises(ValueError):
        batch(draft, locked, "swap", [0, 1], targets=[12, 23])
    swapped = batch(draft, layout, "swap", [0, 1], targets=[12, 23])
    assert swapped["wells"][:2] == [wells[12], None]
    assert swapped["wells"][12::11] == wells[:2]
    moved = batch(draft, layout, "assign", [0, 1, 2], targets=[1, 12, 23])
    assert moved["wells"][:3] == [wells[12], wells[0], None]
    assert moved["wells"][12::11] == wells[1:3]
    assert plates.restore(draft, roster, moved) == moved
    for action, sources, targets in [
        ("assign", [0, 1], [12]), ("assign", [23], [1]), ("swap", [0, 1], [1, 2]),
        ("swap", [0], [True]), ("swap", [0], [24]), ("swap", [0, 0], [1, 2]),
    ]:
        with pytest.raises(ValueError):
            batch(draft, layout, action, sources, targets=targets)
    assert layout == plates.arrange(draft, roster, "sequential")
