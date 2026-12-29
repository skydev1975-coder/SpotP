# ==============================================================================
# SpotP_YTM - loads your SpotP backup into YouTube Music (and so into SimpMusic)
# Part of SpotP. Reads backups\SpotP_backup_latest.json made by SpotP_Backup.py,
# finds each song on YouTube Music and creates the playlists in your YouTube account.
# SimpMusic shows them once you sign in with the same Google account (README.md).
#
# Run:   python SpotP_YTM.py --setup               sign in to YouTube Music once (paste headers)
#        python SpotP_YTM.py --list                list playlists in the backup
#        python SpotP_YTM.py --dry-run             show the matches, change nothing
#        python SpotP_YTM.py                       copy every playlist in the backup
#        python SpotP_YTM.py "Liked Songs" Vibes   only these playlists (names in quotes)
#        add --public to make new playlists public, --file <backup.json> for an older backup
#        python SpotP_YTM.py --why "Umbrella"      show what YouTube finds for a song and why it matched or not
#
# Running it again only adds songs that are missing; it never deletes anything.
# Needs: Python 3.10+, pip install ytmusicapi
# ==============================================================================

import difflib
import json
import os
import re
import sys
import time
import unicodedata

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

HERE = SpotP_Profile.APP_DIR
DATA = SpotP_Profile.DATA_DIR
AUTH_FILE = os.path.join(DATA, "ytm_browser.json")          # your YouTube sign-in, never share it
STATE_FILE = os.path.join(DATA, "ytm_state.json")           # Spotify playlist -> YouTube playlist
CACHE_FILE = os.path.join(DATA, "ytm_cache.json")           # song matches, so re-runs are fast
LATEST = os.path.join(DATA, "backups", "SpotP_backup_latest.json")
ADD_CHUNK = 50
SEARCH_PAUSE = 0.3                                          # be gentle with YouTube
MIN_SCORE = 0.62


class YTMError(Exception):
    """A problem SpotP_YTM can explain in plain words."""


def say(msg, quiet=False):
    if not quiet:
        print(msg)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


# ------------------------------------------------------------- YouTube login --
def _ytmusicapi():
    if sys.version_info < (3, 10):
        raise YTMError("SpotP_YTM needs Python 3.10 or newer (ytmusicapi requires it).")
    try:
        import ytmusicapi
    except ImportError:
        raise YTMError("Install the YouTube Music helper first:  pip install ytmusicapi")
    return ytmusicapi


def setup():
    """Asks for the request headers copied from music.youtube.com and saves ytm_browser.json."""
    ytmusicapi = _ytmusicapi()
    print(__doc_setup__)
    try:
        ytmusicapi.setup(filepath=AUTH_FILE)
    except Exception as e:
        raise YTMError(f"Those headers didn't work ({str(e)[:150]}). Copy them again from a 'browse' request.\n"
                       "If no 'browse' request shows up, turn off uBlock Origin (or other blockers) for "
                       "music.youtube.com and reload the page.")
    print(f"\nSaved your YouTube Music sign-in to {os.path.basename(AUTH_FILE)}.")


__doc_setup__ = """
YouTube Music sign-in (once, lasts until you sign out of YouTube in that browser):
  0. Turn OFF uBlock Origin (or any ad/tracker blocker) for music.youtube.com first:
     click its icon > the big power button, then reload. With it on, the 'browse'
     request can be blocked or missing, so the headers can't be copied.
  1. Open https://music.youtube.com in Firefox or Chrome and make sure you're signed in.
  2. Press F12 and open the Network tab. Type  browse  in its filter box.
  3. Click Library (or scroll) so a request named 'browse' appears. Click it.
  4. Firefox: Headers tab > Request Headers > turn on 'Raw' > select all and copy.
     Chrome:  Headers tab > Request Headers > select everything from 'accept: */*' to the end and copy.
  5. Paste it below, then press Enter, then Ctrl+Z and Enter (Windows) to finish.
"""


