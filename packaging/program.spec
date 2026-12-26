# PyInstaller recipe. Run through build.py, which sets the name and version.
import os
import sys

from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.dirname(SPECPATH)
NAME = os.environ["PROGRAM_NAME"]
VERSION = os.environ["PROGRAM_VERSION"]
ICON = os.path.join(SPECPATH, "overlay.ico")

datas = [(os.path.join(SPECPATH, "overlay.png"), "packaging")] + collect_data_files("melee")
# The .py files are read to tell when saved results are out of date.
datas += [(os.path.join(ROOT, f), ".") for f in ("data.json", "events.py", "replay.py")]

unused = ["tkinter", "pygame", "PIL.ImageMath", "PIL._imagingmath", "pytest", "setuptools", "pip"]
a = Analysis([os.path.join(ROOT, "overlay.py")], pathex=[ROOT], datas=datas, excludes=unused)
a.binaries = [b for b in a.binaries if "videoio_ffmpeg" not in b[0]]       # OpenCV's video support

version = None
if sys.platform == "win32":
    from PyInstaller.utils.win32 import versioninfo as v
    numbers = tuple((*map(int, VERSION.split(".")), 0, 0, 0)[:4])
    version = v.VSVersionInfo(
        ffi=v.FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[v.StringFileInfo([v.StringTable("040904B0", [
            v.StringStruct("FileDescription", NAME), v.StringStruct("ProductName", NAME),
            v.StringStruct("FileVersion", VERSION), v.StringStruct("ProductVersion", VERSION)])]),
            v.VarFileInfo([v.VarStruct("Translation", [1033, 1200])])])

# A folder rather than one file: it starts faster, and unpacks nothing into the temp folder.
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=NAME, console=False, icon=ICON, version=version, upx=False)
COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)
