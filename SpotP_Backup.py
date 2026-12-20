# ==============================================================================
# SpotP_Backup - backs up every playlist in your Spotify account
# Part of SpotP. Uses the same sign-in and Client ID as SpotP.py.
#
# Run:   python SpotP_Backup.py              back up everything (playlists + Liked Songs)
#        python SpotP_Backup.py --no-liked   skip Liked Songs
#
# Writes backups\<date_time>\ with:
#   SpotP_backup.json   everything, used by SpotP_YTM.py (YouTube Music / SimpMusic)
#   <playlist>.csv      one per playlist: Title, Artist, Album, ISRC... (TuneMyMusic / Soundiiz can read these)
#   _followed.txt       playlists you follow but don't own (Spotify only gives their name + link)
# and copies the JSON to backups\SpotP_backup_latest.json
#
# From another app:   import SpotP_Backup; folder = SpotP_Backup.backup_all()
# ==============================================================================

import csv
import json
import os
import re
import shutil
import sys
from datetime import datetime

import requests

import SpotP
from SpotP import SpotPError, say

BACKUP_DIR = os.path.join(SpotP.HERE, "backups")
LATEST = os.path.join(BACKUP_DIR, "SpotP_backup_latest.json")
PAGE = 50


def safe_name(name):
    """A playlist name that works as a Windows file name."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip(" .")
    return (s or "playlist")[:80]


def _entry_item(entry):
    """Spotify renamed 'track' to 'item' in Feb 2026; accept both."""
    if not isinstance(entry, dict):
        return None
    return entry.get("item") or entry.get("track")


def _track_row(entry):
    t = _entry_item(entry)
    if not t or t.get("type", "track") != "track" or not t.get("name"):
        return None                                  # podcast episodes, removed songs, blanks
    ext = t.get("external_ids") or {}
    return {
        "title": t.get("name", ""),
        "artists": [a.get("name", "") for a in t.get("artists") or [] if a],
        "album": (t.get("album") or {}).get("name", ""),
        "duration_ms": t.get("duration_ms") or 0,
        "isrc": ext.get("isrc", ""),
        "explicit": bool(t.get("explicit")),
        "uri": t.get("uri", ""),
        "url": (t.get("external_urls") or {}).get("spotify", ""),
        "added_at": entry.get("added_at", ""),
        "is_local": bool(t.get("is_local") or entry.get("is_local")),
    }


def _pages(sp, url):
    while url:
        page = sp.call("GET", url) or {}
        yield page
        url = page.get("next")


def fetch_items(sp, url):
    rows, skipped = [], 0
    for page in _pages(sp, url):
        for entry in page.get("items") or []:
            row = _track_row(entry)
            if row:
                rows.append(row)
            else:
                skipped += 1
    return rows, skipped


def backup_all(liked=True, quiet=False, sp=None, allow_login=True, progress=None):
    """Back up the whole account. Returns the backup folder path. Raises SpotPError on problems."""
    sp = sp or SpotP.connect(allow_login=allow_login, quiet=quiet)
    me = sp.call("GET", "/me") or {}
    my_id = me.get("id")
    stamp = datetime.now()
    folder = os.path.join(BACKUP_DIR, stamp.strftime("%Y-%m-%d_%H%M%S"))
    os.makedirs(folder, exist_ok=True)

    data = {"spotp_backup": 1, "made": stamp.isoformat(timespec="seconds"),
            "account": {"id": my_id, "name": me.get("display_name") or my_id},
            "playlists": [], "followed": []}

    say("Reading your playlists...", quiet)
    all_pls = []
    for page in _pages(sp, f"/me/playlists?limit={PAGE}"):
        all_pls += [p for p in page.get("items") or [] if p and p.get("id")]

    steps = len(all_pls) + (1 if liked else 0)
    for i, p in enumerate(all_pls, 1):
        if progress:
            progress(i, steps, p.get("name") or "")
        owner = p.get("owner") or {}
        info = {"name": p.get("name") or "(no name)", "id": p["id"],
                "description": p.get("description") or "", "public": p.get("public"),
                "collaborative": bool(p.get("collaborative")),
                "owner": owner.get("display_name") or owner.get("id") or "",
                "url": (p.get("external_urls") or {}).get("spotify") or f"https://open.spotify.com/playlist/{p['id']}"}
        if owner.get("id") != my_id and not p.get("collaborative"):
            # Spotify (Feb 2026) only returns songs for playlists you own or collaborate on
            data["followed"].append(info)
            continue
        rows, skipped = fetch_items(sp, f"/playlists/{p['id']}/items?limit={PAGE}")
        info["tracks"] = rows
        info["skipped"] = skipped
        data["playlists"].append(info)
        say(f"  {info['name']}: {len(rows)} songs" + (f" ({skipped} podcasts/unavailable skipped)" if skipped else ""), quiet)

    if liked:
        if progress:
            progress(steps, steps, "Liked Songs")
        try:
            rows, skipped = fetch_items(sp, f"/me/tracks?limit={PAGE}")
            data["playlists"].append({"name": "Liked Songs", "id": "liked", "description": "Your Spotify Liked Songs",
                                      "public": False, "collaborative": False, "owner": data["account"]["name"],
                                      "url": "https://open.spotify.com/collection/tracks",
                                      "tracks": rows, "skipped": skipped, "liked_songs": True})
            say(f"  Liked Songs: {len(rows)} songs", quiet)
        except SpotPError as e:
            say(f"  Liked Songs skipped: {e}", quiet)

    path = os.path.join(folder, "SpotP_backup.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    used = set()
    for pl in data["playlists"]:
        base = safe_name(pl["name"])
        name, n = base, 2
        while name.lower() in used:                  # two playlists with the same name
            name, n = f"{base} ({n})", n + 1
        used.add(name.lower())
        pl["csv"] = name + ".csv"
        with open(os.path.join(folder, pl["csv"]), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Title", "Artist", "Album", "ISRC", "Duration (s)", "Spotify URL", "Added"])
            for t in pl["tracks"]:
                w.writerow([t["title"], ", ".join(t["artists"]), t["album"], t["isrc"],
                            round(t["duration_ms"] / 1000), t["url"], t["added_at"]])
    with open(path, "w", encoding="utf-8") as f:     # again, now with csv names
        json.dump(data, f, indent=2, ensure_ascii=False)

    if data["followed"]:
        with open(os.path.join(folder, "_followed.txt"), "w", encoding="utf-8") as f:
            f.write("Playlists you follow but don't own. Spotify only gives their name and link:\n\n")
            for pl in data["followed"]:
                f.write(f"{pl['name']}  (by {pl['owner']})\n  {pl['url']}\n")
    shutil.copyfile(path, LATEST)

    songs = sum(len(p["tracks"]) for p in data["playlists"])
    say(f"Backed up {len(data['playlists'])} playlists ({songs} songs)"
        + (f" and {len(data['followed'])} followed playlist links" if data["followed"] else "") + ":", quiet)
    say(f"  {folder}", quiet)
    return folder


def list_backups():
    """Backups on this PC, newest first: [{"file", "made", "playlists", "songs"}]."""
    out = []
    if not os.path.isdir(BACKUP_DIR):
        return out
    for d in sorted(os.listdir(BACKUP_DIR), reverse=True):
        f = os.path.join(BACKUP_DIR, d, "SpotP_backup.json")
        if not os.path.isfile(f):
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
            pls = data.get("playlists") or []
            out.append({"file": d, "made": data.get("made") or d, "playlists": len(pls),
                        "songs": sum(len(p.get("tracks") or []) for p in pls)})
        except (OSError, ValueError):
            continue
    return out


def load_backup(folder_name):
    """One backup by its folder name (as list_backups gives it). Only folders inside the backups folder count."""
    name = os.path.basename(str(folder_name or ""))
    f = os.path.join(BACKUP_DIR, name, "SpotP_backup.json")
    if not name or not os.path.isfile(f):
        raise SpotPError("That backup isn't there any more. Pick another one.")
    with open(f, encoding="utf-8") as fh:
        return json.load(fh)


def restore_backup(folder_name, ids, sp=None, quiet=False, allow_login=True, progress=None, stop=None):
    """Puts playlists from a backup back on Spotify, as new playlists in your account.
    A playlist whose name you already have gets ' (restored)' added, so nothing of yours is changed."""
    data = load_backup(folder_name)
    want = [p for p in data.get("playlists") or [] if str(p.get("id")) in {str(i) for i in ids}]
    if not want:
        raise SpotPError("Tick at least one playlist to restore.")
    sp = sp or SpotP.connect(allow_login=allow_login, quiet=quiet)
    me = sp.call("GET", "/me")["id"]
    names, url = set(), "/me/playlists?limit=50"
    while url:
        page = sp.call("GET", url) or {}
        for pl in page.get("items") or []:
            if pl and (pl.get("owner") or {}).get("id") == me:
                names.add(str(pl.get("name", "")).casefold())
        url = page.get("next")
    report = []
    for n, p in enumerate(want):
        if stop and stop():
            break
        if progress:
            progress(n, len(want), p.get("name", ""))
        uris = [t["uri"] for t in p.get("tracks") or [] if str(t.get("uri", "")).startswith("spotify:track:")]
        uris = list(dict.fromkeys(uris))
        name = p.get("name") or "Playlist"
        if name.casefold() in names:
            name = f"{name} (restored)"
        names.add(name.casefold())
        if not uris:
            say(f"  {p.get('name')}: no songs to restore, skipped", quiet)
            report.append({"name": name, "songs": 0, "url": None})
            continue
        made = (data.get("made") or "")[:10]
        pl = sp.call("POST", "/me/playlists", json={"name": name[:100], "public": False,
                     "description": (f"Restored by SpotP from the backup of {made}." if made else "Restored by SpotP.")})
        for i in range(0, len(uris), SpotP.CHUNK):
            sp.call("POST", f"/playlists/{pl['id']}/items", json={"uris": uris[i:i + SpotP.CHUNK]})
        say(f"  {name}: {len(uris)} songs", quiet)
        report.append({"name": name, "songs": len(uris), "url": f"https://open.spotify.com/playlist/{pl['id']}"})
    if progress:
        progress(len(want), len(want), "")
    return report


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    unknown = [a for a in argv if a not in ("--no-liked",)]
    if unknown:
        raise SpotPError("Unknown option " + " ".join(unknown) + ". Use --no-liked or nothing.")
    backup_all(liked="--no-liked" not in argv)
    return 0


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
