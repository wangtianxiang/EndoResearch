import pytest

from ci.desktop import installer


def test_select_only_nsis(tmp_path):
    target = tmp_path / "EndoResearch-setup.exe"
    target.write_bytes(b"MZ")
    (tmp_path / "uninstall.exe").touch()
    assert installer(tmp_path) == target


@pytest.mark.parametrize("sizes", [[], [0], [1, 2]])
def test_invalid_outputs(tmp_path, sizes):
    for i, size in enumerate(sizes):
        (tmp_path / f"{i}-setup.exe").write_bytes(bytes(size))
    with pytest.raises(RuntimeError):
        installer(tmp_path)
