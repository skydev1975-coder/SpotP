# ==============================================================================
# SpotP_Check - tests your Spotify connection step by step and shows what works.
# Run:  python SpotP_Check.py      (uses your saved sign-in; changes nothing)
# Paste the output when asking for help. It never prints your sign-in token.
# ==============================================================================

import sys

import requests

import SpotP


def run_checks(sp=None):
    """Returns [{"label", "ok", "status", "detail"}] for each check, plus missing permissions."""
    sp = sp or SpotP.connect(allow_login=False)
    tok = sp.token
    headers = {"Authorization": "Bearer " + tok["access_token"]}
    out, country = [], None
    for label, path, params in _TESTS:
        if params.get("market", "") is None:
            if not country:
                continue
            params = dict(params, market=country)
        try:
            r = requests.get(SpotP.API + path, headers=headers, params=params, timeout=20)
        except requests.RequestException as e:
            out.append({"label": label, "ok": False, "status": 0, "detail": f"no connection ({e})"})
            continue
        if r.status_code == 200:
            data = r.json()
            if path == "/me":
                country = data.get("country")
                detail = f"signed in as {data.get('display_name') or data.get('id')}"
            elif path == "/search":
                tr = data.get("tracks") or {}
                detail = f"{len(tr.get('items') or [])} results (Spotify says {tr.get('total', '?')} in total)"
            elif "items" in data:
                detail = f"{data.get('total', '?')} found"
            else:
                detail = data.get("name", "")
        else:
            try:
                err = r.json().get("error")
                detail = (err.get("message", "") if isinstance(err, dict) else str(err or "")) or r.text[:120]
            except (ValueError, AttributeError):
                detail = r.text[:120]
        out.append({"label": label, "ok": r.status_code == 200, "status": r.status_code, "detail": detail})
    out += _discography_checks(headers)
    return out


def _discography_checks(headers):
    """Can SpotP read an artist's albums? (Used for artist playlists.)"""
    def get(path, params=None):
        try:
            r = requests.get(SpotP.API + path, headers=headers, params=params or {}, timeout=20)
            return r.status_code, (r.json() if "json" in r.headers.get("Content-Type", "") else {})
        except (requests.RequestException, ValueError) as e:
            return 0, {"error": {"message": str(e)}}

    def msg(code, data):
        err = (data or {}).get("error")
        return err.get("message", "") if isinstance(err, dict) else str(err or code)

    out = []
    code, data = get("/search", {"q": 'artist:"Led Zeppelin"', "type": "artist", "limit": 10})
    items = ((data or {}).get("artists") or {}).get("items") or [] if code == 200 else []
    hit = next((a for a in items if str(a.get("name", "")).casefold() == "led zeppelin"), None)
    out.append({"label": "Find artist", "ok": bool(hit), "status": code,
                "detail": f"found {hit['name']}" if hit else msg(code, data) or "not found"})
    if not hit:
        return out
    code, data = get(f"/artists/{hit['id']}/albums", {"include_groups": "album,single", "limit": 10})
    albums = (data or {}).get("items") or [] if code == 200 else []
    out.append({"label": "Artist's albums", "ok": code == 200 and bool(albums), "status": code,
                "detail": f"{len(albums)} on page 1 (Spotify says {(data or {}).get('total', '?')} in total)"
                if code == 200 else msg(code, data)})
    if albums:
        code, data = get(f"/albums/{albums[0]['id']}")
        n = len(((data or {}).get("tracks") or {}).get("items") or []) if code == 200 else 0
        out.append({"label": "Album tracks", "ok": code == 200 and n > 0, "status": code,
                    "detail": f"{n} tracks in '{albums[0].get('name', '')}'" if code == 200 else msg(code, data)})
    return out


_TESTS = [
    ("Your account", "/me", {}),
    ("Your playlists", "/me/playlists", {"limit": 1}),
    ("Liked Songs", "/me/tracks", {"limit": 1}),
    ("Search (asked for 10)", "/search", {"q": "artist:\"Led Zeppelin\"", "type": "track", "limit": 10}),
    ("Search page 2 (asked for 10)", "/search", {"q": "artist:\"Led Zeppelin\"", "type": "track", "limit": 10, "offset": 10}),
    ("Track info", "/tracks/4uLU6hMCjMI75M1A2tKUQC", {}),
]


def main():
    try:
        sp = SpotP.connect(allow_login=False)
    except SpotP.SpotPError as e:
        sys.exit(str(e))
    granted = sorted(str(sp.token.get("scope", "")).split())
    print("Permissions on your sign-in:", ", ".join(granted) or "(none listed)")
    missing = sorted(set(SpotP.SCOPES.split()) - set(granted))
    if missing:
        print("  Missing:", ", ".join(missing))
    print()
    results = run_checks(sp)
    for r in results:
        print(f"  {r['label']:30} {'OK ' if r['ok'] else 'FAIL'} {r['status']}  {r['detail']}")
    print()
    bad = [r for r in results if not r["ok"]]
    if len(bad) == len(results):
        print("Nothing works. Most likely Spotify doesn't see Premium on the app owner's account yet.")
    elif bad:
        print("Some requests fail. Paste this whole output so the cause can be pinned down.")
    else:
        print("Everything works.")


if __name__ == "__main__":
    main()
