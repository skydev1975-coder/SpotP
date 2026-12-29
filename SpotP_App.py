# ==============================================================================
# SpotP_App - the click-button SpotP app (window + tray icon)
#
# Start it with Start_SpotP.bat (installs what's needed the first time), or:
#     python SpotP_App.py
#
# How it works (all on your own PC):
#   - a small web server on 127.0.0.1 (only reachable from this PC, protected by a
#     random key made at every start) shows the app page in ui/index.html
#   - the window is Microsoft Edge (or Chrome) in "app mode": no address bar, no tabs
#   - the tray icon (bottom-right, next to the clock) keeps SpotP running when the
#     window is closed; right-click it for the menu
#   - the work is done by the same tested scripts: SpotP.py, SpotP_Backup.py, SpotP_YTM.py
# ==============================================================================

import glob
import http.server
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser

import requests

import SpotP
import SpotP_Backup
import SpotP_Check
import SpotP_YTM
import SpotP_Profile

APP_VERSION = "1.6.0"
HERE = SpotP.HERE                                            # the app's own files (window, icon)
FROZEN, START_DIR = SpotP_Profile.FROZEN, SpotP_Profile.START_DIR
UI_DIR = os.path.join(HERE, "ui")
INSTANCE_FILE = os.path.join(SpotP.DATA, "app_instance.json")     # lets a second start just reopen the window
ICON_PNG = os.path.join(UI_DIR, "icon.png")
IS_WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0                 # CREATE_NO_WINDOW for helper programs


# ------------------------------------------------------------ plain words ---
def friendly(err):
    """Turn an error into {message, tip} a normal person can act on."""
    text = str(err) or err.__class__.__name__
    low = text.lower()
    tips = [
        ("client id", "Open Setup and paste the Client ID from your Spotify app."),
        ("not signed in to spotify", "Click 'Sign in with Spotify' in Setup."),
        ("needs new spotify permissions", "Click 'Sign in with Spotify' in Setup to approve them."),
        ("sign-in expired", "Click 'Sign in with Spotify' in Setup."),
        ("403", "Spotify refused. The Spotify account that made the app needs Premium. "
                "Settings > Check connection shows what works."),
        ("not signed in to youtube music", "Open the YouTube Music page and do the sign-in steps."),
        ("refused the sign-in", "Your YouTube Music sign-in expired. Do the sign-in steps again."),
        ("headers didn't work", "Copy the text again from a 'browse' request. Pause uBlock or other blockers first."),
        ("install the youtube music helper", "Close SpotP and start it again with Start_SpotP.bat; it installs what's missing."),
        ("no backup found", "Make a backup first on the Backup page."),
        ("couldn't reach", "Check your internet connection and try again."),
        ("lost the connection", "Check your internet connection, then click the button again. It carries on where it stopped."),
        ("port", "Another program uses the sign-in port. Close other SpotP windows and try again."),
        ("typo", "A playlist file has a mistake. Delete that playlist in SpotP and make it again."),
        ("no tracks found", "Add more artists to the playlist, or check their spelling."),
        ("paused spotp", "This is Spotify's limit for personal apps, not a SpotP error. Wait until then; "
                         "trying earlier makes the wait longer. Next time SpotP asks Spotify much less, "
                         "because it remembers the albums it already read."),
    ]
    tip = next((t for k, t in tips if k in low), "")
    return {"message": text, "tip": tip}


# ------------------------------------------------------------------- jobs ---
class Job:
    """One long task at a time (refresh, backup, copy...). The page asks for its state twice a second."""

    def __init__(self, kind, title, can_cancel=False):
        self.kind, self.title, self.can_cancel = kind, title, can_cancel
        self.stop_message = "Stopped. Click the button again to carry on where it stopped."
        self.lines, self.done, self.total, self.step = [], 0, 0, ""
        self.running, self.result, self.error, self.cancel = True, None, None, False
        self.started = time.time()
        self.thread = None

    def log(self, text):
        for line in str(text).splitlines():
            if line.strip():
                self.lines.append(line.rstrip())
        del self.lines[:-400]

    def progress(self, done, total, step=""):
        self.done, self.total, self.step = done, total, step
        if self.cancel:
            if self.kind == "ytm":
                raise SpotP_YTM.YTMError(self.stop_message)
            raise SpotP.SpotPStopped(self.stop_message)

    def stopped(self):
        """For the engines: True once Stop was clicked."""
        return self.cancel

    def state(self):
        eta = None
        if self.running and self.done and self.total:
            spent = time.time() - self.started
            eta = int(spent / self.done * (self.total - self.done))
        return {"kind": self.kind, "title": self.title, "running": self.running, "can_cancel": self.can_cancel,
                "done": self.done, "total": self.total, "step": self.step, "eta": eta,
                "lines": self.lines[-60:], "result": self.result, "error": self.error}


class _JobOutput(io.TextIOBase):
    """Sends print() from a job's thread to that job's log; everything else goes to the real console."""

    def __init__(self, real):
        self.real = real

    def write(self, s):
        job = APP.job
        if job and job.thread is threading.current_thread():
            job.log(s)
        elif self.real:
            try:
                self.real.write(s)
            except Exception:
                pass
        return len(s)

    def flush(self):
        if self.real:
            try:
                self.real.flush()
            except Exception:
                pass


