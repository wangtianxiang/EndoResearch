from math import sqrt

import pytest

from python.endo.analysis import normalize, qc
from python.endo.inference import compare

CSV = """sample,group,gene,ct1,ct2
V1,V,36B4,15,15
V1,V,T,24,24
V2,V,36B4,15,15
V2,V,T,26,26
L1,L,36B4,16,16
L1,L,T,24,24
L2,L,36B4,16,16
L2,L,T,25.6,26.4"""
OPTIONS = dict(target="T", control="V", reference="36B4", reviewed=True, calibrated=False,
               reason="Reviewed range", exclude=[])


def dataset():
    from base64 import b64encode
    from python.endo.preview import read
    return read(dict(format="csv", content=b64encode(CSV.encode()).decode()), {}, "96")


def test_reference_values_and_boundaries():
    data = dataset()
    checks = qc(data)["checks"]
    assert [c["sample"] for c in checks if c["flags"]] == ["L2"]
    rows = data["rows"]
    result = normalize(rows, OPTIONS)
    assert result["baseline"] == 10
    assert [p["delta"] for p in result["points"]] == [9, 11, 8, 10]
    assert [p["expression"] for p in result["points"]] == [2, .5, 4, 1]
    for group, expected, sem in zip(result["summary"], [1.25, 2.5], [.75, 1.5]):
        assert group["mean"] == expected and group["n"] == 2
        assert group["sd"] == pytest.approx(sem * sqrt(2))
        assert group["sem"] == pytest.approx(sem)
    rows[-2]["ct"], rows[-1]["ct"] = "25.75", "26.25"
    assert not any(c["flags"] for c in qc(data)["checks"])
    rows[0]["issues"] = ["未扩增"]
    missing = normalize(rows[2:], OPTIONS)
    assert missing["incomplete"] == ["V1"] and missing["summary"][0]["sem"] is None
    assert "error" in compare(dict(missing, options=OPTIONS, run_id="test"), "welch")
    rows[-1]["plate"] = "2"
    assert normalize(rows, OPTIONS)["error"] == "QC_REQUIRED"
    assert normalize(rows, dict(OPTIONS, calibrated=True))["skipped"] == ["2:ct1"]


def test_tests_on_independent_units():
    def run(*arrays):
        return dict(options=OPTIONS, run_id="test", points=[
            dict(group=g, delta=v, pair="", batch="") for g, a in zip("VLM", arrays) for v in a])
    case = run([1, 2, 3], [3, 4, 5])
    # Equal sample variances, t=sqrt(6), df=4.
    assert compare(case, "welch")["comparisons"][0]["p"] == pytest.approx(.07048399691)
    assert "error" in compare(case, "paired")
    for i, p in enumerate(case["points"]):
        p["pair"] = str(i % 3)
    case["points"][-1]["delta"] = 6
    assert compare(case, "paired")["comparisons"][0]["effect"] == pytest.approx(7/3)
    assert "error" in compare(case, "welch")
    multi = compare(run([1, 2, 3], [2, 3, 4], [4, 5, 6]), "dunnett")
    assert multi["anova_p"] == pytest.approx(.027)
    assert len(multi["comparisons"]) == 2
