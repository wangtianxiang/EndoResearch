"""Build the x64 Windows package and stage only this run's installer."""
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "apps/desktop"
TARGET = "x86_64-pc-windows-msvc"


def installer(directory: Path) -> Path:
    files = list(directory.glob("*-setup.exe"))
    if len(files) != 1 or not files[0].is_file() or files[0].stat().st_size == 0:
        raise RuntimeError("Expected one non-empty NSIS installer")
    return files[0]


def build() -> None:
    if platform.system() != "Windows" or platform.machine().lower() != "amd64":
        raise SystemExit("Requires Windows x64")
    output = ROOT / "out/installers"
    bundles = APP / "src-tauri/target" / TARGET / "release/bundle/nsis"
    for directory in (output, bundles):
        if directory.exists() and any(directory.iterdir()):
            raise SystemExit(f"Move previous outputs before rebuilding: {directory}")

    subprocess.run(["pnpm.cmd", "check"], cwd=ROOT, check=True)
    engine = APP / "src-tauri/engine"
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir",
         "--name", "endo", "--paths", "python", "--distpath", str(engine),
         "--hidden-import", "matplotlib.backends.backend_svg",
         "--hidden-import", "matplotlib.backends.backend_pdf",
         "--collect-data", "docx", "--collect-data", "pptx", "--collect-data", "reportlab",
         "--collect-submodules", "fontTools.ttLib.tables",
         "--add-data", str(ROOT / "python/endo/omics_plots.py") + ":endo",
         "--add-data", str(ROOT / "python/endo/omics_stats.py") + ":endo",
         "--add-data", str(ROOT / "contracts") + ":contracts", "--copy-metadata", "mcp",
         "--workpath", "out/build", "--specpath", "out",
         "python/endo/cli.py"],
        cwd=ROOT,
        check=True,
    )
    cli = ROOT / "node_modules/.bin/tauri.cmd"
    subprocess.run(
        [str(cli), "build", "--target", TARGET, "--bundles", "nsis"],
        cwd=APP,
        check=True,
    )
    source = installer(bundles)
    output.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, output / source.name)


if __name__ == "__main__":
    build()
