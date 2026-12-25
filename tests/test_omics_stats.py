import json
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from python.endo import omics_stats

OPTIONS = dict(control="A", case="B", kind="expression", scale="linear", fdr=.05, fold=2)


def matrix(values, groups="AAABBB"):
    return dict(features=[f"F{i}" for i in range(len(values))],
                samples=[f"S{i}" for i in range(len(groups))], groups=list(groups), values=values)


def test_effects_intervals_welch_bh_and_reversal():
    data = matrix([[9, 10, 11, 19, 20, 21], [1, 2, 3, 3, 4, 5], [1, 2, 3, 2, 3, 1],
                   [1, 1, 1, 2, 2, 2]])
    original = deepcopy(data)
    result = omics_stats.analyze(data, OPTIONS)
    assert data == original
    first, second, third, constant = result["rows"]
    assert first["fc"] == 2 and first["log2fc"] == 1 and first["significant"]
    assert third["fc"] == 1 and third["p"] == third["fdr"] == 1
    assert constant["p"] is None and constant["fdr"] is None and constant["flags"]
    assert result["tested"] == 3
    assert first["fdr"] == pytest.approx(first["p"] * 3)
    assert second["p"] == pytest.approx(.07048399691)
    assert second["fdr"] == pytest.approx(second["p"] * 3 / 2)
    reversed_row = omics_stats.analyze(data, dict(OPTIONS, case="A", control="B"))["rows"][0]
    assert reversed_row["fc"] == .5 and reversed_row["log2fc"] == -1 and reversed_row["significant"]
    assert reversed_row["difference"] == -10
    assert reversed_row["low"] == pytest.approx(-first["high"])
    assert reversed_row["fdr"] == pytest.approx(first["fdr"])


def test_unbalanced_observations_qc_blank_and_missing():
    data = matrix([[1, None, 4, 7, 8, 19, 4, 6, 2, 4], [1, None, None, 0, 0, 0, 0, 0, None, None],
                   [0, 0, 0, 0, 1, 2, 1, None, 0, 0]], "AAABBBQQXX")
    report = omics_stats.analyze(data, dict(OPTIONS, kind="metabolite", qc="Q", blank="X"))
    row, sparse, zero = report["rows"]
    expected = stats.ttest_ind([7, 8, 19], [1, 4], equal_var=False)
    assert row["p"] == pytest.approx(expected.pvalue)
    assert (row["low"], row["high"]) == pytest.approx(expected.confidence_interval())
    assert row["n_case"] == 3 and row["n_control"] == 2 and row["missing"] == 1
    assert row["qc_cv"] == pytest.approx(20 * 2 ** .5)
    assert row["blank_mean"] == 3 and row["n_blank"] == 2
    assert report["samples"][1]["missing"] == 2
    assert sparse["fc"] == 0 and sparse["log2fc"] is None and sparse["p"] is None
    assert sparse["qc_cv"] is None and sparse["blank_mean"] is None
    assert zero["fc"] is None and zero["p"] is not None and not zero["significant"]
    assert report["tested"] == 2 and zero["flags"]
    assert report["warnings"] and not report["pca"]["scores"]
    json.dumps(report, allow_nan=False)


def test_log2_scale_keeps_zero_and_backtransforms_qc():
    data = matrix([[-1, 0, 1, 0, 1, 2, 0, 1, -1, 0]], "AAABBBQQXX")
    row = omics_stats.analyze(data, dict(OPTIONS, scale="log2", qc="Q", blank="X"))["rows"][0]
    assert row["fc"] == 2 and row["log2fc"] == row["difference"] == 1
    assert row["qc_cv"] == pytest.approx(100 * .5 ** .5 / 1.5)
    assert row["blank_mean"] == .75


def test_pca_and_heatmap_use_complete_nonblank_features_including_qc():
    data = matrix([[1, 2, 3, 4, 5, 6, None], [4, 1, 5, 1, 5, 0, 5000],
                   [None, 1, 2, 3, 4, 5, 6], [2] * 7], "AABBQQX")
    result = omics_stats.analyze(data, dict(OPTIONS, qc="Q", blank="X"))
    heat, pca = result["heatmap"], result["pca"]
    assert heat["features"] == ["F1", "F0"] and heat["samples"] == data["samples"][:-1]
    z = np.asarray(heat["values"])
    np.testing.assert_allclose(z.mean(axis=1), 0, atol=1e-12)
    np.testing.assert_allclose(z.std(axis=1, ddof=1), 1)
    assert pca["features"] == 2 and len(pca["scores"]) == 6
    assert pca["scores"][-1]["group"] == "Q"
    assert sum(pca["explained"]) == pytest.approx(1)
    scores = np.array([[r["pc1"], r["pc2"]] for r in pca["scores"]])
    np.testing.assert_allclose(scores @ scores.T, z.T @ z, atol=1e-12)
    np.testing.assert_allclose(scores.var(axis=0, ddof=1) / 2, pca["explained"])


def test_empty_and_rank_deficient_pca_and_heatmap_cap():
    data = matrix([[None] * 6, [1] * 6])
    result = omics_stats.analyze(data, OPTIONS)
    assert result["tested"] == 0 and not result["heatmap"]["values"]
    assert not result["pca"]["scores"] and result["warnings"]
    data = matrix([[i * (j + 1) for j in range(6)] for i in range(1, 33)])
    result = omics_stats.analyze(data, OPTIONS)
    assert len(result["heatmap"]["values"]) == 30
    assert result["heatmap"]["features"][0] == "F31"
    assert not result["pca"]["scores"]


@pytest.mark.parametrize("bad", [dict(control="B"), dict(qc="A"), dict(blank="Z"), dict(fdr=0),
                                 dict(fdr=True), dict(fold=float("inf")), dict(fold=.5),
                                 dict(scale="counts"), dict(kind="raw")])
def test_invalid_designs(bad):
    with pytest.raises(ValueError):
        omics_stats.analyze(matrix([[1] * 6]), dict(OPTIONS, **bad))


@pytest.mark.parametrize("value", [-1, True, "2", float("nan"), float("inf")])
def test_invalid_values(value):
    data = matrix([[1] * 6])
    data["values"][0][0] = value
    with pytest.raises(ValueError):
        omics_stats.analyze(data, OPTIONS)


def test_duplicate_sample_identity():
    data = matrix([[1] * 6])
    data["samples"][1] = data["samples"][0]
    with pytest.raises(ValueError):
        omics_stats.analyze(data, OPTIONS)


def test_exported_script_runs_standalone_and_does_not_overwrite(tmp_path):
    data = matrix([[1, 2, 3, 4, 5, 6]])
    script = tmp_path / "analyze.py"
    shutil.copyfile(Path(omics_stats.__file__), script)
    (tmp_path / "analysis-input.json").write_text(json.dumps(dict(matrix=data, options=OPTIONS)), encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(script)], check=True, timeout=60)
    output = tmp_path / "analysis-recomputed.json"
    assert json.loads(output.read_text(encoding="utf-8")) == omics_stats.analyze(data, OPTIONS)
    output.write_text("existing", encoding="utf-8")
    retry = subprocess.run([sys.executable, "-I", str(script)], capture_output=True, timeout=60)
    assert retry.returncode and output.read_text(encoding="utf-8") == "existing"
