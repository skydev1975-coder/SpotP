# ==============================================================================
# SpotP - Spotify Playlist Maker
# Creates (first run) and refreshes (every run) Spotify playlists in YOUR account
# from the searches in each playlists\<Name>.json file.
#
# Run:   python SpotP.py                    build / refresh every playlist in playlists\
#        python SpotP.py MyMix              only playlists\MyMix.json
#        python SpotP.py MyMix --dry-run    show what it would add, change nothing
#        python SpotP.py --list             list your playlist files
#        python SpotP.py --login            sign in to Spotify again
#
# Use it from another app (e.g. a Remote Dash):
#        import SpotP
#        result = SpotP.build("MyMix")          # or SpotP.build("C:/path/My.json")
#        print(result["url"])                   # https://open.spotify.com/playlist/...
#
# Needs: Python 3.9+, the "requests" package, Spotify Premium (Spotify requires it
# for personal developer apps), and a free app at https://developer.spotify.com/dashboard
# Setup steps: README.md
# ==============================================================================

import base64
import glob
import hashlib
import http.server
import json
import os
import random
import re
import secrets
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime

import requests


def _safe_console():
    """Windows saves redirected output (> file.txt) in an old code page that has no Russian,
    Japanese... letters. Print '?' for those instead of crashing."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream and (stream.encoding or "").lower().replace("-", "") != "utf8":
                stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


_safe_console()

import SpotP_Profile                                         # everything saved lives in Documents\sky_Apps\SpotP

HERE = SpotP_Profile.APP_DIR                                 # the app's own files (template, example settings)
DATA = SpotP_Profile.DATA_DIR                                # your files: sign-ins, playlists, backups, logs
SETTINGS_FILE = os.path.join(DATA, "SpotP_settings.json")   # your Client ID (shared by all playlists)
PLAYLIST_DIR = os.path.join(DATA, "playlists")              # one .json per playlist
TOKEN_FILE = os.path.join(DATA, ".spotify_token.json")      # your sign-in, never share it
STATE_FILE = os.path.join(DATA, "playlist_state.json")      # remembers which playlists are yours
CACHE_FILE = os.path.join(DATA, "artist_cache.json")        # artists' album lists, saves Spotify calls
CACHE_DAYS = 30           # album lists older than this are read again (new releases)
ALBUM_PAGE = 10           # albums per /artists/{id}/albums request
FIRST_PAGES = 3           # pages read the first time; bigger lists get more random pages later
MAX_ALBUMS = 15           # most albums opened for one artist per refresh (each one is a Spotify call)
MAX_WAIT = 180            # Spotify "slow down" waits up to this many seconds are waited out; longer = stop
MIN_GAP = 1.0             # seconds between Spotify calls (Spotify counts calls per 30 seconds)
GENTLE_GAP = 2.0          # gap for 24 h after Spotify said "slow down"
MAX_GAP = 6.0             # each "slow down" doubles the gap, up to this
PAUSE_FILE = os.path.join(DATA, "spotify_pause.json")       # when Spotify said SpotP may ask again

# Spotify addresses (can be pointed elsewhere for testing)
API = os.environ.get("SPOTIFY_API_BASE", "https://api.spotify.com/v1")
ACCOUNTS = os.environ.get("SPOTIFY_ACCOUNTS_BASE", "https://accounts.spotify.com")
SCOPES = ("playlist-modify-public playlist-modify-private playlist-read-private "
          "playlist-read-collaborative user-library-read ugc-image-upload")
SEARCH_PAGE = 10          # Spotify's maximum results per search request (since Feb 2026)
CHUNK = 100               # Spotify's maximum tracks per add/replace request


class SpotPError(Exception):
    """Any problem SpotP can explain in plain words. Other apps can catch this."""


class SpotPStopped(SpotPError):
    """The user clicked Stop."""


class SpotPPaused(SpotPError):
    """Spotify told SpotP to wait a long time (too many requests). Trying earlier makes it worse."""


def _when(ts):
    """Clock time like '10:15 PM', with the date if it isn't today."""
    t = datetime.fromtimestamp(ts)
    clock = t.strftime("%I:%M %p").lstrip("0")
    return clock if t.date() == datetime.now().date() else t.strftime("%b %d, ") + clock


def _how_long(seconds):
    m = max(1, int(round(seconds / 60)))
    return f"{m} min" if m < 90 else f"about {round(m / 60)} hours" if m >= 150 else f"{m // 60} h {m % 60} min"


def spotify_paused_until():
    """Time until which Spotify asked SpotP not to call (0 if not paused)."""
    until = (read_json(PAUSE_FILE, {}) or {}).get("until", 0)
    return until if isinstance(until, (int, float)) and until > time.time() else 0


def _paused_error(until):
    return SpotPPaused(f"Spotify has paused SpotP for {_how_long(until - time.time())} because it asked too much. "
                       f"Try again after {_when(until)}. Your playlists on Spotify weren't changed.")


def say(msg, quiet=False):
    if not quiet:
        print(msg)


# ------------------------------------------------------------------ settings --
def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def _load_json_file(path):
    name = os.path.basename(path)
    if not os.path.isfile(path):
        raise SpotPError(f"{name} is missing ({path}).")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise SpotPError(f"{name} has a typo (line {e.lineno}, column {e.colno}): {e.msg}")
    if not isinstance(data, dict):
        raise SpotPError(f"{name} must be a {{ ... }} block of settings.")
    return data


def load_settings():
    example = os.path.join(HERE, "SpotP_settings.example.json")
    if not os.path.isfile(SETTINGS_FILE) and os.path.isfile(example):
        with open(example, encoding="utf-8") as f:          # first run from a fresh GitHub copy
            data = f.read()
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            f.write(data)
    s = _load_json_file(SETTINGS_FILE)
    cid = str(s.get("client_id", "")).strip()
    if not cid or cid.startswith("PASTE"):
        raise SpotPError("Put your Spotify app's Client ID in SpotP_settings.json (README.md step 2).")
    s["client_id"] = cid
    s.setdefault("redirect_uri", "http://127.0.0.1:8888/callback")
    return s


def playlist_path(name_or_path):
    """'MyMix' -> playlists\\MyMix.json. A full path to a .json file is used as-is."""
    p = str(name_or_path)
    if p.lower().endswith(".json") or os.sep in p or "/" in p:
        return os.path.abspath(p)
    return os.path.join(PLAYLIST_DIR, p + ".json")


def list_playlists():
    """Names of all playlist files (files starting with _ are templates and are skipped)."""
    files = sorted(glob.glob(os.path.join(PLAYLIST_DIR, "*.json")))
    return [os.path.splitext(os.path.basename(f))[0] for f in files
            if not os.path.basename(f).startswith("_")]


def load_playlist(name_or_path):
    path = playlist_path(name_or_path)
    cfg = _load_json_file(path)
    cfg["_key"] = os.path.splitext(os.path.basename(path))[0]
    cfg["_dir"] = os.path.dirname(path)
    cfg.setdefault("playlist_name", cfg["_key"])
    cfg.setdefault("description", "")
    cfg.setdefault("public", True)
    cfg.setdefault("max_tracks", 100)
    cfg.setdefault("results_per_search", 30)
    cfg.setdefault("max_per_artist", 2)
    cfg.setdefault("skip_explicit", False)
    cfg.setdefault("min_minutes", 1.5)
    cfg.setdefault("max_minutes", 8)
    cfg.setdefault("shuffle", True)
    cfg.setdefault("searches", [])
    cfg.setdefault("always_include", [])
    cfg.setdefault("songs", [])                         # exact songs: "Artist - Song" lines
    cfg.setdefault("albums", [])                        # whole albums (soundtracks), in album order
    cfg.setdefault("never_include_words", [])
    cfg.setdefault("cover_image", "")
    cfg.setdefault("market", "")
    cfg.setdefault("exact_artist", True)
    cfg.setdefault("originals_only", False)
    cfg.setdefault("source", "discography")             # artist playlists read the artist's albums
    cfg.setdefault("service", "spotify")                # where the playlist lives: spotify or youtube
    cfg["service"] = "youtube" if str(cfg["service"]).strip().lower() in ("youtube", "ytm", "youtube music") \
        else "spotify"
    m = str(cfg["market"] or "").strip()
    # "from_token" needs an extra Spotify permission (Spotify answers 403), so it means "any country"
    cfg["market"] = "" if m.lower() == "from_token" else m.upper()
    cfg["searches"] = unique_searches(cfg["searches"])  # the same artist twice adds nothing
    cfg["songs"] = [str(x).strip() for x in cfg["songs"] if parse_song_line(x)]
    cfg["albums"] = [a for a in cfg["albums"] if isinstance(a, dict) and a.get("id")]
    cfg["kind"] = "soundtrack" if cfg["albums"] else "mix"
    if not cfg["searches"] and not cfg["always_include"] and not cfg["songs"] and not cfg["albums"]:
        raise SpotPError(f"{cfg['_key']}.json has no searches and no always_include tracks.")
    try:
        cfg["max_tracks"] = max(1, min(int(cfg["max_tracks"]), 1000))
        cfg["results_per_search"] = max(SEARCH_PAGE, min(int(cfg["results_per_search"]), 200))
        cfg["max_per_artist"] = max(1, int(cfg["max_per_artist"]))
        cfg["min_minutes"] = float(cfg["min_minutes"])
        cfg["max_minutes"] = float(cfg["max_minutes"])
    except (TypeError, ValueError):
        raise SpotPError(f"{cfg['_key']}.json: max_tracks, results_per_search, max_per_artist, "
                         "min_minutes and max_minutes must be numbers.")
    return cfg