# -------------------------------------------------------------------- app ---
class App:
    def __init__(self):
        self.job = None
        self.lock = threading.Lock()
        self.tray = None
        self.port = None
        self.key = secrets.token_urlsafe(24)
        self.quit_event = threading.Event()

    # ---------- jobs
    def start_job(self, kind, title, fn, can_cancel=False):
        with self.lock:
            if self.job and self.job.running:
                return {"ok": False, "error": {"message": f"Please wait: '{self.job.title}' is still running.", "tip": ""}}
            job = Job(kind, title, can_cancel)
            self.job = job

        def run():
            try:
                job.result = fn(job)
            except SpotP.SpotPStopped:
                job.error = {"message": job.stop_message, "tip": ""}
                job.log(job.stop_message)
            except Exception as e:                      # everything ends up as plain words in the page
                job.error = friendly(e)
                if not isinstance(e, (SpotP.SpotPError, SpotP_YTM.YTMError)):
                    job.log(traceback.format_exc())
            finally:
                job.running = False
                save_job_log(job)
                self.notify(job)

        job.thread = threading.Thread(target=run, daemon=True)
        job.thread.start()
        return {"ok": True}

    def notify(self, job):
        if not self.tray:
            return
        try:
            msg = (job.error or {}).get("message") if job.error else "Done."
            self.tray.notify(str(msg)[:200], f"SpotP: {job.title}")
        except Exception:
            pass

    # ---------- state for the page
    def state(self):
        s = read_json(SpotP.SETTINGS_FILE, {}) or {}
        example = os.path.join(HERE, "SpotP_settings.example.json")
        cid = str(s.get("client_id", "")).strip()
        tok = read_json(SpotP.TOKEN_FILE, {}) or {}
        need = set(SpotP.SCOPES.split()) - set(str(tok.get("scope", "")).split())
        latest = read_json(SpotP_Backup.LATEST, None)
        ytm_state = read_json(SpotP_YTM.STATE_FILE, {}) or {}
        backup = None
        if isinstance(latest, dict) and "playlists" in latest:
            acct = (latest.get("account") or {}).get("id", "")
            pls = []
            for p in latest["playlists"]:
                pid = ytm_state.get(f"{acct}:{p['id']}")
                pls.append({"name": p["name"], "id": p["id"], "songs": len(p.get("tracks") or []),
                            "youtube": f"https://music.youtube.com/playlist?list={pid}" if pid else None,
                            "liked": bool(p.get("liked_songs"))})
            backup = {"made": latest.get("made"), "playlists": pls,
                      "songs": sum(x["songs"] for x in pls), "followed": len(latest.get("followed") or []),
                      "account": (latest.get("account") or {}).get("name")}
        return {
            "version": APP_VERSION, "data_dir": SpotP.DATA,
            "client_id": bool(cid) and not cid.startswith("PASTE") and (os.path.isfile(SpotP.SETTINGS_FILE)
                                                                       or os.path.isfile(example)),
            "spotify": bool(tok.get("refresh_token")) and not need,
            "spotify_needs_permissions": bool(tok.get("refresh_token")) and bool(need),
            "youtube": os.path.isfile(SpotP_YTM.AUTH_FILE),
            "youtube_helper": _has_module("ytmusicapi"),
            "playlists": self.playlists(),
            "backup": backup,
            "schedule": {"refresh": task_exists("SpotP Refresh"), "backup": task_exists("SpotP Backup")},
            "windows": IS_WINDOWS,
            "job": self.job.state() if self.job else None,
        }

    def playlists(self):
        out = []
        for name in SpotP.list_playlists():
            try:
                cfg = SpotP.load_playlist(name)
            except SpotP.SpotPError as e:
                out.append({"key": name, "name": name, "error": str(e)})
                continue
            artists = [_artist_label(q) for q in cfg["searches"]]
            listed = _unique_names([SpotP.parse_song_line(x)[0] for x in cfg["songs"]])   # artists of listed songs
            out.append({
                "key": name, "name": cfg["playlist_name"], "description": cfg["description"],
                "songs": max(cfg["max_tracks"], len(cfg["songs"])), "public": bool(cfg["public"]),
                "service": cfg["service"], "listed": len(cfg["songs"]),
                "artists": _unique_names([a.get("name", "") for a in cfg["albums"]] + [a for a in artists if a] + listed),
                "searches": len(cfg["searches"]), "kind": cfg["kind"], "albums": len(cfg["albums"]),
                "url": SpotP.saved_playlist_url(name, cfg["service"]),
                "cover": bool(cfg["cover_image"]),
                "updated": _mtime(SpotP.STATE_FILE) if SpotP.saved_playlist_url(name, cfg["service"]) else None,
            })
        return out

    # ---------- actions (called from the page)
    def save_client_id(self, client_id):
        cid = str(client_id or "").strip()
        if not re.fullmatch(r"[0-9a-fA-F]{32}", cid):
            return {"ok": False, "error": {"message": "That doesn't look like a Client ID.",
                                           "tip": "It's 32 letters and numbers, shown in your Spotify app's Settings. "
                                                  "Use the copy button next to it."}}
        s = read_json(SpotP.SETTINGS_FILE, {}) or {}
        s["client_id"] = cid.lower()
        s.setdefault("redirect_uri", "http://127.0.0.1:8888/callback")
        SpotP.write_json(SpotP.SETTINGS_FILE, s)
        return {"ok": True}

    def spotify_login(self):
        return self.start_job("login", "Sign in with Spotify",
                              lambda job: (SpotP.connect(force_login=True), "Signed in to Spotify.")[1])

    def spotify_signout(self):
        _remove(SpotP.TOKEN_FILE)
        return {"ok": True}

    def build(self, key, dry=False):
        try:
            cfg = SpotP.load_playlist(key)
            name, where = cfg["playlist_name"], ("YouTube Music" if cfg["service"] == "youtube" else "Spotify")
        except SpotP.SpotPError:
            name, where = str(key), "Spotify"
        title = ("Preview: " if dry else "Refresh: ") + name

        def run(job):
            job.stop_message = f"Stopped. Your playlist on {where} wasn't changed."
            r = SpotP.build(key, dry_run=bool(dry), allow_login=False, progress=job.progress, stop=job.stopped)
            return {"name": r["name"], "url": r["url"], "tracks": r["tracks"], "created": r["created"],
                    "picked": r["picked"], "dry_run": r["dry_run"], "service": r["service"], "failed": r["failed"],
                    "missing": r.get("missing", []), "listed": r.get("listed", 0), "kind": r.get("kind", "mix"),
                    "requested": SpotP.load_playlist(key)["max_tracks"]}
        return self.start_job("build", title, run, can_cancel=True)

    def build_all(self):
        def run(job):
            job.stop_message = "Stopped. Playlists finished before you clicked Stop are refreshed; the rest weren't changed."
            sp = None                                          # Spotify only if a Spotify playlist needs it
            names = SpotP.list_playlists()
            out = {}
            for i, n in enumerate(names, 1):
                job.progress(i - 1, len(names), n)
                try:
                    if sp is None and SpotP.load_playlist(n)["service"] == "spotify":
                        sp = SpotP.connect(allow_login=False)
                    r = SpotP.build(n, sp=sp, stop=job.stopped)
                    out[n] = {"ok": True, "tracks": r["tracks"], "url": r["url"]}
                except (SpotP.SpotPStopped, SpotP.SpotPPaused):
                    raise
                except SpotP.SpotPError as e:
                    out[n] = {"ok": False, "message": str(e)}
            job.progress(len(names), len(names), "")
            return {"playlists": out}
        return self.start_job("build_all", "Refresh all playlists", run, can_cancel=True)

    def save_playlist(self, data):
        name = str(data.get("name", "")).strip()
        text = str(data.get("artists", ""))
        # one per line; commas only split a single line ("A, B, C"), since song titles have commas
        lines = [x.strip() for x in (text.splitlines() if "\n" in text.strip() else text.split(","))]
        lines = [x for x in lines if x]
        commas = "\n" in text.strip() and SpotP.comma_song_list(lines)              # a pasted "Song, Artist" list
        song_lines = _unique_names([y for y in (SpotP.song_line(x, commas) for x in lines) if y])   # "Artist - Song"
        artists = _unique_names([x for x in lines if not SpotP.song_line(x, commas)])  # the same one twice only once
        if not name:
            return {"ok": False, "error": {"message": "Give the playlist a name.", "tip": ""}}
        if not artists and not song_lines:
            return {"ok": False, "error": {"message": "Add at least one artist or song.",
                                           "tip": "One per line: an artist (The Midnight) or a song (The Midnight - Sunset)."}}
        try:
            songs = max(5, min(int(data.get("songs") or 50), 1000))
        except ValueError:
            songs = 50
        key = str(data.get("key") or "").strip() or _file_key(name)
        path = os.path.join(SpotP.PLAYLIST_DIR, key + ".json")
        old = read_json(path, {}) if data.get("key") else {}
        if not data.get("key") and os.path.exists(path):
            return {"ok": False, "error": {"message": "A playlist with that name already exists.",
                                           "tip": "Pick another name."}}
        # enough room per artist (one artist + 100 songs = up to 100 from them) and enough search
        # results to fill it: duplicates (same song on several albums) and live copies get skipped
        per_artist = min(songs, -(-songs // max(1, len(artists))) + 2)
        results = min(200, max(20, -(-per_artist * 3 // 10) * 10))
        cfg = dict(old)
        cfg.update({
            "playlist_name": name,
            "description": str(data.get("description") or old.get("description") or "Made with SpotP.").strip()[:250],
            "public": bool(data.get("public")),
            "max_tracks": songs,
            "results_per_search": results,
            "max_per_artist": per_artist,
            "skip_explicit": bool(data.get("skip_explicit")),
            "shuffle": True,
            "market": old.get("market", "US"),
            "exact_artist": True,
            "originals_only": bool(data.get("originals_only")),
            "source": "discography",
            "service": "youtube" if data.get("service") == "youtube" else "spotify",
            "songs": song_lines,
            "searches": [f'artist:"{a}"' for a in artists] + [q for q in old.get("searches", [])
                                                               if not SpotP.required_artist(q)],
        })
        for k, v in (("min_minutes", 1.5), ("max_minutes", 15), ("always_include", []),
                     ("never_include_words", ["karaoke", "tribute", "lullaby"]), ("cover_image", "")):
            cfg.setdefault(k, v)
        os.makedirs(SpotP.PLAYLIST_DIR, exist_ok=True)
        SpotP.write_json(path, cfg)
        return {"ok": True, "key": key}

    def find_albums(self, query, service="spotify"):
        """Soundtrack maker: albums that match a game or movie name (one quick search)."""
        q = " ".join(str(query or "").split())
        if len(q) < 2:
            return {"ok": False, "error": {"message": "Type the name of a game or movie.", "tip": ""}}
        if service == "youtube":
            try:
                albums = SpotP.find_albums_youtube(SpotP_YTM.connect(), q)
            except SpotP_YTM.YTMError:
                return {"ok": False, "error": {"message": "Connect YouTube Music first.",
                                               "tip": "Open the YouTube Music page in SpotP."}}
        else:
            sp = SpotP.connect(allow_login=False, quiet=True)
            albums = SpotP.find_albums(sp, q, "US")
        return {"ok": True, "albums": albums}

    def save_soundtrack(self, data):
        """Saves a soundtrack playlist: whole albums in album order, plus any listed songs."""
        name = str(data.get("name", "")).strip()
        service = "youtube" if data.get("service") == "youtube" else "spotify"
        albums = []
        for a in data.get("albums") or []:
            if isinstance(a, dict) and str(a.get("id") or "").strip():
                albums.append({"id": str(a["id"]).strip()[:80], "name": str(a.get("name") or "")[:150],
                               "artist": str(a.get("artist") or "")[:150], "service": service})
        text = str(data.get("songs") or "")
        song_lines = _unique_names([y for y in (SpotP.song_line(x, True) for x in text.splitlines()) if y])
        bad = [x.strip() for x in text.splitlines() if x.strip() and not SpotP.song_line(x, True)]
        if bad:
            return {"ok": False, "error": {"message": f"SpotP can't read this line: {bad[0][:80]}",
                                           "tip": "Write each song as  Song, Artist  or  Artist - Song."}}
        if not name:
            return {"ok": False, "error": {"message": "Give the playlist a name.", "tip": ""}}
        if not albums and not song_lines:
            return {"ok": False, "error": {"message": "Pick a soundtrack, or paste some songs.",
                                           "tip": "Songs one per line, like: Artist - Song"}}
        key = str(data.get("key") or "").strip() or _file_key(name)
        path = os.path.join(SpotP.PLAYLIST_DIR, key + ".json")
        old = read_json(path, {}) if data.get("key") else {}
        if not data.get("key") and os.path.exists(path):
            return {"ok": False, "error": {"message": "A playlist with that name already exists.",
                                           "tip": "Pick another name."}}
        cfg = dict(old)
        cfg.update({
            "playlist_name": name,
            "description": str(old.get("description") or "Soundtrack, made with SpotP.")[:250],
            "public": bool(data.get("public")),
            "max_tracks": 1000, "results_per_search": 20, "max_per_artist": 1000,
            "skip_explicit": bool(data.get("skip_explicit")),
            "shuffle": False,                                 # keep the soundtrack's own order
            "market": old.get("market", "US"), "exact_artist": True, "originals_only": False,
            "source": "discography", "service": service,
            "albums": albums, "songs": song_lines, "searches": [],
            "min_minutes": 0, "max_minutes": 60,              # game tracks can be very short or long
        })
        for k, v in (("always_include", []), ("never_include_words", []), ("cover_image", "")):
            cfg.setdefault(k, v)
        os.makedirs(SpotP.PLAYLIST_DIR, exist_ok=True)
        SpotP.write_json(path, cfg)
        return {"ok": True, "key": key}

    def delete_playlist(self, key):
        path = SpotP.playlist_path(key)
        if os.path.dirname(path) != os.path.abspath(SpotP.PLAYLIST_DIR) or not os.path.isfile(path):
            return {"ok": False, "error": {"message": "Playlist not found.", "tip": ""}}
        os.remove(path)
        return {"ok": True}

    def playlist_detail(self, key):
        cfg = SpotP.load_playlist(key)
        return {"ok": True, "key": key, "name": cfg["playlist_name"], "description": cfg["description"],
                "songs": cfg["max_tracks"], "public": bool(cfg["public"]), "skip_explicit": bool(cfg["skip_explicit"]),
                "originals_only": bool(cfg["originals_only"]), "service": cfg["service"],
                "artists": [a for a in (_artist_label(q) for q in cfg["searches"]) if a] + cfg["songs"],
                "other_searches": [q for q in cfg["searches"] if not SpotP.required_artist(q)],
                "kind": cfg["kind"], "albums": cfg["albums"], "song_lines": cfg["songs"]}

    def backup(self):
        def run(job):
            folder = SpotP_Backup.backup_all(allow_login=False, progress=job.progress)
            return {"folder": folder}
        return self.start_job("backup", "Back up all playlists", run)

    # ---------- restore and tracklists
    def backups_list(self):
        return {"ok": True, "backups": SpotP_Backup.list_backups()}

    def backup_detail(self, folder):
        data = SpotP_Backup.load_backup(folder)
        return {"ok": True, "made": data.get("made"), "account": (data.get("account") or {}).get("name"),
                "playlists": [{"id": str(p.get("id")), "name": p.get("name", ""), "songs": len(p.get("tracks") or []),
                               "liked": bool(p.get("liked_songs"))} for p in data.get("playlists") or []]}

    def restore(self, folder, ids):
        ids = [str(i) for i in (ids or [])]
        if not ids:
            return {"ok": False, "error": {"message": "Tick at least one playlist to restore.", "tip": ""}}

        def run(job):
            rep = SpotP_Backup.restore_backup(folder, ids, allow_login=False, progress=job.progress,
                                              stop=lambda: job.cancel)
            return {"restored": rep}
        return self.start_job("restore", "Restore to Spotify", run, can_cancel=True)

    def mb_find(self, query):
        if len(" ".join(str(query or "").split())) < 2:
            return {"ok": False, "error": {"message": "Type the name of a game or movie first.", "tip": ""}}
        return {"ok": True, "releases": SpotP.mb_find(query)}

    def mb_tracklist(self, rid):
        return dict(SpotP.mb_tracklist(rid), ok=True)

    # ---------- import sign-ins and playlists from another SpotP folder
    IMPORT_FILES = ("SpotP_settings.json", ".spotify_token.json", "ytm_browser.json", "playlist_state.json",
                    "ytm_state.json", "artist_cache.json", "ytm_cache.json", "spotify_pause.json")

    @staticmethod
    def _spotp_folder(path):
        """True for a SpotP folder that has something to import."""
        if not os.path.isfile(os.path.join(path, "SpotP.py")):
            return False
        if any(os.path.isfile(os.path.join(path, f)) for f in App.IMPORT_FILES[:3]):
            return True
        return any(not x.endswith("_template.json") for x in glob.glob(os.path.join(path, "playlists", "*.json")))

    def import_find(self):
        """Other SpotP folders on this PC with sign-ins or playlists: GitHub folders, Downloads, Desktop, versions."""
        home = os.path.expanduser("~")
        roots = [os.path.dirname(START_DIR), os.path.join(home, "Documents", "GitHub"),
                 os.path.join(home, "Documents", "GitHub_Projects"), os.path.join(home, "Downloads"),
                 os.path.join(home, "Desktop"), os.path.join(START_DIR, "versions")]
        here = os.path.normcase(os.path.abspath(SpotP.DATA))
        found, seen = [], set()
        for root in roots:
            if not os.path.isdir(root):
                continue
            for d in [root] + glob.glob(os.path.join(root, "*")) + glob.glob(os.path.join(root, "*", "*")) \
                    + glob.glob(os.path.join(root, "*", "*", "*")):
                d = os.path.abspath(d)
                key = os.path.normcase(d)
                if key in seen or key == here or not os.path.isdir(d):
                    continue
                seen.add(key)
                try:
                    ok = self._spotp_folder(d)
                except OSError:
                    ok = False
                if ok:
                    found.append({"path": d, "when": os.path.getmtime(os.path.join(d, "SpotP.py")),
                                  "signed_in": os.path.isfile(os.path.join(d, ".spotify_token.json")),
                                  "youtube": os.path.isfile(os.path.join(d, "ytm_browser.json")),
                                  "playlists": len([x for x in glob.glob(os.path.join(d, "playlists", "*.json"))
                                                    if not x.endswith("_template.json")])})
                if len(found) >= 12:
                    break
        found.sort(key=lambda x: -x["when"])
        return {"ok": True, "folders": found}

    def import_browse(self):
        """Windows' own folder picker."""
        try:
            path = _file_dialog("folder", "Pick your old SpotP folder")
        except Exception:
            return {"ok": False, "error": {"message": "The folder picker didn't open.",
                                           "tip": "Pick a folder from the list instead."}}
        return {"ok": True, "path": os.path.abspath(path) if path else ""}

    def import_from(self, path):
        """Copies sign-ins, playlists, links and backups from another SpotP folder. Newer files win;
        nothing in the other folder is changed."""
        src = os.path.abspath(str(path or ""))
        if not os.path.isdir(src) or not os.path.isfile(os.path.join(src, "SpotP.py")):
            return {"ok": False, "error": {"message": "That isn't a SpotP folder.",
                                           "tip": "Pick the folder that has SpotP.py in it."}}
        if os.path.normcase(src) == os.path.normcase(os.path.abspath(SpotP.DATA)):
            return {"ok": False, "error": {"message": "That's SpotP's own profile folder.",
                                           "tip": "Pick your old SpotP folder."}}
        copied = {"sign_ins": 0, "playlists": 0, "backups": 0, "other": 0}

        def newer(a, b):
            return os.path.isfile(a) and (not os.path.exists(b) or os.path.getmtime(a) > os.path.getmtime(b))

        for f in self.IMPORT_FILES:
            a, b = os.path.join(src, f), os.path.join(SpotP.DATA, f)
            if f == "playlist_state.json" and os.path.isfile(a) and os.path.isfile(b):
                mine, theirs = read_json(b, {}) or {}, read_json(a, {}) or {}
                if isinstance(mine, dict) and isinstance(theirs, dict):   # keep links from both folders
                    merged = dict(theirs, **mine)
                    if merged != mine:
                        SpotP.write_json(b, merged)
                        copied["other"] += 1
                    continue
            if newer(a, b):
                shutil.copy2(a, b)
                copied["sign_ins" if f in self.IMPORT_FILES[:3] else "other"] += 1
        for sub, kind in (("playlists", "playlists"), ("covers", "other")):
            for a in glob.glob(os.path.join(src, sub, "*")):
                name = os.path.basename(a)
                b = os.path.join(SpotP.DATA, sub, name)
                if name == "_template.json" or not os.path.isfile(a) or not newer(a, b):
                    continue
                os.makedirs(os.path.dirname(b), exist_ok=True)
                shutil.copy2(a, b)
                copied[kind] += 1
        for a in glob.glob(os.path.join(src, "backups", "*")):
            b = os.path.join(SpotP.DATA, "backups", os.path.basename(a))
            if os.path.isdir(a) and not os.path.exists(b):
                shutil.copytree(a, b)
                copied["backups"] += 1
            elif os.path.isfile(a) and newer(a, b):
                os.makedirs(os.path.dirname(b), exist_ok=True)
                shutil.copy2(a, b)
        return {"ok": True, "copied": copied}

    def profile_info(self):
        return {"ok": True, "folder": SpotP.DATA}

    def profile_export(self):
        """Save window opens in Documents\\sky_Apps; the whole profile goes into one .zip."""
        path = _file_dialog("save", "Save your SpotP profile", "SpotP_profile.zip")
        if not path:
            return {"ok": True, "cancelled": True}
        try:
            n = SpotP_Profile.export_zip(path)
        except (OSError, ValueError) as e:
            return {"ok": False, "error": {"message": f"Export failed: {e}", "tip": ""}}
        return {"ok": True, "files": n, "path": path}

    def profile_import(self):
        path = _file_dialog("open", "Load a SpotP profile")
        if not path:
            return {"ok": True, "cancelled": True}
        try:
            n = SpotP_Profile.import_zip(path)
        except (OSError, ValueError) as e:
            return {"ok": False, "error": {"message": f"Import failed: {e}", "tip": ""}}
        return {"ok": True, "files": n}

    def ytm_setup(self, text):
        text = str(text or "")
        if len(text) < 200 or "cookie" not in text.lower():
            return {"ok": False, "error": {"message": "That text isn't complete.",
                                           "tip": "Copy ALL of the Request Headers (Raw switch on, Ctrl+A, Ctrl+C) "
                                                  "from a 'browse' request. Pause uBlock or other blockers first."}}
        try:
            ytmusicapi = SpotP_YTM._ytmusicapi()
            ytmusicapi.setup(filepath=SpotP_YTM.AUTH_FILE, headers_raw=text)
        except SpotP_YTM.YTMError as e:
            return {"ok": False, "error": friendly(e)}
        except Exception as e:
            return {"ok": False, "error": {"message": f"Those headers didn't work ({str(e)[:160]}).",
                                           "tip": "Copy them again from a 'browse' request on music.youtube.com. "
                                                  "Pause uBlock or other blockers first."}}
        return {"ok": True}

    def ytm_signout(self):
        _remove(SpotP_YTM.AUTH_FILE)
        return {"ok": True}

    def ytm_copy(self, ids, dry=False):
        ids = [str(i) for i in (ids or [])]
        if not ids:
            return {"ok": False, "error": {"message": "Tick at least one playlist.", "tip": ""}}

        def run(job):
            rep = SpotP_YTM.import_backup(ids=ids, dry_run=bool(dry), quiet=False, progress=job.progress)
            return {"report": rep, "dry_run": bool(dry),
                    "not_found_file": os.path.join(os.path.dirname(SpotP_YTM.LATEST), "YTM_not_found.txt")}
        return self.start_job("ytm", ("Check matches" if dry else "Copy to YouTube Music"), run, can_cancel=True)

    def check(self):
        def run(job):
            return {"checks": SpotP_Check.run_checks()}
        return self.start_job("check", "Check Spotify connection", run)

    def cancel(self):
        if self.job and self.job.running and self.job.can_cancel:
            self.job.cancel = True
        return {"ok": True}

    def open(self, what):
        targets = {
            "spotify_dev": "https://developer.spotify.com/dashboard",
            "spotify_premium": "https://www.spotify.com/premium/",
            "ytm": "https://music.youtube.com/",
            "coffee": "https://buymeacoffee.com/skydev1975n",          # Support SpotP page
            "card": "https://square.link/u/V0XEInQx",
            "anti_ripple": "https://antiripple.github.io",
            "github": "https://github.com/skydev1975-coder",
        }
        folders = {"backups": SpotP_Backup.BACKUP_DIR, "folder": SpotP.DATA, "covers": os.path.join(SpotP.DATA, "covers")}
        files = {"not_found": os.path.join(os.path.dirname(SpotP_YTM.LATEST), "YTM_not_found.txt")}
        what = str(what or "")
        if what in targets:
            webbrowser.open(targets[what])
        elif what in folders:
            os.makedirs(folders[what], exist_ok=True)
            _open_path(folders[what])
        elif what in files and os.path.isfile(files[what]):
            _open_path(files[what])
        elif re.fullmatch(r"https://(open\.spotify\.com|music\.youtube\.com)/[\w/?=&.-]+", what):
            webbrowser.open(what)                       # only Spotify and YouTube Music links
        else:
            return {"ok": False, "error": {"message": "Nothing to open.", "tip": ""}}
        return {"ok": True}

    def schedule(self, kind, on, day="FRI", time_="18:00"):
        if not IS_WINDOWS:
            return {"ok": False, "error": {"message": "Weekly updates are set up by SpotP on Windows only for now.",
                                           "tip": "On Linux add a cron line; see README.md."}}
        name = {"refresh": "SpotP Refresh", "backup": "SpotP Backup"}[kind]
        if on:
            if day not in ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN") or not re.fullmatch(r"\d\d:\d\d", time_):
                return {"ok": False, "error": {"message": "Pick a day and a time.", "tip": ""}}
            cmd = ["schtasks", "/Create", "/F", "/TN", name, "/TR", launch_command("--auto", kind),
                   "/SC", "WEEKLY", "/D", day, "/ST", time_]
        else:
            cmd = ["schtasks", "/Delete", "/F", "/TN", name]
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
        if r.returncode != 0:
            return {"ok": False, "error": {"message": (r.stderr or r.stdout).strip()[:200] or "Task Scheduler refused.",
                                           "tip": ""}}
        return {"ok": True}

    def shortcut(self):
        """Puts a 'SpotP' icon on the desktop that runs Start_SpotP.bat (minimized, with the SpotP icon)."""
        if not IS_WINDOWS:
            return {"ok": False, "error": {"message": "Desktop shortcuts are made by SpotP on Windows only.", "tip": ""}}
        q = lambda v: "'" + str(v).replace("'", "''") + "'"          # PowerShell single-quoted text
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
              "[Environment]::GetFolderPath('Desktop')+'\\SpotP.lnk');"
              f"$s.TargetPath={q(sys.executable if FROZEN else os.path.join(HERE, 'Start_SpotP.bat'))};"
              f"$s.WorkingDirectory={q(START_DIR)};"
              f"$s.IconLocation={q(sys.executable if FROZEN else os.path.join(HERE, 'SpotP.ico'))};"
              "$s.WindowStyle=7;$s.Description='SpotP - Spotify Playlist Maker';$s.Save()")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, creationflags=NO_WINDOW)
        if r.returncode != 0:
            return {"ok": False, "error": {"message": "Couldn't make the shortcut.", "tip": (r.stderr or "")[:200]}}
        return {"ok": True}

    def quit(self):
        threading.Timer(0.3, self.shutdown).start()
        return {"ok": True}

    def shutdown(self):
        self.quit_event.set()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass


APP = App()


# ---------------------------------------------------------------- helpers ---
def read_json(path, default):
    return SpotP.read_json(path, default)


def _mtime(path):
    try:
        return int(os.path.getmtime(path))
    except OSError:
        return None


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _has_module(name):
    import importlib.util
    return importlib.util.find_spec(name) is not None


def _file_key(name):
    """'Chill Night Drive!' -> 'Chill_Night_Drive' (short file name for playlists\\)."""
    key = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")[:40] or "Playlist"
    base, n = key, 2
    while os.path.exists(os.path.join(SpotP.PLAYLIST_DIR, key + ".json")):
        key, n = f"{base}_{n}", n + 1
    return key


def _artist_label(query):
    name = SpotP.pure_artist(query)                     # also names with quotes: Arthur "Big Boy" Crudup
    if name:
        return name
    m = re.search(r'artist:\s*(?:"([^"]+)"|(\S+))', str(query), re.I)
    return (m.group(1) or m.group(2)) if m else None


def _unique_names(names):
    """['Roy Brown', 'roy  brown', 'Dion'] -> ['Roy Brown', 'Dion'] (first spelling kept)."""
    out, seen = [], set()
    for n in names:
        k = SpotP._norm(n)
        if k and k not in seen:
            seen.add(k)
            out.append(n)
    return out


def _open_path(path):
    if IS_WINDOWS:
        os.startfile(path)                              # noqa: S606 - opens Explorer / the default app
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def task_exists(name):
    if not IS_WINDOWS:
        return False
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", name], capture_output=True, text=True,
                           creationflags=NO_WINDOW, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


# ------------------------------------------------------------- web server ---
API_METHODS = {
    "state": lambda a: APP.state(),
    "job": lambda a: {"job": APP.job.state() if APP.job else None},
    "save_client_id": lambda a: APP.save_client_id(a.get("client_id")),
    "profile_info": lambda a: APP.profile_info(),
    "profile_export": lambda a: APP.profile_export(),
    "profile_import": lambda a: APP.profile_import(),
    "spotify_login": lambda a: APP.spotify_login(),
    "spotify_signout": lambda a: APP.spotify_signout(),
    "build": lambda a: APP.build(a.get("key"), a.get("dry")),
    "build_all": lambda a: APP.build_all(),
    "save_playlist": lambda a: APP.save_playlist(a),
    "find_albums": lambda a: APP.find_albums(a.get("query"), a.get("service", "spotify")),
    "save_soundtrack": lambda a: APP.save_soundtrack(a),
    "backups_list": lambda a: APP.backups_list(),
    "backup_detail": lambda a: APP.backup_detail(a.get("folder")),
    "restore": lambda a: APP.restore(a.get("folder"), a.get("ids")),
    "mb_find": lambda a: APP.mb_find(a.get("query")),
    "mb_tracklist": lambda a: APP.mb_tracklist(a.get("id")),
    "import_find": lambda a: APP.import_find(),
    "import_browse": lambda a: APP.import_browse(),
    "import_from": lambda a: APP.import_from(a.get("path")),
    "delete_playlist": lambda a: APP.delete_playlist(a.get("key")),
    "playlist_detail": lambda a: APP.playlist_detail(a.get("key")),
    "backup": lambda a: APP.backup(),
    "ytm_setup": lambda a: APP.ytm_setup(a.get("text")),
    "ytm_signout": lambda a: APP.ytm_signout(),
    "ytm_copy": lambda a: APP.ytm_copy(a.get("ids"), a.get("dry")),
    "check": lambda a: APP.check(),
    "cancel": lambda a: APP.cancel(),
    "open": lambda a: APP.open(a.get("what")),
    "schedule": lambda a: APP.schedule(a.get("kind"), a.get("on"), a.get("day", "FRI"), a.get("time", "18:00")),
    "shortcut": lambda a: APP.shortcut(),
    "quit": lambda a: APP.quit(),
    "ping": lambda a: {"ok": True, "app": "SpotP"},
}
STATIC_TYPES = {".html": "text/html; charset=utf-8", ".png": "image/png", ".css": "text/css",
                ".js": "application/javascript", ".svg": "image/svg+xml", ".jpg": "image/jpeg"}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "SpotP"

    def log_message(self, *args):
        pass

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{APP.port}", f"localhost:{APP.port}")   # blocks other websites' tricks

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data: https://i.scdn.co https://lh3.googleusercontent.com https://yt3.ggpht.com https://i.ytimg.com; style-src 'self' 'unsafe-inline'; "
                         "script-src 'self' 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            path = "/index.html"
        name = os.path.basename(path)                    # files from ui\ only, no folders
        full = os.path.join(UI_DIR, name)
        ext = os.path.splitext(name)[1].lower()
        if not name or ext not in STATIC_TYPES or not os.path.isfile(full):
            return self._send(404, {"error": "not found"})
        with open(full, "rb") as f:
            self._send(200, f.read(), STATIC_TYPES[ext])

    def do_POST(self):
        if not self._host_ok() or not secrets.compare_digest(self.headers.get("X-SpotP-Key", ""), APP.key):
            return self._send(403, {"error": "forbidden"})
        method = urllib.parse.urlparse(self.path).path.rsplit("/", 1)[-1]
        fn = API_METHODS.get(method) if self.path.startswith("/api/") else None
        if not fn:
            return self._send(404, {"error": "unknown"})
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 2_000_000)
            args = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if not isinstance(args, dict):
                args = {}
            self._send(200, fn(args))
        except Exception as e:
            self._send(200, {"ok": False, "error": friendly(e)})


def start_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    APP.port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def app_url():
    return f"http://127.0.0.1:{APP.port}/#key={APP.key}"


# ----------------------------------------------------------------- window ---
def _work_area():
    """(left, top, width, height) of the main screen without the taskbar."""
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
                return r.left, r.top, r.right - r.left, r.bottom - r.top
        except Exception:
            pass
    try:
        import tkinter
        t = tkinter.Tk()
        t.withdraw()
        size = (0, 0, t.winfo_screenwidth(), t.winfo_screenheight())
        t.destroy()
        return size
    except Exception:
        return 0, 0, 1920, 1080


def _centered(w, h):
    """Window size (made to fit) and the top-left corner that puts it in the center of the screen."""
    left, top, sw, sh = _work_area()
    w, h = min(w, sw), min(h, sh)
    return w, h, left + (sw - w) // 2, top + (sh - h) // 2


def _file_dialog(kind, title, name=""):
    """Windows' own Save / Open / folder window, in the center of the screen, opening in Documents\\sky_Apps."""
    import tkinter
    from tkinter import filedialog
    start = SpotP_Profile.sky_apps_dir()
    root = tkinter.Tk()
    root.attributes("-alpha", 0.0)                       # invisible owner in the center, so the window opens there
    root.attributes("-topmost", True)
    _w, _h, x, y = _centered(1, 1)
    root.geometry(f"1x1+{x}+{y}")
    root.update()
    try:
        if kind == "save":
            path = filedialog.asksaveasfilename(parent=root, title=title, initialdir=start, initialfile=name,
                                                defaultextension=".zip", filetypes=[("SpotP profile", "*.zip")])
        elif kind == "open":
            path = filedialog.askopenfilename(parent=root, title=title, initialdir=start,
                                              filetypes=[("SpotP profile", "*.zip")])
        else:
            path = filedialog.askdirectory(parent=root, title=title, mustexist=True)
    finally:
        root.destroy()
    return os.path.abspath(path) if path else ""


def launch_command(*args):
    """How Task Scheduler starts SpotP: the .exe itself, or pythonw with SpotP_App.py."""
    if FROZEN:
        exe = [sys.executable]
    else:
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        exe = [pyw if os.path.isfile(pyw) else sys.executable, os.path.join(HERE, "SpotP_App.py")]
    return subprocess.list2cmdline(exe + list(args))


def _find_browser():
    names = ["msedge", "chrome", "google-chrome", "chromium", "chromium-browser", "brave"]
    if IS_WINDOWS:
        roots = [os.environ.get(v, "") for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for root in roots:
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                p = os.path.join(root, rel)
                if root and os.path.isfile(p):
                    return p
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def open_window(url=None):
    url = url or app_url()
    if os.environ.get("SPOTP_NO_WINDOW"):              # tests only
        return
    browser = _find_browser()
    if browser:
        profile = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache"), "SpotP", "window")
        os.makedirs(profile, exist_ok=True)
        w, h, x, y = _centered(1180, 800)
        try:
            subprocess.Popen([browser, f"--app={url}", f"--window-size={w},{h}", f"--window-position={x},{y}",
                              f"--user-data-dir={profile}",
                              "--no-first-run", "--no-default-browser-check", "--disable-extensions"],
                             creationflags=NO_WINDOW)
            return
        except OSError:
            pass
    webbrowser.open(url)                                # last resort: a normal browser tab


LOG_FILE = os.path.join(SpotP.DATA, "SpotP_App.log")


JOBS_LOG = os.path.join(SpotP.DATA, "SpotP_jobs.log")


def save_job_log(job):
    """Keeps the details of the last jobs in SpotP_jobs.log (newest at the end, file kept small)."""
    try:
        res = job.result if isinstance(job.result, dict) else {}
        summary = (job.error or {}).get("message") if job.error else \
            ", ".join(f"{k}={v}" for k, v in res.items() if k in ("tracks", "requested", "name", "dry_run"))
        block = (f"==== {time.strftime('%Y-%m-%d %H:%M:%S')}  {job.title}  ({'failed' if job.error else 'done'})\n"
                 f"{summary}\n" + "\n".join(job.lines) + "\n")
        old = ""
        if os.path.isfile(JOBS_LOG):
            with open(JOBS_LOG, encoding="utf-8", errors="replace") as f:
                old = f.read()[-200_000:]
        with open(JOBS_LOG, "w", encoding="utf-8") as f:
            f.write(old + block)
    except Exception:
        pass


def log_error(what):
    """Problems the user can't see (no console with pythonw) go to SpotP_App.log."""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + what + "\n" + traceback.format_exc() + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------- tray ---
def run_tray():
    """Tray icon with a right-click menu. Returns False if the tray can't be shown."""
    try:
        import pystray
        from PIL import Image
    except Exception:
        log_error("Tray icon not available (pystray/Pillow missing).")
        return False

    def job(fn):
        return lambda icon, item: fn()

    menu = pystray.Menu(
        pystray.MenuItem("Open SpotP", job(open_window), default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Refresh all playlists", job(APP.build_all)),
        pystray.MenuItem("Back up now", job(APP.backup)),
        pystray.MenuItem("Open backups folder", job(lambda: APP.open("backups"))),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Support SpotP", job(lambda: open_window(app_url() + "&page=support"))),
        pystray.MenuItem("Quit SpotP", job(APP.shutdown)),
    )
    try:
        image = Image.open(ICON_PNG)
        APP.tray = pystray.Icon("SpotP", image, "SpotP - playlist manager", menu)
        APP.tray.run()                                  # blocks until Quit
        return True
    except Exception:
        log_error("Tray icon failed.")
        APP.tray = None
        return False


# ------------------------------------------------------------ single copy ---
def already_running():
    """If SpotP already runs, ask it to open its window and return True."""
    info = read_json(INSTANCE_FILE, None)
    if not isinstance(info, dict):
        return False
    try:
        base = f"http://127.0.0.1:{int(info['port'])}"
        r = requests.post(base + "/api/ping", headers={"X-SpotP-Key": info["key"]}, timeout=2)
        if r.status_code == 200 and r.json().get("app") == "SpotP":
            open_window(f"{base}/#key={info['key']}")
            return True
    except Exception:
        pass
    return False


def run_auto(args):
    """Task Scheduler: SpotP --auto refresh [playlist...] or --auto backup. No window; output goes
    to SpotP_log.txt in the profile folder. Works the same from SpotP.exe and from the .py files."""
    kind, rest = (args[0] if args else "refresh"), args[1:]
    log = open(os.path.join(SpotP.DATA, "SpotP_log.txt"), "a", encoding="utf-8")
    sys.stdout = sys.stderr = log
    print(f"==== {time.strftime('%Y-%m-%d %H:%M:%S')} {kind}")
    try:
        if kind == "backup":
            return SpotP_Backup.main(rest) or 0
        return SpotP.main(rest) or 0
    except Exception as e:                              # plain words in the log, never a crash window
        print(f"Failed: {e}")
        return 1
    finally:
        log.flush()


def selftest():
    """SpotP --selftest: checks that everything SpotP needs is inside (used to test each .exe)."""
    problems = []
    for mod in ("requests", "ytmusicapi", "pystray", "PIL", "tkinter", "tkinter.filedialog"):
        try:
            __import__(mod)
        except Exception as e:
            problems.append(f"{mod}: {e}")
    for f in (os.path.join(UI_DIR, "index.html"), ICON_PNG, os.path.join(HERE, "SpotP_settings.example.json")):
        if not os.path.isfile(f):
            problems.append("missing " + f)
    try:
        start_server()                                  # the window's local server answers
        r = requests.post(f"http://127.0.0.1:{APP.port}/api/state", headers={"X-SpotP-Key": APP.key}, json={}, timeout=5)
        if r.status_code != 200:
            problems.append(f"server answered {r.status_code}")
        tmp = os.path.join(SpotP.DATA, "_selftest.zip")
        SpotP.write_json(os.path.join(SpotP.DATA, "playlists", "_selftest.json"),
                         {"playlist_name": "Self test", "searches": ['artist:"Test"']})
        before = set(os.listdir(SpotP.DATA))
        SpotP_Profile.export_zip(tmp)                   # profile Export / Import round trip
        SpotP_Profile.import_zip(tmp)
        os.remove(tmp)
        os.remove(os.path.join(SpotP.DATA, "playlists", "_selftest.json"))
        for d in set(os.listdir(SpotP.DATA)) - before:  # the test's own undo copy
            if d.startswith(SpotP_Profile.KEEP_PREFIX):
                shutil.rmtree(os.path.join(SpotP.DATA, d), ignore_errors=True)
    except Exception as e:
        problems.append(f"{type(e).__name__}: {e}")
    text = f"SpotP {APP_VERSION} self test: " + ("OK" if not problems else "FAILED\n  " + "\n  ".join(problems))
    print(text)
    if os.environ.get("SPOTP_SELFTEST_LOG"):            # the .exe has no console: GitHub reads this file
        with open(os.environ["SPOTP_SELFTEST_LOG"], "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 1 if problems else 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    if "--auto" in args:
        return run_auto(args[args.index("--auto") + 1:])
    if already_running():
        return 0
    sys.stdout = _JobOutput(sys.stdout)
    start_server()
    SpotP.write_json(INSTANCE_FILE, {"port": APP.port, "key": APP.key, "pid": os.getpid()})
    try:
        open_window()
        if not run_tray():                              # no tray available: keep running until Quit in the app
            APP.quit_event.wait()
    except KeyboardInterrupt:
        pass
    finally:
        _remove(INSTANCE_FILE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
