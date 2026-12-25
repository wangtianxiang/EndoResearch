import base64
import json
import subprocess
import sys

import pytest

from python.endo.omics_plots import export, render


OPTIONS = dict(case="B", control="A", fold=2, fdr=.05, scale="linear",
               kind="metabolite", qc="", blank="")


def test_portable_replay(tmp_path):
    label = r"$\unknown$<>&"
    result = dict(
        samples=[dict(sample="A1", group="_A"), dict(sample="B1", group="B")],
        pca=dict(features=3, explained=[.7, .3], scores=[
            dict(sample="A1", group="_A", pc1=2, pc2=1),
            dict(sample="B1", group="B", pc1=-2, pc2=-1)]),
        rows=[dict(log2fc=-2, fdr=0, significant=True),
              dict(log2fc=2, fdr=.01, significant=True),
              dict(log2fc=.5, fdr=.8, significant=False),
              dict(log2fc=None, fdr=None, significant=False)],
        heatmap=dict(features=[label, "test"], samples=["A1", "B1"], values=[[-1, 1], [1, -1]]))
    target = tmp_path / "output"
    files = export(result, OPTIONS, target)
    assert len(files) == 12
    assert label not in (target / "replay.py").read_text(encoding="utf-8")
    assert json.loads((target / "figure-data.json").read_text(encoding="utf-8")) == result
    assert json.loads((target / "figure-spec.json").read_text(encoding="utf-8"))["options"] == OPTIONS
    subprocess.run([sys.executable, "-I", str(target / "replay.py")], cwd=tmp_path,
                   check=True, timeout=90)
    for name in ("pca", "volcano", "heatmap"):
        for ext, header in (("png", b"\x89PNG"), ("pdf", b"%PDF"), ("svg", b"<?xml")):
            file = f"{name}.{ext}"
            assert (target / file).read_bytes().startswith(header)
            replay = (target / "replay" / file).read_bytes()
            assert replay.startswith(header)
            if ext == "png":
                assert replay == (target / file).read_bytes()
    with pytest.raises(FileExistsError):
        export(result, OPTIONS, target)


def test_insufficient_data_previews():
    result = dict(pca=dict(features=0, scores=[], explained=[]), rows=[],
                  heatmap=dict(features=[], samples=[], values=[]))
    preview = render(result, OPTIONS)
    assert preview["spec"]["version"] == 1
    assert set(preview["images"]) == {"pca", "volcano", "heatmap"}
    for encoded in preview["images"].values():
        assert base64.b64decode(encoded, validate=True).startswith(b"\x89PNG")
