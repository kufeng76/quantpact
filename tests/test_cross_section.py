import pytest
from quantpact.cross_section import split_turnover
from quantpact.turnover import turnover_pair


def rows(groups):
    left, right = {}, {}
    for (up, now), values in zip(((1, 1), (1, 0), (0, 1), (0, 0)), groups):
        for x in values:
            c = f"{len(left):06d}.SZ"
            left[c] = [10 + up, 10, 1000000]
            right[c] = [10 + now, 10, 1000000 + x * 100000]
    return left, right


def split(*groups):
    before, after = rows(groups)
    return split_turnover(before, after, turnover_pair(before, after))


def test_global_cut_only_once():
    s = split([9, 5], [-6, -4])
    assert s["net"] == 4
    m = s["cuts"]["main"]
    assert m["held"]["rest"]["net"] == 5 and m["lost"]["rest"]["net"] == -10
    assert m["held"]["head"]["n"] == 1 and m["lost"]["head"]["n"] == 0
    assert m["new"]["rest"]["n"] == 0 and m["new"]["rest"]["net"] == 0
    assert "000000" not in str(s)


def test_ties_mirror_and_members():
    for sign in (1, -1):
        s = split([sign * 5, -sign * 4], [sign * 5])
        assert s["cuts"]["main"]["held"]["head"]["net"] == sign * 5
        assert s["cuts"]["main"]["lost"]["head"]["n"] == 1
    assert not split([0, 0])["ready"]
    assert split([5] + [0] * 201)["cuts"]["double"]["held"]["head"]["n"] == 1
    before, after = rows([[9, 5], [-6, -4]])
    p = turnover_pair(before, after)
    a, b = list(before)[:2]
    p["changes"][a], p["changes"][b] = p["changes"][b], p["changes"][a]
    with pytest.raises(ValueError):
        split_turnover(before, after, p)
    del after[b]
    with pytest.raises(ValueError):
        split_turnover(before, after, p)
    with pytest.raises(ValueError):
        turnover_pair(list(before.items()) * 2, after)


def test_partition_contract():
    from copy import deepcopy
    from quantpact.cross_section import verify_cut

    before, after = rows([[9, 5], [-6, -4]])
    p = turnover_pair(before, after)
    s = split_turnover(before, after, p)
    valid = s["cuts"]["main"]
    for fault in ("missing", "swapped", "masked"):
        cells = deepcopy(valid)
        if fault == "missing":
            del cells["new"]
        elif fault == "swapped":
            cells["held"], cells["lost"] = cells["lost"], cells["held"]
        else:
            cells["new"]["head"]["n"] = None
        with pytest.raises(ValueError):
            verify_cut(cells, s["totals"], p, p["tails"][1])
    verify_cut(valid, s["totals"], p, p["tails"][1])


def test_bad_threshold():
    from quantpact.turnover import tail

    before, after = rows([[9, 5], [-6, -4]])
    p = turnover_pair(before, after)
    p["tails"][1:] = [tail([9, 5], 4, 2, 4, 14)] * 2
    with pytest.raises(ValueError):
        split_turnover(before, after, p)
