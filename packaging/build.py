"""Build the standalone program, test it and zip it: python packaging/build.py

Run it with the Python whose packages come from packaging/overlay.txt. Everything lands in dist/.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = ROOT / "dist"
NAME = "Bubble Theory"
TOOLS = {"pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile", "pywin32-ctypes", "setuptools", "pip",
         "macholib", "packaging"}
PRIVATE = ("ranges.json", "players", "report.html")           # must never end up in a public download


def licences(folder):
    """Every bundled package's licence, as their terms ask. Returns packages that ship no licence file."""
    without = []
    for d in metadata.distributions():
        name = d.metadata["Name"]
        if name.lower() in TOOLS:
            continue
        found = [f for f in d.files or [] if re.search(r"licen[cs]e|copying|notice", f.name, re.I)
                 and f.suffix.lower() not in (".py", ".pyc") and f.locate().is_file()]
        for f in found:
            target = folder / f"{name} {d.version}" / "_".join(f.parts[-2:])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f.locate(), target)
        if not found:
            without.append(name)
            stated = d.metadata["License-Expression"] or d.metadata["License"] or ", ".join(
                c for c in d.metadata.get_all("Classifier") or [] if c.startswith("License")) or "see its website"
            (folder / f"{name} {d.version}.txt").write_text(
                f"{name} {d.version}\nLicence: {stated}\nhttps://pypi.org/project/{name}/{d.version}/\n", encoding="utf-8")
    for base in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))):
        for f in ("LICENSE.txt", "LICENSE"):
            if (base / f).is_file():
                shutil.copyfile(base / f, folder / "Python.txt")
    return without


def main():
    name = NAME
    version = re.search(r'^VERSION = "([\d.]+)"', (ROOT / "version.py").read_text(encoding="utf-8"), re.M)[1]
    env = dict(os.environ, PROGRAM_NAME=name, PROGRAM_VERSION=version)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                    "--distpath", str(DIST), "--workpath", str(ROOT / "build"), str(HERE / "program.spec")],
                   check=True, env=env)
    folder = DIST / name
    shutil.copyfile(HERE / "overlay read me.txt", folder / "Read Me.txt")
    (folder / "licences").mkdir()
    shutil.copyfile(HERE / "third party.txt", folder / "licences" / "About.txt")
    for text in ("LGPL-3.0.txt", "GPL-3.0.txt"):                # the first adds to the second
        shutil.copyfile(HERE / text, folder / "licences" / text)
    print("No licence file inside:", licences(folder / "licences") or "none")

    leaked = [p for p in folder.rglob("*") if p.name in PRIVATE or p.suffix == ".slp"]
    if leaked:
        raise SystemExit(f"Private files in the build: {leaked}")
    out = DIST / "overlay-test.txt"
    exe = folder / (name + (".exe" if sys.platform == "win32" else ""))
    code = subprocess.run([exe, "--self-test", out], timeout=180).returncode
    result = out.read_text(encoding="utf-8").strip() if out.exists() else "no result"
    print(f"Self-test: {result} (exit code {code})")
    if code or not out.exists():
        raise SystemExit("The packaged program failed its own test.")

    zipped = Path(shutil.make_archive(str(DIST / f"{name.replace(' ', '-')}-v{version}-windows"), "zip", DIST, name))
    digest = hashlib.sha256(zipped.read_bytes()).hexdigest()
    (DIST / "overlay-sha256.txt").write_text(f"{digest}  {zipped.name}\n", encoding="utf-8")
    print(f"{zipped.name}: {zipped.stat().st_size / 1e6:.0f} MB zipped, "
          f"{sum(f.stat().st_size for f in folder.rglob('*') if f.is_file()) / 1e6:.0f} MB unpacked, {digest}")


if __name__ == "__main__":
    main()