# ------------------------------------------------------------------- sign-in --
# Authorization Code with PKCE: no client secret is needed or stored.
def _pkce_pair():
    verifier = secrets.token_urlsafe(64)[:100]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def login(settings):
    redirect = urllib.parse.urlparse(settings["redirect_uri"])
    if redirect.hostname not in ("127.0.0.1", "::1"):
        raise SpotPError("redirect_uri must use 127.0.0.1 (Spotify no longer accepts 'localhost'). See README.md.")
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if urllib.parse.urlparse(self.path).path != redirect.path:
                self.send_response(404); self.end_headers(); return
            result["code"] = (q.get("code") or [None])[0]
            result["error"] = (q.get("error") or [None])[0]
            result["state"] = (q.get("state") or [None])[0]
            ok = result["code"] and result["state"] == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Signed in. You can close this tab and go back to the window." if ok else "Sign-in failed. Go back to the window for details."
            self.wfile.write(f"<html><body style='font-family:sans-serif;background:#121212;color:#fff;padding:40px'><h2>{msg}</h2></body></html>".encode())

        def log_message(self, *args):
            pass

    try:
        server = http.server.HTTPServer((redirect.hostname, redirect.port or 80), Handler)
    except OSError:
        raise SpotPError(f"Port {redirect.port} is busy. Close the program using it, or change the port in "
                         "redirect_uri (and in your Spotify app settings).")
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()

    url = ACCOUNTS + "/authorize?" + urllib.parse.urlencode({
        "client_id": settings["client_id"], "response_type": "code", "redirect_uri": settings["redirect_uri"],
        "code_challenge_method": "S256", "code_challenge": challenge, "scope": SCOPES, "state": state,
    })
    print("Opening Spotify in your browser to sign in...")
    print("If it doesn't open, copy this link into your browser:\n" + url + "\n")
    webbrowser.open(url)
    thread.join(timeout=300)
    server.server_close()
    if not result.get("code"):
        raise SpotPError("Sign-in didn't finish: " + (result.get("error") or "no answer within 5 minutes") +
                         ". Check that the Redirect URI in your Spotify app is exactly " + settings["redirect_uri"])
    if result.get("state") != state:
        raise SpotPError("Sign-in answer didn't match this request. Run it again.")

    r = requests.post(ACCOUNTS + "/api/token", data={
        "grant_type": "authorization_code", "code": result["code"], "redirect_uri": settings["redirect_uri"],
        "client_id": settings["client_id"], "code_verifier": verifier,
    }, timeout=20)
    if r.status_code != 200:
        raise SpotPError(f"Spotify refused the sign-in ({r.status_code}): {r.text[:300]}")
    tok = r.json()
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    tok.setdefault("scope", SCOPES)               # what we asked for; avoids a sign-in loop
    write_json(TOKEN_FILE, tok)
    print("Signed in.")
    return tok


def get_token(settings, force_login=False, allow_login=True):
    tok = None if force_login else read_json(TOKEN_FILE, None)
    if not tok or "refresh_token" not in tok:
        if not allow_login:
            raise SpotPError("Not signed in to Spotify yet. Run SpotP.py once by hand to sign in.")
        return login(settings)
    missing = set(SCOPES.split()) - set(str(tok.get("scope", "")).split())
    if missing:                                   # new features need more permissions: ask once
        if not allow_login:
            raise SpotPError("SpotP needs new Spotify permissions. Run SpotP.py --login by hand once.")
        print("SpotP needs a few new Spotify permissions (" + ", ".join(sorted(missing)) + "). Signing in again...")
        return login(settings)
    if time.time() < tok.get("expires_at", 0):
        return tok
    r = requests.post(ACCOUNTS + "/api/token", data={
        "grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": settings["client_id"],
    }, timeout=20)
    if r.status_code != 200:
        if not allow_login:
            raise SpotPError("Saved Spotify sign-in expired. Run SpotP.py --login by hand.")
        print("Saved sign-in expired, signing in again...")
        return login(settings)
    new = r.json()
    tok["access_token"] = new["access_token"]
    tok["refresh_token"] = new.get("refresh_token", tok["refresh_token"])
    if new.get("scope"):
        tok["scope"] = new["scope"]
    tok["expires_at"] = time.time() + int(new.get("expires_in", 3600)) - 60
    write_json(TOKEN_FILE, tok)
    return tok


# ----------------------------------------------------------------- web calls --
class Spotify:
    def __init__(self, settings, token, allow_login=True, quiet=False):
        self.settings, self.token = settings, token
        self.allow_login, self.quiet = allow_login, quiet
        self.stop = None                                   # callable: True when the user clicked Stop
        self.last_call = 0.0
        p = read_json(PAUSE_FILE, {}) or {}
        recent = isinstance(p.get("gentle_until"), (int, float)) and p["gentle_until"] > time.time()
        self.gap = GENTLE_GAP if recent else MIN_GAP          # slower for a day after a "slow down"

    def _note_slowdown(self, **extra):
        """Remembers Spotify's complaint: calls stay slower for 24 h, also in the next refresh."""
        self.gap = min(MAX_GAP, max(self.gap * 2, GENTLE_GAP))
        p = read_json(PAUSE_FILE, {}) or {}
        p.update(extra, gentle_until=time.time() + 86400, noted=datetime.now().isoformat(timespec="seconds"))
        try:
            write_json(PAUSE_FILE, p)
        except OSError:
            pass
        say(f"  SpotP now waits {self.gap:g}s between Spotify calls.", self.quiet)

    def check_stop(self):
        if self.stop and self.stop():
            raise SpotPStopped("Stopped. Your playlist in Spotify wasn't changed.")

    def call(self, method, path, **kw):
        for attempt in range(6):
            self.check_stop()
            until = spotify_paused_until()
            if until:                                      # asking during a pause makes it longer
                raise _paused_error(until)
            gap = self.gap - (time.time() - self.last_call)
            if gap > 0:
                time.sleep(gap)
            self.last_call = time.time()
            if time.time() >= self.token.get("expires_at", 0):
                self.token = get_token(self.settings, allow_login=self.allow_login)
            headers = dict(kw.pop("headers", {}))
            headers["Authorization"] = "Bearer " + self.token["access_token"]
            r = requests.request(method, path if path.startswith("http") else API + path,
                                 headers=headers, timeout=30, **kw)
            kw["headers"] = headers
            if r.status_code == 429:                       # too many requests: wait as told
                try:
                    wait = max(1, int(float(r.headers.get("Retry-After", "5") or 5)))
                except ValueError:
                    wait = 5
                if wait > MAX_WAIT:                        # a long timeout: stop instead of asking again
                    until = time.time() + wait
                    say(f"  Spotify asked SpotP to wait {_how_long(wait)} ({wait}s).", self.quiet)
                    self._note_slowdown(until=until, seconds=wait)
                    raise _paused_error(until)
                say(f"  Spotify asked to slow down, waiting {wait}s...", self.quiet)
                self._note_slowdown()
                end = time.time() + wait
                while time.time() < end:                   # in small steps, so Stop works right away
                    self.check_stop()
                    time.sleep(min(0.5, max(0, end - time.time())))
                continue
            if r.status_code == 401 and attempt == 0:      # token went stale
                self.token["expires_at"] = 0
                continue
            if r.status_code >= 500 and attempt < 3:
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code >= 400:
                hint = ""
                if r.status_code == 403:
                    hint = ("\n  403 usually means: no Spotify Premium on the app owner's account, or this Spotify "
                            "account isn't added under 'User Management' in your app's settings.")
                raise SpotPError(f"Spotify error {r.status_code} on {method} {path}: {r.text[:300]}{hint}")
            return r.json() if r.content and "json" in r.headers.get("Content-Type", "") else None
        raise SpotPError("Spotify kept refusing requests. Try again later.")


# ------------------------------------------------------------- the playlist --
def track_uri(s):
    """Accepts spotify:track:ID, an open.spotify.com/track/ID link, or a bare ID."""
    s = str(s).strip()
    if s.startswith("spotify:track:"):
        return s
    if "open.spotify.com" in s and "/track/" in s:
        return "spotify:track:" + s.split("/track/")[1].split("?")[0].split("/")[0]
    if len(s) == 22 and s.isalnum():
        return "spotify:track:" + s
    return None