def connect():
    ytmusicapi = _ytmusicapi()
    if not os.path.isfile(AUTH_FILE):
        raise YTMError("Not signed in to YouTube Music yet. Run:  python SpotP_YTM.py --setup")
    try:
        return ytmusicapi.YTMusic(AUTH_FILE)
    except requests.RequestException as e:
        raise YTMError(f"Couldn't reach YouTube Music. Check your internet and try again. ({str(e)[:120]})")
    except Exception as e:
        raise YTMError(f"YouTube Music sign-in file couldn't be used ({e}). Run --setup again.")


# ------------------------------------------------------------------ matching --
MATCH_VERSION = 3          # bump when matching changes: old cached matches are then redone
# Extra words that don't change which song it is ("Remastered", "Radio Edit", "feat. X")
_SAME_SONG = r"feat\.?|ft\.?|with |remaster|radio edit|single edit|album version|single version|original mix|radio mix|mono|stereo|re-recorded"
_NOISE = re.compile(r"\s*[\(\[][^)\]]*(" + _SAME_SONG + r")[^)\]]*[\)\]]", re.I)
_DASH = re.compile(r"\s+-\s+[^-]*(" + _SAME_SONG + r"|from )[^-]*$", re.I)
# Words that DO make it a different recording: both sides must agree on these
_KIND_WORDS = ("remix", "live", "acoustic", "instrumental", "cover", "karaoke", "slowed", "sped up", "nightcore", "remake",
               "extended")


def norm(s):
    """Lower-case, accents removed, any alphabet kept (Cyrillic, Japanese...), noise words dropped."""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()
    for _ in range(2):                                 # "Song (feat. X) - Remastered 2011"
        s = _DASH.sub("", _NOISE.sub("", s))
    s = re.sub(r"[^\w ]+", " ", s.replace("&", " and ")).replace("_", " ")
    return " ".join(s.split())


