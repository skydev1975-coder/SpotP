"""
SpotP_Profile - where SpotP keeps everything it saves.

Your sign-ins, playlists, links, backups and logs live in Documents\\sky_Apps\\SpotP:
the same place for all Sky apps, a normal folder that every backup (File History, OneDrive,
an SSD copy) already includes. The folder is made the first time SpotP opens. Files from older
versions (kept next to the app) are copied over once. Export makes one .zip of the whole
profile; Import puts one back, keeping a copy of what was there first. Model: FolderLayout.
"""
import datetime
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

APP_NAME = "SpotP"
FROZEN = bool(getattr(sys, "frozen", False))                 # running as SpotP.exe
# App files (window, icon, template): inside the .exe, or next to the .py files
APP_DIR = getattr(sys, "_MEIPASS", None) if FROZEN else os.path.dirname(os.path.abspath(__file__))
# Where the app was started from: older versions kept their data here
START_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else APP_DIR

# Files and folders that make up a SpotP profile
DATA_FILES = ("SpotP_settings.json", ".spotify_token.json", "ytm_browser.json", "playlist_state.json",
              "ytm_state.json", "artist_cache.json", "ytm_cache.json", "spotify_pause.json")
DATA_DIRS = ("playlists", "covers", "backups")
SIGN_INS = DATA_FILES[:3]
KEEP_PREFIX = "_before_import_"                              # copies made by Import, so it can be undone


def documents_dir():
    """The user's own Documents folder (also when Windows moved it, e.g. into OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:   # CSIDL_PERSONAL
                return buf.value
        except Exception:
            pass
    else:
        try:                                                 # Linux: the system documents folder
            out = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=3)
            path = out.stdout.strip()
            if out.returncode == 0 and path and path != os.path.expanduser("~") and os.path.isdir(path):
                return path
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def sky_apps_dir():
    """Documents\\sky_Apps: where the Export, Import and Save windows open."""
    return os.path.dirname(DATA_DIR)


def _has_data(folder):
    if any(os.path.isfile(os.path.join(folder, f)) for f in DATA_FILES):
        return True
    return any(not p.endswith("_template.json") for p in glob.glob(os.path.join(folder, "playlists", "*.json")))


def _copy_profile(src, dst):
    """Copies SpotP's own files from src to dst (nothing else). Returns how many files."""
    n = 0
    for f in DATA_FILES + ("SpotP_jobs.log",):
        a = os.path.join(src, f)
        if os.path.isfile(a):
            shutil.copy2(a, os.path.join(dst, f))
            n += 1
    for sub in DATA_DIRS:
        for root, _dirs, files in os.walk(os.path.join(src, sub)):
            for name in files:
                if sub == "playlists" and name == "_template.json":
                    continue
                a = os.path.join(root, name)
                b = os.path.join(dst, os.path.relpath(a, src))
                os.makedirs(os.path.dirname(b), exist_ok=True)
                shutil.copy2(a, b)
                n += 1
    return n


def _profile_dir():
    """Makes Documents\\sky_Apps\\SpotP and copies older data over once. Falls back to the app folder."""
    forced = os.environ.get("SPOTP_DATA_DIR")                # tests only
    if forced:
        for sub in ("playlists", "backups"):
            os.makedirs(os.path.join(forced, sub), exist_ok=True)
        return forced
    try:
        new = os.path.join(documents_dir(), "sky_Apps", APP_NAME)
        os.makedirs(new, exist_ok=True)
        if not _has_data(new):
            for old in (START_DIR, APP_DIR):                 # older versions kept data next to the app
                if os.path.isdir(old) and os.path.normcase(old) != os.path.normcase(new) and _has_data(old):
                    _copy_profile(old, new)
                    break
        for sub in ("playlists", "backups"):
            os.makedirs(os.path.join(new, sub), exist_ok=True)
        return new
    except OSError:
        return START_DIR


DATA_DIR = _profile_dir()


def data(*parts):
    """A path inside the profile folder."""
    return os.path.join(DATA_DIR, *parts)


def export_zip(path):
    """Saves the whole profile (sign-ins included) as one .zip. Returns how many files."""
    files = []
    for root, dirs, names in os.walk(DATA_DIR):
        dirs[:] = [d for d in dirs if not d.startswith(KEEP_PREFIX)]
        for name in names:
            if name == "app_instance.json":
                continue
            files.append(os.path.join(root, name))
    if not files:
        raise ValueError("Nothing to export yet: make a playlist or sign in first.")
    tmp = path + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, os.path.relpath(f, DATA_DIR))
    os.replace(tmp, path)
    return len(files)


def import_zip(path):
    """Puts a profile .zip back. What was there first is kept in a _before_import_ folder. Returns files."""
    if not os.path.isfile(path):
        raise ValueError("That file was not found.")
    with tempfile.TemporaryDirectory(prefix="SpotP_import_") as tmp:
        try:
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():                    # nothing may land outside the folder
                    target = os.path.abspath(os.path.join(tmp, info.filename))
                    if not target.startswith(os.path.abspath(tmp) + os.sep):
                        raise ValueError("That .zip has files with odd paths, so it wasn't used.")
                z.extractall(tmp)
        except zipfile.BadZipFile:
            raise ValueError("That isn't a .zip file.")
        src = tmp
        if not _has_data(src):                              # zipped one folder deeper?
            inner = [d for d in glob.glob(os.path.join(tmp, "*")) if os.path.isdir(d) and _has_data(d)]
            if not inner:
                raise ValueError("No SpotP files found in that .zip.")
            src = inner[0]
        keep = data(KEEP_PREFIX + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        os.makedirs(keep, exist_ok=True)
        _copy_profile(DATA_DIR, keep)
        return _copy_profile(src, DATA_DIR)