def _norm(name):
    """Name for comparing: case, extra spaces and quote marks ignored; curly apostrophes count as '."""
    return " ".join(str(name).replace('"', "").replace("“", "").replace("”", "").replace("’", "'")
                    .replace("‘", "'").casefold().split())


def unique_searches(searches):
    """Drops repeated searches (case and spaces ignored), keeping the first of each in order."""
    out, seen = [], set()
    for q in searches or []:
        q = str(q).strip()
        k = _norm(q)
        if q and k not in seen:
            seen.add(k)
            out.append(q)
    return out


_SONG_SEP = re.compile(r"\s+[-\u2013\u2014]\s+")       # " - ", " – ", " — "


def parse_song_line(line):
    """'Peggy Lee - Johnny Guitar' -> ('Peggy Lee', 'Johnny Guitar'). None for a plain artist name."""
    parts = _SONG_SEP.split(str(line).strip(), maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    return None


def song_line(line, comma_songs=False):
    """A pasted song line as 'Artist - Song', or None.
    'Artist - Song' stays as it is. With comma_songs, 'Song, Artist' (the artist after the LAST comma,
    so 'Heartbroken, In Disrepair, Dan Auerbach' works) becomes 'Dan Auerbach - Heartbroken, In Disrepair'."""
    line = " ".join(str(line).split())
    if parse_song_line(line):
        return line
    if comma_songs and "," in line:
        title, artist = (x.strip() for x in line.rsplit(",", 1))
        if title and artist:
            return f"{artist} - {title}"
    return None


def comma_song_list(lines):
    """True when pasted lines look like a 'Song, Artist' tracklist: most of them have a comma.
    A lone 'Earth, Wind & Fire' among plain artist names stays an artist."""
    lines = [x for x in lines if x.strip()]
    commas = sum(1 for x in lines if "," in x and not parse_song_line(x))
    return commas >= 2 and commas * 2 >= len(lines)


def _words(text):
    return {w for w in re.findall(r"[a-z0-9]+", _norm(text)) if len(w) > 2 or w.isdigit()}


def _plain_title(text):
    """'Butcher Pete (Part 1) - 2004 Remaster' -> 'butcher pete' (version and extra parts removed)."""
    return _norm(re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", _SONG_SEP.split(str(text))[0]))


def song_match_score(t, artist, title, prefer_clean=False):
    """How well a found track matches a listed 'Artist - Song'. 0 = not that song."""
    name = t.get("name", "")
    credited = [a.get("name", "") for a in t.get("artists") or []]
    if _norm(name) == _norm(title):
        ts = 4
    elif _plain_title(name) == _plain_title(title) and _plain_title(title):
        ts = 3
    else:
        want = _words(title)
        ts = 2 if want and len(want & _words(name)) / len(want) >= 0.75 else 0
    if not ts:
        return 0
    parts = {p for p in (_norm(x) for x in re.split(r"\s*(?:&|,|\band\b|\bwith\b|\bfeat\.?|\bfeaturing\b|\bx\b)\s*",
                                                   str(artist), flags=re.I)) if p}
    parts.add(_norm(artist))
    have = {_norm(a) for a in credited} | {artist_base(a) for a in credited}
    if _norm(artist) in have:
        ars = 3
    elif parts & have or any(p in _norm(" ".join(credited)) for p in parts if len(p) > 3):
        ars = 2
    else:
        return 0                                               # same title, someone else's song
    score = ts * 10 + ars * 5
    score += 2 if is_original(name) else 0
    score += 1 if t.get("_album_type", (t.get("album") or {}).get("album_type")) != "compilation" else 0
    if prefer_clean and t.get("explicit"):
        score -= 3
    return score + min((t.get("popularity") or 0) / 100, 0.99)


def required_artist(query):
    """'artist:"The Midnight"' -> 'the midnight'. None if the search has no artist: filter.
    Names with quotes in them work too: artist:"Arthur "Big Boy" Crudup"."""
    name = pure_artist(query)
    if name:
        return _norm(name)
    m = re.search(r'artist:\s*(?:"([^"]+)"|(\S+))', str(query), re.I)
    if not m:
        return None
    return _norm(m.group(1) or m.group(2))


# "Roy Brown & His Mighty Mighty Men", "Bing Crosby with The Andrews Sisters", "X feat. Y":
# the part before the joining word is the artist the songs count toward
_JOINER = re.compile(r"\s+(?:&|\+|and|with|feat\.?|featuring|ft\.?|meets|vs\.?)\s+", re.I)


def artist_base(name):
    return _JOINER.split(_norm(name), maxsplit=1)[0]


# Versions that aren't the original recording (checked in the tag part of a title only:
# "Whole Lotta Love - Live at MSG 1973", "Kashmir (Rough Mix)"). Remasters ARE the original.
_NOT_ORIGINAL = re.compile(
    r"\b(live|demo|rough|alternate|alt\.|take \d+|outtake|rehearsal|session|remix|mix|instrumental|"
    r"acoustic|unplugged|edit|dub|dubplate|version dub|karaoke|backing track|basic track|training track|track version|overdubs?|working|reference|early version|work in progress|unreleased|bbc)\b", re.I)
_NOT_ORIGINAL_ALBUM = re.compile(r"\b(live|dub)\b", re.I)       # whole albums: "Live at ...", "Soul Revolution (Dub)"
_ORIGINAL_OK = re.compile(r"\b(remaster(ed)?|stereo|mono|album version|single version|original mix)\b", re.I)


def _version_tag(title):
    """The 'tag' part of a title: after ' - ' or inside brackets. 'Kashmir - Remaster' -> 'Remaster'."""
    t = str(title)
    parts = re.split(r"\s+-\s+", t, maxsplit=1)
    tags = re.findall(r"[\(\[]([^)\]]*)[\)\]]", t)
    return " ".join(([parts[1]] if len(parts) > 1 else []) + tags)


def is_original(title):
    tag = _ORIGINAL_OK.sub(" ", _version_tag(title))
    return not _NOT_ORIGINAL.search(tag)


def pure_artist(query):
    """'artist:"Led Zeppelin"' (and nothing else) -> 'Led Zeppelin'; otherwise None."""
    m = re.fullmatch(r'\s*artist:\s*"(.+)"\s*', str(query), re.I | re.S)
    if not m or re.search(r'"\s+[a-z]+:', m.group(1), re.I):    # more filters follow: not just an artist
        return None
    return m.group(1).strip()


# ------------------------------------------------------ artist album cache --
# Each artist's album list is kept in artist_cache.json, so a refresh doesn't read the whole
# list again. Big lists (Peggy Lee: 79 albums) are read a few random pages at a time; every
# refresh adds one more page until the list is complete. Lists are read fresh after CACHE_DAYS.
def _cache_load():
    c = read_json(CACHE_FILE, {})
    if not isinstance(c, dict) or c.get("version") != 1:
        c = {"version": 1}
    c.setdefault("artists", {})
    c.setdefault("albums", {})
    c.setdefault("tracks", {})
    for k in ("yt_artists", "yt_albums", "yt_tracks"):        # the same, for YouTube Music playlists
        c.setdefault(k, {})
    return c


def _cache_save(c):
    old = time.time() - 3 * CACHE_DAYS * 86400                 # forget artists not used for 90 days
    for k in ("artists", "albums", "tracks", "yt_artists", "yt_albums", "yt_tracks"):
        c[k] = {key: v for key, v in c[k].items()
                if isinstance(v, dict) and max(v.get("time", 0), v.get("time_used", 0)) > old}
    try:
        write_json(CACHE_FILE, c)
    except OSError:
        pass                                                   # the cache only saves time; never fail on it


def _ranges_add(ranges, start, end):
    """Adds start..end (end not included) to a list of [start, end] ranges, merging overlaps."""
    out = []
    for a, b in sorted([list(r) for r in ranges] + [[start, end]]):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _unread(entry):
    """Album positions not read yet."""
    total = entry.get("total") or 0
    done = set()
    for a, b in entry.get("read", []):
        done.update(range(a, b))
    return [i for i in range(total) if i not in done]


def find_artist(sp, name, cfg, cache=None):
    """The Spotify artist whose name matches exactly (case and quote marks ignored), or None."""
    cache = cache if cache is not None else _cache_load()
    ckey = _norm(name) + "|" + cfg["market"]
    hit = cache["artists"].get(ckey)
    if hit and time.time() - hit.get("time", 0) < CACHE_DAYS * 86400:
        hit["time_used"] = time.time()
        return {"id": hit["id"], "name": hit["name"]} if hit.get("id") else None
    params = {"q": 'artist:"' + name.replace('"', "") + '"', "type": "artist", "limit": 10}
    if cfg["market"]:
        params["market"] = cfg["market"]
    data = sp.call("GET", "/search", params=params) or {}
    items = [a for a in ((data.get("artists") or {}).get("items") or []) if a and a.get("id")]
    want = _norm(name)
    exact = [a for a in items if _norm(a.get("name", "")) == want]
    best = max(exact, key=lambda a: (a.get("followers") or {}).get("total") or a.get("popularity") or 0) \
        if exact else None
    cache["artists"][ckey] = {"time": time.time(), "id": (best or {}).get("id"), "name": (best or {}).get("name")}
    return best


class _AlbumList:
    """An artist's albums: from the cache when it's fresh, otherwise a few random pages from Spotify.
    more() fetches one more unread page when the albums known so far didn't give enough songs."""

    def __init__(self, sp, artist_id, cfg, cache):
        self.sp, self.cfg, self.cache = sp, cfg, cache
        groups = "album,single" if cfg["originals_only"] else "album,single,compilation"
        self.path = f"/artists/{artist_id}/albums"
        self.params = {"include_groups": groups, "limit": ALBUM_PAGE}
        if cfg["market"]:
            self.params["market"] = cfg["market"]
        self.key = f"{artist_id}|{groups}|{cfg['market']}"
        e = cache["albums"].get(self.key)
        self.from_cache = bool(e and time.time() - e.get("time", 0) < CACHE_DAYS * 86400)
        if not self.from_cache:
            e = {"time": time.time(), "total": None, "read": [], "albums": []}
        self.entry, self.pages_now = e, 0
        if e["total"] is None:
            self._fetch(0)
        if not self.cfg["shuffle"]:
            while self.more():                                 # fixed order: read the whole list
                pass
        elif not self.from_cache:
            for _ in range(FIRST_PAGES - 1):                   # first time: a few random pages
                if not self.more():
                    break
        else:
            self.more()                                        # cached: one new page for variety

    def _fetch(self, offset):
        params = dict(self.params, offset=offset)
        data = self.sp.call("GET", self.path, params=params) or {}
        block = data.get("albums") if "albums" in data and "items" not in data else data
        items = [a for a in ((block or {}).get("items") or []) if a and a.get("id")]
        self.pages_now += 1
        e = self.entry
        total = (block or {}).get("total")
        e["total"] = total if isinstance(total, int) else max(e["total"] or 0, offset + len(items))
        # an empty page means nothing is left from here on
        e["read"] = _ranges_add(e["read"], offset, offset + len(items) if items else e["total"])
        known = {a["id"] for a in e["albums"]}
        for a in items:
            if a["id"] not in known:
                known.add(a["id"])
                al = {k: a.get(k) for k in ("id", "name", "album_type", "release_date")}
                al["lead"] = ((a.get("artists") or [{}])[0] or {}).get("id")    # main album artist
                e["albums"].append(al)
        e["time_used"] = time.time()
        self.cache["albums"][self.key] = e
        return bool(items)

    def more(self):
        """Reads one more unread page (a random one). False when the whole list is known."""
        todo = _unread(self.entry)
        if not todo:
            return False
        left = set(todo)
        # start where an unread stretch begins, so pages never overlap what's known;
        # page-aligned starts first (Spotify may send short pages, which leave small gaps)
        starts = [i for i in todo if i - 1 not in left]
        aligned = [i for i in starts if i % ALBUM_PAGE == 0] or starts
        self._fetch(random.choice(aligned) if self.cfg["shuffle"] else starts[0])
        return True

    @property
    def albums(self):
        return list(self.entry["albums"])

    @property
    def total(self):
        return self.entry.get("total") or len(self.entry["albums"])


def _album_tracks(sp, album_id, cfg, cache):
    """An album's songs: from the cache when fresh (albums don't change), otherwise from Spotify."""
    key = f"{album_id}|{cfg['market']}"
    hit = cache["tracks"].get(key)
    if hit and time.time() - hit.get("time", 0) < CACHE_DAYS * 86400:
        hit["time_used"] = time.time()
        return [dict(t) for t in hit["items"]]
    aparams = {"market": cfg["market"]} if cfg["market"] else {}
    full = sp.call("GET", f"/albums/{album_id}", params=aparams) or {}
    block = full.get("tracks") or {}
    items = list(block.get("items") or [])
    nxt, guard = block.get("next"), 0
    while nxt and guard < 20:                                  # albums with more than one page of tracks
        more = sp.call("GET", nxt) or {}
        items += more.get("items") or []
        nxt, guard = more.get("next"), guard + 1
    keep = []
    for t in items:                                            # only what SpotP uses, to keep the file small
        if t and t.get("uri"):
            k = {"uri": t["uri"], "name": t.get("name", ""), "duration_ms": t.get("duration_ms"),
                 "artists": [{"name": x.get("name", "")} for x in t.get("artists") or [] if x]}
            if t.get("explicit"):
                k["explicit"] = True
            if t.get("is_playable") is False:
                k["is_playable"] = False
            keep.append(k)
    cache["tracks"][key] = {"time": time.time(), "items": keep}
    return [dict(t) for t in keep]


def discography(sp, name, cfg, need=None, usable=None, cache=None):
    """Tracks from an artist's albums and singles (and compilations unless originals_only).
    Keeps opening albums until `usable` songs (or enough songs) were found, up to MAX_ALBUMS.
    Returns (tracks, info) or raises SpotPError when Spotify doesn't allow it."""
    cache = cache if cache is not None else _cache_load()
    artist = find_artist(sp, name, cfg, cache)
    if not artist:
        raise SpotPError(f"Spotify has no artist named exactly '{name}'.")
    try:
        return _read_albums(sp, artist, cfg, need, usable, cache)
    finally:
        _cache_save(cache)                                     # keep what was learned, even after Stop


def _read_albums(sp, artist, cfg, need, usable, cache):
    alist = _AlbumList(sp, artist["id"], cfg, cache)
    usable = usable or (lambda t: True)
    want = max(8, (need or 0) * 3)                             # songs that qualify: plenty to choose from
    rank = {"album": 0, "single": 0, "compilation": 1}         # compilations last
    tracks, good, opened, done_ids = [], 0, 0, set()

    def own(a):
        """0 = the artist's own album; 1 = someone else's album they're on (a songbook, a duet
        record). Own albums are opened first, so songwriters like Cole Porter still get songs."""
        return 0 if not a.get("lead") or a.get("lead") == artist["id"] else 1

    def queue():
        albums = [a for a in alist.albums if a["id"] not in done_ids]
        if cfg["shuffle"]:
            random.shuffle(albums)                             # different albums each refresh
        else:
            albums.sort(key=lambda a: str(a.get("release_date") or ""))
        albums.sort(key=lambda a: (own(a), rank.get(a.get("album_type"), 2)))   # stable sort
        if cfg["shuffle"]:
            # albums read before cost no Spotify call: use those first, plus one new album
            # each refresh for variety; more new ones only if the songs don't add up
            known = lambda a: f"{a['id']}|{cfg['market']}" in cache["tracks"]
            new = [a for a in albums if not known(a)]
            first = new[:1] if not opened else []
            albums = first + [a for a in albums if known(a)] + [a for a in new if a not in first]
        return albums

    todo = queue()
    # nothing usable yet (e.g. a songwriter whose albums are mostly sung by others): look further
    while (opened < MAX_ALBUMS or (not good and opened < 2 * MAX_ALBUMS)) and good < want:
        if not todo:
            if not alist.more():                               # too few songs so far: read more of the list
                break
            todo = queue()
            continue
        if own(todo[0]) and alist.more():                     # read more of the list for own albums first
            todo = queue()
            continue
        al = todo.pop(0)
        done_ids.add(al["id"])
        if cfg["originals_only"] and re.search(_NOT_ORIGINAL_ALBUM, str(al.get("name", ""))):
            continue                                           # live albums
        items = _album_tracks(sp, al["id"], cfg, cache)
        for t in items:
            if t:
                t = dict(t)
                t["_album_type"] = al.get("album_type")
                tracks.append(t)
                good += bool(usable(t))
        opened += 1
    return tracks, {"artist": artist.get("name"), "albums": opened, "albums_total": alist.total,
                    "usable": good, "list_pages": alist.pages_now, "cached": alist.from_cache}


def collect_tracks(sp, cfg, quiet=False, progress=None, yt=None):
    """Picks the songs. `sp` is Spotify; with `yt` (a YTSource) the songs come from YouTube Music
    instead, with exactly the same rules (artist limit, originals only, duplicates, shuffle)."""
    picked, seen_ids, seen_songs, per_artist = [], set(), set(), {}
    banned = [w.lower() for w in cfg["never_include_words"] if str(w).strip()]
    cache = _cache_load()                                  # artists' album lists from earlier refreshes

    for raw in ([] if yt else cfg["always_include"]):
        uri = track_uri(raw)
        if not uri:
            say(f"  Skipped always_include entry (not a track link): {raw}", quiet)
            continue
        if uri not in seen_ids:
            seen_ids.add(uri)
            picked.append({"uri": uri, "label": "(always include) " + str(raw)[:60], "pinned": True})

    # Whole albums (game and movie soundtracks): every song, in album order, before anything else
    for n_al, al in enumerate(cfg["albums"], 1):
        svc = "youtube" if yt else "spotify"
        if (al.get("service") or "spotify") != svc:
            say(f"  Album '{al.get('name', '?')}' is from the other service; search for it again in Edit.", quiet)
            continue
        if progress:
            progress(0, len(cfg["albums"]) + len(cfg["songs"]) + len(cfg["searches"]), al.get("name", ""))
        items = yt.album_tracks(al["id"]) if yt else _album_tracks(sp, al["id"], cfg, cache)
        added = 0
        for t in items:
            if not t.get("uri") or t["uri"] in seen_ids or t.get("is_playable") is False:
                continue
            if cfg["skip_explicit"] and t.get("explicit"):
                continue
            seen_ids.add(t["uri"])
            names = [a.get("name", "") for a in t.get("artists") or []]
            picked.append({"uri": t["uri"], "label": f"{t.get('name', '')} - {', '.join(names)}", "pinned": True})
            added += 1
        say(f"  Album '{al.get('name', '?')}': {added} of {len(items)} songs added", quiet)
    if cfg["albums"]:
        _cache_save(cache)

    # Exact songs ("Artist - Song" lines): always added, in list order, before the artist mix
    cfg["_missing"], listed_tracks = [], []
    if cfg["songs"]:
        kind = "yt_songs" if yt else "songs"
        cache.setdefault(kind, {})
        for n_line, line in enumerate(cfg["songs"], 1):
            if progress:
                progress(n_line - 1, len(cfg["songs"]) + len(cfg["searches"]), line)
            artist, title = (x.replace("’", "'").replace("‘", "'") for x in parse_song_line(line))
            ckey = _norm(line) + "|" + cfg["market"] + "|2"       # |2: smarter search (v1.4.1), old misses retried
            hit = cache[kind].get(ckey)
            fresh = hit and time.time() - hit.get("time", 0) < (CACHE_DAYS if hit.get("track") else 7) * 86400
            if fresh:
                best = hit.get("track")
            else:
                best, best_score = None, 0
                lead = re.split(r"\s+(?:feat\.?|featuring|ft\.?|with|&|x)\s+", artist, maxsplit=1, flags=re.I)[0]
                plain = _plain_title(title) or title                  # "(Remastered)" and the like left out
                if yt:
                    queries = [f"{title} {artist}", f"{plain} {lead}", plain]
                else:
                    queries = [f'track:"{plain.replace(chr(34), "")}" artist:"{lead.replace(chr(34), "")}"',
                               f"{plain} {lead}",
                               plain]                                 # last try: title only, artist checked below
                queries = list(dict.fromkeys(q for q in queries if q.strip()))
                for q in queries:
                    if yt:
                        found = yt.search_songs(q, 20)
                    else:
                        params = {"q": q, "type": "track", "limit": 10}
                        if cfg["market"]:
                            params["market"] = cfg["market"]
                        found = ((sp.call("GET", "/search", params=params) or {}).get("tracks") or {}).get("items") or []
                    for t in found:
                        if t and t.get("uri") and t.get("is_playable") is not False:
                            sc = max(song_match_score(t, artist, title, cfg["skip_explicit"]),   # "Song - Artist" too
                                     song_match_score(t, title, artist, cfg["skip_explicit"]) - 1)
                            if sc > best_score:
                                best, best_score = t, sc
                    if best_score >= 45:                       # exact title and artist: good enough
                        break
                if best:
                    best = {"uri": best["uri"], "name": best.get("name", ""),
                            "artists": [{"name": a.get("name", "")} for a in best.get("artists") or []]}
                cache[kind][ckey] = {"time": time.time(), "track": best}
            if not best:
                cfg["_missing"].append(line)
                continue
            if best["uri"] in seen_ids:
                continue                                       # listed twice
            seen_ids.add(best["uri"])
            listed_tracks.append(best)
            names = [a.get("name", "") for a in best.get("artists") or []]
            picked.append({"uri": best["uri"], "label": f"{best['name']} - {', '.join(names)}", "pinned": True})
        _cache_save(cache)
        where_ = "YouTube Music" if yt else "Spotify"
        say(f"  Song list: found {len(cfg['songs']) - len(cfg['_missing'])} of {len(cfg['songs'])} songs on {where_}" +
            (f"; not found: {'; '.join(cfg['_missing'])}" if cfg["_missing"] else ""), quiet)

    def static_reason(t, must):
        """Checks that don't depend on what was picked already. None = the song qualifies."""
        if not t or not t.get("uri"):
            return "empty"
        if t.get("is_playable") is False:
            return "not playable in your country"
        artists = [a.get("name", "") for a in t.get("artists") or []]
        name = t.get("name", "")
        minutes = (t.get("duration_ms") or 0) / 60000
        text = (name + " " + " ".join(artists)).lower()
        if must and must not in {_norm(a) for a in artists} and \
                not (t.get("_loose_artist") and must in {artist_base(a) for a in artists}):
            return "other artist"
        if cfg["originals_only"] and (not is_original(name) or t.get("_album_type") == "compilation"):
            return "not the original version"
        if cfg["skip_explicit"] and t.get("explicit"):
            return "explicit"
        if not (cfg["min_minutes"] <= minutes <= cfg["max_minutes"]):
            return "too short/long"
        if any(w in text for w in banned):
            return "blocked word"
        return None

    def song_key(t):
        artists = [a.get("name", "") for a in t.get("artists") or []]
        lead = artist_base(artists[0]) if artists else ""
        return (t.get("name", "").lower().split(" - ")[0].split(" (")[0].strip(), lead)

    def bases(t):
        """Every credited artist, with "& His Orchestra", "with ...", "feat. ..." removed, so duets
        and band variants count toward the same artist's limit."""
        return {artist_base(a.get("name", "")) for a in t.get("artists") or [] if a.get("name")}

    for t in listed_tracks:                               # the mix won't add another copy of a listed song
        seen_songs.add(song_key(t))
        for b in bases(t):
            per_artist[b] = per_artist.get(b, 0) + 1

    def consider(t, must, why):
        """Adds the track if it passes every check; otherwise counts why it was skipped."""
        reason = static_reason(t, must)
        if not reason:
            if t["uri"] in seen_ids or song_key(t) in seen_songs:
                reason = "duplicate"
            elif any(per_artist.get(b, 0) >= cfg["max_per_artist"] for b in bases(t)):
                reason = "artist limit reached"
        if not reason:
            artists = [a.get("name", "") for a in t.get("artists") or []]
            seen_ids.add(t["uri"]); seen_songs.add(song_key(t))
            for b in bases(t):
                per_artist[b] = per_artist.get(b, 0) + 1
            picked.append({"uri": t["uri"], "label": f"{t.get('name', '')} - {', '.join(artists)}",
                           "pinned": False})
            return True
        why[reason] = why.get(reason, 0) + 1
        return False

    def skipped_text(why):
        return ", ".join(f"{n} {r}" for r, n in sorted(why.items(), key=lambda x: -x[1]))

    for qi, query in enumerate(cfg["searches"], 1):
        if progress:
            progress(qi, len(cfg["searches"]), query)
        # Spotify's artist: search is loose ("NINA" also finds Nena and Nina Simone):
        # keep only songs that really credit that artist
        must = required_artist(query) if cfg["exact_artist"] else None
        why, got = {}, 0

        # 1) the artist's own discography (complete), when the search is just an artist
        name = pure_artist(query) if cfg["source"] == "discography" else None
        if name:
            try:
                seen_here = set()

                def usable(t, must=must):
                    """A song that could still be picked (counted once per song)."""
                    if static_reason(t, must) or t["uri"] in seen_ids or song_key(t) in seen_songs:
                        return False
                    k = song_key(t)
                    if k in seen_here:
                        return False
                    seen_here.add(k)
                    return True

                need = min(cfg["max_per_artist"], cfg["max_tracks"])
                if yt:
                    tracks, info = yt.discography(name, cfg, need=need, usable=usable)
                else:
                    tracks, info = discography(sp, name, cfg, need=need, usable=usable, cache=cache)
                order = list(tracks)
                if cfg["shuffle"]:
                    random.shuffle(order)                      # a fresh mix from the whole catalog
                for t in order:
                    got += consider(t, must, why)
                note = f"; skipped: {skipped_text(why)}" if why else ""
                listed = "saved album list" if info["cached"] else "new album list"
                say(f"  '{query}': {got} new tracks (discography: opened {info['albums']} of "
                    f"{info['albums_total']} albums/singles, {len(tracks)} tracks read, "
                    f"{info['usable']} usable; {listed}, {info['list_pages']} list pages fetched{note})", quiet)
                continue
            except (SpotPStopped, SpotPPaused):
                raise
            except SpotPError as e:
                say(f"  '{query}': discography not available ({str(e)[:120]}), using search instead", quiet)
                why, got = {}, 0

        # 2) YouTube Music: one song search
        if yt:
            items = yt.search_songs(query, cfg["results_per_search"])
            for t in items:
                got += consider(t, must, why)
            note = f"; skipped: {skipped_text(why)}" if why else ""
            say(f"  '{query}': {got} new tracks (YouTube Music search: checked {len(items)} songs{note})", quiet)
            continue

        # 2) Spotify search, page by page
        offset, checked, pages, total = 0, 0, 0, None
        while offset < cfg["results_per_search"] and pages < 60:
            params = {"q": query, "type": "track", "limit": SEARCH_PAGE, "offset": offset}
            if cfg["market"]:
                params["market"] = cfg["market"]               # e.g. "US": only songs playable there
            data = sp.call("GET", "/search", params=params)
            block = (data or {}).get("tracks") or {}
            items = block.get("items") or []
            pages += 1
            if not items:
                break                                          # Spotify has nothing more
            checked += len(items)
            # Spotify may send fewer songs per page than asked (5 instead of 10), so move on by
            # what actually came back instead of assuming the end was reached
            offset += len(items)
            for t in items:
                got += consider(t, must, why)
            total = block.get("total")
            if isinstance(total, int) and offset >= total:
                break                                          # that was everything Spotify has
        note = f"; skipped: {skipped_text(why)}" if why else ""
        say(f"  '{query}': {got} new tracks (search: checked {checked} results in {pages} pages, "
            f"Spotify total {total if total is not None else '?'}{note})", quiet)

    pinned = [p for p in picked if p["pinned"]]
    found = [p for p in picked if not p["pinned"]]
    if cfg["shuffle"]:
        random.shuffle(found)
    return (pinned + found)[:max(cfg["max_tracks"], len(pinned))]   # listed songs always fit


def _remember(key, pid):
    state = read_json(STATE_FILE, {})
    if not isinstance(state, dict):
        state = {}
    state[key] = pid
    write_json(STATE_FILE, state)


def find_or_create_playlist(sp, cfg, me):
    state = read_json(STATE_FILE, {})
    pid = state.get(cfg["_key"]) if isinstance(state, dict) else None
    if pid:
        try:
            pl = sp.call("GET", f"/playlists/{pid}", params={"fields": "id,owner(id),name"})
            if pl and (pl.get("owner") or {}).get("id") == me:
                return pid, False
        except SpotPError:
            pass   # deleted or not yours any more: make a new one
    # look through your own playlists for one with the same name
    url = "/me/playlists?limit=50"
    while url:
        page = sp.call("GET", url)
        for pl in (page or {}).get("items") or []:
            if pl and pl.get("name") == cfg["playlist_name"] and (pl.get("owner") or {}).get("id") == me:
                _remember(cfg["_key"], pl["id"])
                return pl["id"], False
        url = (page or {}).get("next")
    pl = sp.call("POST", "/me/playlists", json={"name": cfg["playlist_name"], "public": bool(cfg["public"]),
                                                  "description": cfg["description"][:300]})
    _remember(cfg["_key"], pl["id"])
    return pl["id"], True


def upload_cover(sp, pid, cfg, quiet=False):
    if not cfg["cover_image"]:
        return
    path = cfg["cover_image"]
    if not os.path.isabs(path):
        # relative to the playlist file first, then to the SpotP folder
        cands = [os.path.join(cfg["_dir"], path), os.path.join(DATA, path), os.path.join(HERE, path)]
        path = next((c for c in cands if os.path.isfile(c)), cands[0])
    if not os.path.isfile(path):
        say(f"  Cover skipped: {cfg['cover_image']} not found.", quiet)
        return
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"\xff\xd8"):
        say("  Cover skipped: Spotify only accepts JPEG pictures (.jpg).", quiet)
        return
    b64 = base64.b64encode(data)
    if len(b64) > 256 * 1024:
        say("  Cover skipped: the picture must be under about 190 KB.", quiet)
        return
    sp.call("PUT", f"/playlists/{pid}/images", data=b64, headers={"Content-Type": "image/jpeg"})
    say("  Cover picture uploaded.", quiet)


# --------------------------------------------------------------- public API --
def connect(force_login=False, allow_login=True, quiet=False):
    """Sign in (or reuse the saved sign-in) and return a Spotify session."""
    settings = load_settings()
    return Spotify(settings, get_token(settings, force_login=force_login, allow_login=allow_login),
                   allow_login=allow_login, quiet=quiet)


def find_albums(sp, query, market=""):
    """Albums matching a game or movie name, for the soundtrack maker. One or two Spotify calls."""
    def search(q):
        params = {"q": q, "type": "album", "limit": SEARCH_PAGE}
        if market:
            params["market"] = market
        return ((sp.call("GET", "/search", params=params) or {}).get("albums") or {}).get("items") or []
    q = " ".join(str(query).split())[:120]
    items = search(q)
    if len(items) < 3 and "soundtrack" not in q.lower():
        items += search(q + " soundtrack")
    out, seen = [], set()
    for a in items:
        if not a or not a.get("id") or a["id"] in seen:
            continue
        seen.add(a["id"])
        imgs = sorted(a.get("images") or [], key=lambda i: i.get("width") or 999)
        out.append({"id": a["id"], "name": a.get("name", ""), "service": "spotify",
                    "artist": ", ".join(x.get("name", "") for x in a.get("artists") or []),
                    "year": str(a.get("release_date") or "")[:4], "tracks": a.get("total_tracks"),
                    "type": a.get("album_type", ""),
                    "image": next((i["url"] for i in imgs if (i.get("width") or 0) >= 60), imgs[0]["url"] if imgs else "")})
    return out


def find_albums_youtube(ytm, query):
    """The same on YouTube Music."""
    res = ytm.search(" ".join(str(query).split())[:120], filter="albums", limit=20) or []
    out = []
    for a in res:
        if not a.get("browseId"):
            continue
        thumbs = sorted(a.get("thumbnails") or [], key=lambda i: i.get("width") or 999)
        out.append({"id": a["browseId"], "name": a.get("title", ""), "service": "youtube",
                    "artist": ", ".join(x.get("name", "") for x in a.get("artists") or [] if x),
                    "year": str(a.get("year") or ""), "tracks": None, "type": str(a.get("type") or "").lower(),
                    "image": thumbs[0]["url"] if thumbs else ""})
    return out[:12]


# ---------- MusicBrainz: free music database, for soundtrack tracklists (licensed game songs)
MB_API = "https://musicbrainz.org/ws/2"
MB_AGENT = "SpotP/1.5 ( https://antiripple.github.io/apps/spotp.html )"   # MusicBrainz asks apps to name themselves
_mb_last = [0.0]


def _mb_get(path, params):
    """One MusicBrainz request. They allow about 1 per second, so SpotP waits between calls."""
    wait = _mb_last[0] + 1.1 - time.time()
    if wait > 0:
        time.sleep(wait)
    try:
        r = requests.get(MB_API + path, params=dict(params, fmt="json"),
                         headers={"User-Agent": MB_AGENT, "Accept": "application/json"}, timeout=20)
    except requests.RequestException:
        raise SpotPError("Can't reach MusicBrainz right now. Check your internet and try again.")
    finally:
        _mb_last[0] = time.time()
    if r.status_code == 503:
        raise SpotPError("MusicBrainz is busy. Wait a few seconds and try again.")
    if not r.ok:
        raise SpotPError(f"MusicBrainz answered with an error ({r.status_code}). Try again later.")
    return r.json()


def _mb_credit(credits):
    """'Unkle feat. Nick Cave' from MusicBrainz's artist-credit list."""
    return "".join(f"{c.get('name') or (c.get('artist') or {}).get('name', '')}{c.get('joinphrase', '')}"
                   for c in credits or []).strip()


def mb_find(query):
    """Soundtrack releases on MusicBrainz matching a game or movie name, best first."""
    q = re.sub(r'[+\-&|!(){}\[\]^"~*?:\\/]', " ", " ".join(str(query).split()))[:120].strip()
    if not q:
        return []
    found = (_mb_get("/release/", {"query": f"({q}) AND secondarytype:soundtrack", "limit": 25}) or {}).get("releases") or []
    if not found:
        found = (_mb_get("/release/", {"query": q, "limit": 25}) or {}).get("releases") or []
    out, seen = [], set()
    for r in found:
        tracks = r.get("track-count") or sum(m.get("track-count") or 0 for m in r.get("media") or [])
        artist = _mb_credit(r.get("artist-credit"))
        key = (_norm(r.get("title", "")), _norm(artist), tracks)
        if not r.get("id") or not tracks or key in seen:        # the same album in several editions: once
            continue
        seen.add(key)
        out.append({"id": r["id"], "name": r.get("title", ""), "artist": artist,
                    "year": str(r.get("date") or "")[:4], "tracks": tracks})
    return out[:8]


def mb_tracklist(release_id):
    """The songs of one MusicBrainz release as 'Artist - Song' lines, in order."""
    rid = str(release_id or "")
    if not re.fullmatch(r"[0-9a-f-]{36}", rid):
        raise SpotPError("That tracklist can't be found.")
    rel = _mb_get(f"/release/{rid}", {"inc": "recordings artist-credits"}) or {}
    album_artist = _mb_credit(rel.get("artist-credit"))
    lines = []
    for m in rel.get("media") or []:
        for t in m.get("tracks") or []:
            title = (t.get("title") or (t.get("recording") or {}).get("title") or "").strip()
            artist = (_mb_credit(t.get("artist-credit")) or _mb_credit((t.get("recording") or {}).get("artist-credit"))
                      or album_artist)
            if title and artist and artist.casefold() != "various artists":
                lines.append(f"{artist} - {title}")
    return {"name": rel.get("title", ""), "lines": list(dict.fromkeys(lines))}


def build(playlist, dry_run=False, sp=None, quiet=False, allow_login=True, progress=None, stop=None):
    """Build or refresh one playlist. `playlist` is a name in playlists\\ ('MyMix') or a path to a .json.

    Returns {"name", "id", "url", "embed_url", "tracks", "created", "dry_run", "picked"}.
    Raises SpotPError with a plain-words message if something goes wrong.
    `stop`: optional callable; when it returns True while songs are being collected, SpotP stops
    (SpotPStopped) without changing the playlist. Writing to Spotify itself is never cut halfway.
    """
    cfg = load_playlist(playlist)
    if cfg["service"] == "youtube":
        return build_youtube(cfg, dry_run=dry_run, quiet=quiet, progress=progress, stop=stop)
    sp = sp or connect(allow_login=allow_login, quiet=quiet)
    me = sp.call("GET", "/me")["id"]
    say(f"Building '{cfg['playlist_name']}'...", quiet)

    sp.stop = stop
    try:
        tracks = collect_tracks(sp, cfg, quiet, progress)
    finally:
        sp.stop = None
    if not tracks:
        raise SpotPError(f"No tracks found for {cfg['_key']}. Try broader searches.")
    say(f"Picked {len(tracks)} tracks.", quiet)
    result = {"name": cfg["playlist_name"], "id": None, "url": None, "embed_url": None,
              "tracks": len(tracks), "created": False, "dry_run": dry_run, "service": "spotify",
              "picked": [t["label"] for t in tracks], "failed": 0,
              "missing": cfg.get("_missing", []), "listed": len(cfg["songs"]) + len(cfg["albums"]),
              "kind": cfg["kind"]}
    if dry_run:
        for i, t in enumerate(tracks, 1):
            say(f"  {i:3}. {t['label']}", quiet)
        say("Dry run: nothing was changed in your Spotify.", quiet)
        return result

    pid, created = find_or_create_playlist(sp, cfg, me)
    uris = [t["uri"] for t in tracks]
    sp.call("PUT", f"/playlists/{pid}/items", json={"uris": uris[:CHUNK]})          # replace everything
    for i in range(CHUNK, len(uris), CHUNK):
        sp.call("POST", f"/playlists/{pid}/items", json={"uris": uris[i:i + CHUNK]})
    stamp = datetime.now().strftime("%b %d, %Y")
    desc = (cfg["description"] + f" Updated {stamp}.").strip()[:300]
    sp.call("PUT", f"/playlists/{pid}", json={"name": cfg["playlist_name"], "description": desc,
                                              "public": bool(cfg["public"])})
    if created:
        upload_cover(sp, pid, cfg, quiet)
    url = f"https://open.spotify.com/playlist/{pid}"
    say(("Created" if created else "Refreshed") + f" '{cfg['playlist_name']}' with {len(uris)} tracks:", quiet)
    say(f"  {url}", quiet)
    result.update(id=pid, url=url, embed_url=f"https://open.spotify.com/embed/playlist/{pid}", created=created)
    return result


# ------------------------------------------------------------ YouTube Music --
# Playlists made straight on YouTube Music (no Spotify needed). Songs are picked from YouTube
# Music's own catalog with the same rules as Spotify playlists, then written with ytmusicapi.
YT_PREFIX = "yt:"         # playlist_state.json key for a YouTube Music playlist
YT_GAP = 0.3              # seconds between YouTube Music requests


def _yt_dur(t):
    secs = t.get("duration_seconds")
    if not secs and t.get("duration"):
        try:
            parts = [int(x) for x in str(t["duration"]).split(":")]
            secs = sum(v * 60 ** i for i, v in enumerate(reversed(parts)))
        except ValueError:
            secs = None
    return int(secs * 1000) if secs else 180000          # unknown length: treat as a normal song


def _yt_track(t, fallback_artists=None, album_type=None):
    """A YouTube Music song in the same shape as a Spotify track, so the same checks apply."""
    vid = t.get("videoId")
    if not vid:
        return None
    arts = [{"name": a.get("name", "")} for a in (t.get("artists") or fallback_artists or []) if a and a.get("name")]
    k = {"uri": "yt:" + vid, "name": t.get("title") or "", "artists": arts, "duration_ms": _yt_dur(t),
         "_loose_artist": True, "_album_type": album_type}
    if t.get("isExplicit"):
        k["explicit"] = True
    if t.get("isAvailable") is False:
        k["is_playable"] = False
    return k


def _yt_query(query):
    """'artist:"Nova Harbor" genre:jazz' -> 'Nova Harbor jazz' (YouTube Music has no filters)."""
    q = re.sub(r'\b[a-z]+:\s*"([^"]*)"', r"\1", str(query), flags=re.I)
    q = re.sub(r"\b[a-z]+:(\S+)", r"\1", q, flags=re.I)
    return " ".join(q.split())


class YTSource:
    """Reads artists, albums and songs from YouTube Music, with the same cache as Spotify."""

    def __init__(self, ytm, cache, stop=None, quiet=False):
        self.ytm, self.c, self.stop, self.quiet, self.last = ytm, cache, stop, quiet, 0.0

    def _call(self, fn, *a, **kw):
        if self.stop and self.stop():
            raise SpotPStopped("Stopped. Your playlist on YouTube Music wasn't changed.")
        gap = YT_GAP - (time.time() - self.last)
        if gap > 0:
            time.sleep(gap)
        self.last = time.time()
        try:
            return fn(*a, **kw)
        except Exception as e:                                 # network, sign-in, YouTube changes
            raise SpotPError(f"YouTube Music didn't answer ({str(e)[:150]}).")

    def _fresh(self, kind, key):
        hit = self.c[kind].get(key)
        if hit and time.time() - hit.get("time", 0) < CACHE_DAYS * 86400:
            hit["time_used"] = time.time()
            return hit
        return None

    def find_artist(self, name):
        key = _norm(name)
        hit = self._fresh("yt_artists", key)
        if hit:
            return {"id": hit["id"], "name": hit["name"]} if hit.get("id") else None
        res = self._call(self.ytm.search, name.replace('"', ""), filter="artists", limit=10) or []
        best = next((r for r in res if r.get("browseId") and _norm(r.get("artist") or r.get("title") or "") == key), None)
        self.c["yt_artists"][key] = {"time": time.time(), "id": (best or {}).get("browseId"),
                                     "name": (best or {}).get("artist") or (best or {}).get("title")}
        return {"id": best["browseId"], "name": self.c["yt_artists"][key]["name"]} if best else None

    def albums(self, artist_id):
        """(albums, cached). Albums and singles, the full lists."""
        hit = self._fresh("yt_albums", artist_id)
        if hit:
            return hit["albums"], True
        a = self._call(self.ytm.get_artist, artist_id) or {}
        out, seen = [], set()
        for kind, typ in (("albums", "album"), ("singles", "single")):
            sec = a.get(kind) or {}
            items = sec.get("results") or []
            if sec.get("browseId") and sec.get("params"):      # "more" button: the whole list
                try:
                    items = self._call(self.ytm.get_artist_albums, sec["browseId"], sec["params"], limit=None) or items
                except SpotPStopped:
                    raise
                except SpotPError:
                    pass                                       # keep the top ones
            for it in items:
                bid = it.get("browseId")
                if bid and bid not in seen:
                    seen.add(bid)
                    kind_name = str(it.get("type") or "").lower()
                    out.append({"id": bid, "name": it.get("title") or "",
                                "album_type": "compilation" if "compilation" in kind_name else typ})
        self.c["yt_albums"][artist_id] = {"time": time.time(), "albums": out}
        return out, False

    def album_tracks(self, bid, album_type=None):
        hit = self._fresh("yt_tracks", bid)
        if hit:
            return [dict(t) for t in hit["items"]]
        al = self._call(self.ytm.get_album, bid) or {}
        if "compilation" in str(al.get("type") or "").lower():
            album_type = "compilation"
        keep = [k for k in (_yt_track(t, al.get("artists"), album_type) for t in al.get("tracks") or []) if k]
        self.c["yt_tracks"][bid] = {"time": time.time(), "items": keep}
        return [dict(t) for t in keep]

    def discography(self, name, cfg, need=None, usable=None):
        artist = self.find_artist(name)
        if not artist:
            raise SpotPError(f"YouTube Music has no artist named exactly '{name}'.")
        albums, cached = self.albums(artist["id"])
        usable = usable or (lambda t: True)
        want = max(8, (need or 0) * 3)
        rank = {"album": 0, "single": 0, "compilation": 1}
        todo = list(albums)
        if cfg["shuffle"]:
            random.shuffle(todo)
        todo.sort(key=lambda a: rank.get(a.get("album_type"), 2))
        if cfg["shuffle"]:                                     # read-before albums first, plus one new
            known = [a for a in todo if a["id"] in self.c["yt_tracks"]]
            new = [a for a in todo if a["id"] not in self.c["yt_tracks"]]
            todo = new[:1] + known + new[1:]
        tracks, good, opened = [], 0, 0
        while todo and (opened < MAX_ALBUMS or (not good and opened < 2 * MAX_ALBUMS)) and good < want:
            al = todo.pop(0)
            if cfg["originals_only"] and re.search(_NOT_ORIGINAL_ALBUM, al.get("name", "")):
                continue
            for t in self.album_tracks(al["id"], al.get("album_type")):
                tracks.append(t)
                good += bool(usable(t))
            opened += 1
        return tracks, {"artist": artist["name"], "albums": opened, "albums_total": len(albums), "usable": good,
                        "list_pages": 0 if cached else 1, "cached": cached}

    def search_songs(self, query, limit):
        res = self._call(self.ytm.search, _yt_query(query), filter="songs", limit=max(20, min(int(limit), 100))) or []
        return [k for k in (_yt_track(t) for t in res) if k]


def _yt_ok(res):
    return ("SUCCEEDED" in str(res.get("status", "")).upper()) if isinstance(res, dict) else bool(res)


def build_youtube(cfg, dry_run=False, quiet=False, progress=None, stop=None):
    """build() for a playlist whose service is YouTube Music. Same result keys as build()."""
    import SpotP_YTM                                           # only needed for YouTube Music playlists
    try:
        ytm = SpotP_YTM.connect()
    except SpotP_YTM.YTMError as e:
        raise SpotPError(str(e).replace("Run:  python SpotP_YTM.py --setup",
                                        "Open the YouTube Music page in SpotP and connect it."))
    say(f"Building '{cfg['playlist_name']}' on YouTube Music...", quiet)
    cache = _cache_load()
    src = YTSource(ytm, cache, stop=stop, quiet=quiet)
    try:
        tracks = collect_tracks(None, cfg, quiet, progress, yt=src)
    finally:
        _cache_save(cache)
    if not tracks:
        raise SpotPError(f"No songs found on YouTube Music for {cfg['_key']}. Check the artist names.")
    say(f"Picked {len(tracks)} tracks.", quiet)
    result = {"name": cfg["playlist_name"], "id": None, "url": None, "embed_url": None, "tracks": len(tracks),
              "created": False, "dry_run": dry_run, "service": "youtube",
              "picked": [t["label"] for t in tracks], "failed": 0,
              "missing": cfg.get("_missing", []), "listed": len(cfg["songs"]) + len(cfg["albums"]),
              "kind": cfg["kind"]}
    if dry_run:
        for i, t in enumerate(tracks, 1):
            say(f"  {i:3}. {t['label']}", quiet)
        say("Dry run: nothing was changed on YouTube Music.", quiet)
        return result

    vids = [t["uri"][3:] for t in tracks]
    stamp = datetime.now().strftime("%b %d, %Y")
    desc = (cfg["description"] + f" Updated {stamp}.").strip()[:300]
    privacy = "PUBLIC" if cfg["public"] else "PRIVATE"
    state = read_json(STATE_FILE, {})
    key = YT_PREFIX + cfg["_key"]
    pid = state.get(key) if isinstance(state, dict) else None
    current = None
    if pid:
        try:
            current = (ytm.get_playlist(pid, limit=None) or {}).get("tracks")
        except Exception:
            current = None                                     # deleted on YouTube Music: make it again
        if current is None:
            pid = None
    try:
        if not pid:
            pid = ytm.create_playlist(cfg["playlist_name"], desc, privacy_status=privacy)
            if not isinstance(pid, str) or not pid:
                raise SpotPError(f"YouTube Music didn't create '{cfg['playlist_name']}': {str(pid)[:150]}")
            _remember(key, pid)
            current, result["created"] = [], True
        # change only what's different: songs no longer picked go, new songs come in
        want, seen_now, drop = set(vids), set(), []
        for t in current:
            v = t.get("videoId")
            if t.get("setVideoId") and (v not in want or v in seen_now):
                drop.append({"videoId": v, "setVideoId": t["setVideoId"]})
            seen_now.add(v)
        for i in range(0, len(drop), 100):
            ytm.remove_playlist_items(pid, drop[i:i + 100])
        have = {t.get("videoId") for t in current} - {d["videoId"] for d in drop}
        add = [v for v in vids if v not in have]
        result["failed"] = SpotP_YTM._add(ytm, pid, add) if add else 0
        if not result["created"]:
            ytm.edit_playlist(pid, title=cfg["playlist_name"], description=desc, privacyStatus=privacy)
    except SpotPError:
        raise
    except Exception as e:
        raise SpotPError(f"YouTube Music refused the change ({str(e)[:150]}). Try again in a minute.")
    url = f"https://music.youtube.com/playlist?list={pid}"
    say(("Created" if result["created"] else "Refreshed") + f" '{cfg['playlist_name']}' on YouTube Music with "
        f"{len(vids) - result['failed']} songs" + (f" ({result['failed']} refused)" if result["failed"] else "") + ":", quiet)
    say(f"  {url}", quiet)
    result.update(id=pid, url=url, tracks=len(vids) - result["failed"])
    return result


def build_all(dry_run=False, quiet=False, allow_login=True):
    """Build every playlist in playlists\\. Returns {name: result or error message}."""
    names = list_playlists()
    if not names:
        raise SpotPError("No playlist files in the playlists folder. Copy playlists\\_template.json to start one.")
    sp, out = None, {}
    for n in names:
        try:
            if sp is None and load_playlist(n)["service"] == "spotify":
                sp = connect(allow_login=allow_login, quiet=quiet)    # only when a Spotify playlist needs it
            out[n] = build(n, dry_run=dry_run, sp=sp, quiet=quiet)
        except SpotPError as e:
            say(f"{n}: {e}", quiet)
            out[n] = str(e)
    return out


def saved_playlist_url(name, service="spotify"):
    """The link of a playlist SpotP already made (no Spotify call), or None."""
    state = read_json(STATE_FILE, {})
    if not isinstance(state, dict):
        return None
    if service == "youtube":
        pid = state.get(YT_PREFIX + name)
        return f"https://music.youtube.com/playlist?list={pid}" if pid else None
    pid = state.get(name)
    return f"https://open.spotify.com/playlist/{pid}" if pid else None


# ---------------------------------------------------------------------- CLI --
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    flags = {a for a in argv if a.startswith("--")}
    names = [a for a in argv if not a.startswith("--")]
    dry = "--dry-run" in flags
    unknown = flags - {"--dry-run", "--login", "--list"}
    if unknown:
        raise SpotPError("Unknown option " + ", ".join(sorted(unknown)) + ". Use --dry-run, --login or --list.")

    if "--list" in flags:
        found = list_playlists()
        print("Playlists:" if found else "No playlist files in the playlists folder.")
        for n in found:
            link = saved_playlist_url(n)
            print(f"  {n}" + (f"  ->  {link}" if link else "  (not made yet)"))
        return 0

    sp = connect(force_login="--login" in flags)
    print("Signed in to Spotify.")
    targets = names or list_playlists()
    if not targets:
        raise SpotPError("No playlist files in the playlists folder. Copy playlists\\_template.json to start one.")
    failed = 0
    for n in targets:
        try:
            build(n, dry_run=dry, sp=sp)
        except SpotPError as e:
            print(f"{n}: {e}")
            failed += 1
        print()
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
    except SpotPError as e:
        sys.exit(str(e))
    except requests.RequestException as e:
        sys.exit(f"Couldn't reach Spotify: {e}")