def _ratio(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    short, long_ = sorted((a, b), key=len)
    # "skeler vision" inside "runnin skeler vision" is NOT the same song: only count
    # containment when the shorter title is most of the longer one
    if (long_ + " ").startswith(short + " ") and len(short) >= 0.6 * len(long_):
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def _kinds(text):
    t = " " + norm(text) + " "
    return {w for w in _KIND_WORDS if f" {w} " in t}


_BRACKETS = re.compile(r"\s*[\(\[\{][^)\]\}]*[\)\]\}]")


def _parts(title):
    """'Song - Tag', 'Artist - Song', 'SONG // ARTIST', 'Song | Channel' -> the separate parts."""
    return [p for p in re.split(r"\s+(?:[-–—]|//|\|)\s+", str(title)) if p.strip()]


def _variants(text):
    """The text with and without its (brackets): 'Exile (Skeler Remix)' -> both."""
    out = [text]
    bare = _BRACKETS.sub("", str(text)).strip()
    if bare and bare != text:
        out.append(bare)
    return out


def title_score(sp_title, yt_title):
    # Spotify puts version tags after a dash ("Runnin' - Skeler Vision"): the song name is the first
    # part. YouTube videos are often "Artist - Song" or "SONG // ARTIST [OFFICIAL]": try every part.
    # Versions (remix, live...) are checked separately in score(), so brackets may be dropped here.
    sp_parts = _parts(sp_title)
    sp_name = sp_parts[0] if sp_parts else sp_title
    cands = []
    for c in [yt_title] + _parts(yt_title):
        cands += _variants(c)
    return max(_ratio(n, c) for n in _variants(sp_name) for c in cands)


def _yt_kinds(sp_title, yt_title, sp_artists):
    """Versions named in the YouTube title. 'Enya - Exile (Skeler Remix)' for Skeler's 'Exile':
    Spotify often lists an artist's own remix under the plain title, so that remix counts as the same."""
    kinds = _kinds(yt_title)
    if "remix" in kinds and "remix" not in _kinds(sp_title):
        t = " " + norm(yt_title) + " "
        if any(norm(a) and f" {norm(a)} remix " in t for a in sp_artists):
            kinds.discard("remix")
    return kinds


def score(track, result):
    """0..1: how sure we are that a YouTube result is the Spotify song."""
    return score_details(track, result)["score"]


def score_details(track, result):
    """The score and the parts it's made of (used by --why)."""
    title = result.get("title", "")
    t = title_score(track["title"], title)
    yt_artists = " ".join(a.get("name", "") for a in result.get("artists") or [] if a)
    sp_artists = track.get("artists") or []
    a = max([_ratio(x, yt_artists) for x in sp_artists] or [0.0])
    where = " " + norm(yt_artists + " " + title) + " "
    if any(norm(x) and f" {norm(x)} " in where for x in sp_artists):
        a = max(a, 0.95)                               # artist named in the credits or the video title
    s = 0.6 * t + 0.4 * a
    notes = []
    if a < 0.5:
        s -= 0.3                                       # right title, wrong artist: a different song
        notes.append("wrong artist -0.30")
    if t < 0.75:
        s -= 0.3                                       # "In My System" vs "On My Knees": not the same song
        notes.append("title too different -0.30")
    k_sp, k_yt = _kinds(track["title"]), _yt_kinds(track["title"], title, sp_artists)
    if k_sp != k_yt:
        s -= 0.5                                       # remix vs original, live vs studio...
        notes.append(f"version differs {sorted(k_sp)} vs {sorted(k_yt)} -0.50")
    want, got = (track.get("duration_ms") or 0) / 1000, result.get("duration_seconds") or 0
    if want and got:
        diff = abs(want - got)
        adj = 0.05 if diff <= 3 else (-0.25 if diff > 30 else -0.08 * (diff / 30))
        s += adj
        notes.append(f"length {int(want)}s vs {int(got)}s {adj:+.2f}")
    elif want:
        notes.append("no length on YouTube")
    return {"score": s, "title": t, "artist": a, "notes": notes}


def why(text, file=None, ytm=None):
    """Prints what YouTube Music returns for songs whose title contains `text`, with scores."""
    data, _ = load_backup(file)
    want = text.casefold()
    hits, seen = [], set()
    for pl in data["playlists"]:
        for t in pl.get("tracks") or []:
            k = track_key(t)
            if want in t["title"].casefold() and k not in seen:
                seen.add(k)
                hits.append(t)
    if not hits:
        raise YTMError(f"No song in the backup has '{text}' in its title.")
    ytm = ytm or connect()
    for t in hits[:3]:
        query = f"{t['title']} {(t.get('artists') or [''])[0]}".strip()
        print(f"\n=== {t['title']} - {', '.join(t.get('artists') or [])} ({int((t.get('duration_ms') or 0)/1000)}s)")
        print(f"    search: {query}")
        for flt in ("songs", "videos"):
            try:
                results = ytm.search(query, filter=flt, limit=10) or []
            except Exception as e:
                print(f"  [{flt}] search failed: {e}")
                continue
            print(f"  [{flt}] {len(results)} results")
            for r in results[:8]:
                if not r or not r.get("videoId"):
                    continue
                d = score_details(t, r)
                mark = "MATCH" if d["score"] >= MIN_SCORE else "     "
                arts = ", ".join(a.get("name", "") for a in r.get("artists") or [] if a)
                print(f"    {mark} {d['score']:5.2f}  t={d['title']:.2f} a={d['artist']:.2f}  "
                      f"{r.get('title', '')} | {arts} | {r.get('duration_seconds') or '?'}s | {r['videoId']}")
                for n in d["notes"]:
                    print(f"                 {n}")
            time.sleep(SEARCH_PAUSE)
    if len(hits) > 3:
        print(f"\n({len(hits) - 3} more songs contain '{text}'; use a longer name to pick one.)")


def track_key(t):
    return t.get("uri") or ("local:" + norm(t["title"]) + "|" + norm(" ".join(t.get("artists") or [])))


def find_song(ytm, track, cache):
    """videoId of the best YouTube Music match, or None. Uses and fills the cache."""
    key = track_key(track)
    if key in cache:
        return cache[key] or None
    query = f"{track['title']} {(track.get('artists') or [''])[0]}".strip()
    best, best_s, errored = None, 0.0, False
    for flt, bonus in (("songs", 0.0), ("videos", -0.05)):     # official audio first, then music videos
        try:
            results = ytm.search(query, filter=flt, limit=10) or []
        except requests.RequestException as e:
            raise YTMError(f"Lost the connection to YouTube Music. Run it again to carry on. ({str(e)[:120]})")
        except Exception as e:
            msg = str(e).lower()
            if "auth" in msg or "401" in msg or "sign in" in msg:
                raise YTMError("YouTube Music refused the sign-in. Run  python SpotP_YTM.py --setup  again.")
            results, errored = [], True
        time.sleep(SEARCH_PAUSE)
        for r in results[:10]:
            if not r or not r.get("videoId"):
                continue
            s = score(track, r) + bonus
            if s > best_s:
                best, best_s = r["videoId"], s
        if best_s >= MIN_SCORE + 0.1:          # confident already, skip the video search
            break
    vid = best if best_s >= MIN_SCORE else None
    if vid or not errored:                 # don't remember "not found" when YouTube had a hiccup
        cache[key] = vid or ""
    return vid


# ---------------------------------------------------------------- playlists --
def load_backup(path=None):
    path = path or LATEST
    if not os.path.isfile(path):
        raise YTMError("No backup found. Run  python SpotP_Backup.py  first.")
    data = read_json(path, None)
    if not isinstance(data, dict) or "playlists" not in data:
        raise YTMError(f"{os.path.basename(path)} isn't a SpotP backup.")
    return data, path


def yt_title(pl):
    return "Liked Songs (from Spotify)" if pl.get("liked_songs") else pl["name"]


def _existing_ids(ytm, pid):
    try:
        got = ytm.get_playlist(pid, limit=None) or {}
    except Exception:
        return None                                    # deleted or not reachable
    return {t.get("videoId") for t in got.get("tracks") or [] if t and t.get("videoId")}


def _ok(res):
    if isinstance(res, dict):
        return "SUCCEEDED" in str(res.get("status", "")).upper()
    return bool(res)


def _add(ytm, pid, vids):
    failed = 0
    for i in range(0, len(vids), ADD_CHUNK):
        chunk = vids[i:i + ADD_CHUNK]
        try:
            res = ytm.add_playlist_items(pid, chunk, duplicates=False)
        except Exception:
            res = None
        if not _ok(res):                               # one bad song can fail the batch: go one by one
            for v in chunk:
                try:
                    if not _ok(ytm.add_playlist_items(pid, [v], duplicates=False)):
                        failed += 1
                except Exception:
                    failed += 1
    return failed


def import_backup(names=None, file=None, dry_run=False, public=False, quiet=False, ytm=None, progress=None, ids=None):
    """Copy playlists from a SpotP backup to YouTube Music.

    Returns {playlist name: {"youtube_id", "url", "found", "not_found", "added", "failed"}}.
    progress(done, total, text) is called for every song; it may raise YTMError to stop.
    """
    data, path = load_backup(file)
    pls = [p for p in data["playlists"] if p.get("tracks")]
    if ids:                                            # exact picks (names can repeat: "My top tracks" x3)
        wanted_ids = {str(i) for i in ids}
        missing = wanted_ids - {str(p["id"]) for p in pls}
        if missing:
            raise YTMError("Some picked playlists aren't in the backup (or are empty). Make a new backup and try again.")
        pls = [p for p in pls if str(p["id"]) in wanted_ids]
    elif names:
        wanted = {n.lower() for n in names}
        missing = wanted - {p["name"].lower() for p in pls}
        if missing:
            raise YTMError("Not in the backup (or empty): " + ", ".join(sorted(missing)) + ". Use --list.")
        pls = [p for p in pls if p["name"].lower() in wanted]
    if not pls:
        raise YTMError("The backup has no playlists with songs.")
    ytm = ytm or connect()
    cache = read_json(CACHE_FILE, {})
    if not isinstance(cache, dict) or cache.get("_v") != MATCH_VERSION:
        cache = {"_v": MATCH_VERSION}                  # matching improved: look the songs up again
    state = read_json(STATE_FILE, {})
    report, lost_lines = {}, []
    total, done = sum(len(p["tracks"]) for p in pls), 0

    for pl in pls:
        title = yt_title(pl)
        say(f"{title}: matching {len(pl['tracks'])} songs...", quiet)
        vids, lost, dupes = [], [], 0
        for i, t in enumerate(pl["tracks"], 1):
            try:
                done += 1
                if progress:
                    progress(done, total, f"{title}: {t['title']}")
                vid = find_song(ytm, t, cache)
            except (YTMError, KeyboardInterrupt):
                write_json(CACHE_FILE, cache)          # keep the matches found so far
                raise
            if vid and vid not in vids:
                vids.append(vid)
            elif vid:
                dupes += 1                             # same song twice (or single + album copy)
            else:
                lost.append(t)
            if i % 25 == 0:
                write_json(CACHE_FILE, cache)          # keep progress if it's stopped
                say(f"  {i}/{len(pl['tracks'])}", quiet)
        write_json(CACHE_FILE, cache)
        say(f"  found {len(vids)}, not found {len(lost)}" + (f", {dupes} duplicates skipped" if dupes else ""), quiet)
        if lost:
            lost_lines.append(f"== {title} ==")
            lost_lines += [f"  {t['title']} - {', '.join(t.get('artists') or [])}" for t in lost]
        r = {"youtube_id": None, "url": None, "found": len(vids), "not_found": len(lost), "duplicates": dupes,
             "added": 0, "failed": 0}
        rname, n = pl["name"], 2
        while rname in report:                         # two Spotify playlists with the same name
            rname, n = f"{pl['name']} ({n})", n + 1
        report[rname] = r
        if dry_run or not vids:
            continue

        key = f"{data.get('account', {}).get('id', '')}:{pl['id']}"
        pid = state.get(key)
        have = _existing_ids(ytm, pid) if pid else None
        if have is None:
            desc = (f"Copied from Spotify by SpotP. {pl.get('description') or ''}").strip()[:300]
            res = ytm.create_playlist(title, desc, privacy_status="PUBLIC" if public else "PRIVATE")
            if not isinstance(res, str) or not res:
                raise YTMError(f"YouTube Music didn't create '{title}': {str(res)[:200]}")
            pid, have = res, set()
            state[key] = pid
            write_json(STATE_FILE, state)
            say("  created on YouTube Music", quiet)
        todo = [v for v in vids if v not in have]
        r["failed"] = _add(ytm, pid, todo) if todo else 0
        r["added"] = len(todo) - r["failed"]
        r["youtube_id"], r["url"] = pid, f"https://music.youtube.com/playlist?list={pid}"
        say(f"  added {r['added']} new songs" + (f", {r['failed']} refused" if r["failed"] else "") + f"\n  {r['url']}", quiet)

    if lost_lines:
        out = os.path.join(os.path.dirname(path), "YTM_not_found.txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write("Songs SpotP couldn't find on YouTube Music. Add these by hand if you want them:\n\n")
            f.write("\n".join(lost_lines) + "\n")
        say(f"Songs not found are listed in {out}", quiet)
    if dry_run:
        say("Dry run: nothing was changed on YouTube Music.", quiet)
    return report


# ---------------------------------------------------------------------- CLI --
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    file = None
    if "--file" in argv:
        i = argv.index("--file")
        if i + 1 >= len(argv):
            raise YTMError("--file needs a path to a SpotP_backup.json")
        file = argv[i + 1]
        del argv[i:i + 2]
    flags = {a for a in argv if a.startswith("--")}
    names = [a for a in argv if not a.startswith("--")]
    if "--why" in argv:
        i = argv.index("--why")
        if i + 1 >= len(argv):
            raise YTMError('--why needs part of a song title, e.g.  --why "Umbrella"')
        why(argv[i + 1], file)
        return 0
    unknown = flags - {"--setup", "--list", "--dry-run", "--public"}
    if unknown:
        raise YTMError("Unknown option " + ", ".join(sorted(unknown)) + ". See the top of SpotP_YTM.py.")
    if "--setup" in flags:
        setup()
        return 0
    if "--list" in flags:
        data, path = load_backup(file)
        print(f"Backup {path} ({data.get('made', '?')}):")
        for p in data["playlists"]:
            print(f"  {p['name']}  ({len(p.get('tracks') or [])} songs)")
        if data.get("followed"):
            print(f"  + {len(data['followed'])} followed playlists (links only, see _followed.txt)")
        return 0
    report = import_backup(names or None, file, dry_run="--dry-run" in flags, public="--public" in flags)
    return 1 if any(r["failed"] for r in report.values()) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped. Run it again to carry on; matches so far are saved.")
        sys.exit(1)
    except YTMError as e:
        sys.exit(str(e))
