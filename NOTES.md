# SpotP - Notes and ideas

Working notes for what's next. Done items move to CHANGELOG.md.

## TOP PRIORITY: SpotP app with a real interface (decided Dec 6)

Most PC users have never used PowerShell, pip or F12, and they shouldn't need to. Today's live test
needed all three. The goal: **everything happens by clicking buttons**, explained in plain words,
with no commands to type and nothing technical to copy.

### Problems from the Dec 6 live test the app must remove
| What happened | How the app fixes it |
|---|---|
| Typing `cd`, `pip install`, `python ...` in PowerShell | **Start SpotP** launcher: double-click; it checks Python, installs the add-ons itself and opens the window (see Distribution) |
| Pasting output back into PowerShell ran it as commands (red errors) | No console. Everything shows in the window |
| Needing `> dryrun.txt` so results could be checked | Results show in the window: song list, counts, "Open playlist" button |
| Finding and pasting the Spotify Client ID into a .json file | Setup wizard: "Open Spotify Developer page" button, short picture guide, paste box that checks the ID |
| `403 Insufficient client scope` and other raw errors | Plain-language messages with a "What to do" button. Tokens are never shown |
| YouTube Music sign-in through F12 > Network > Raw headers | Guided wizard with pictures. The app reads the copied headers from the clipboard by itself, checks them and says OK or what's wrong |
| uBlock Origin hid the `browse` request | The wizard warns first and tells you how to pause uBlock |
| A screenshot of the headers exposed the login cookies | The wizard never asks for screenshots and warns: "never share this text"; Sign out / sign in tip if it happened |
| Long runs looked frozen (the YTM dry run takes about 15 min) | Progress bar, "song 75 of 860", time left, Cancel button; carries on next time |

### Layout (first version)
- **First-run wizard:** 1) Spotify Premium is needed (why, in one line) 2) Create the Spotify app (button + pictures) 3) Paste the Client ID 4) "Sign in with Spotify" button. Done.
- **Main window, 4 big buttons/tabs:**
  - **My Playlists:** list of SpotP playlists with cover, song count and last update; "Refresh now", "Preview songs", "Open in Spotify"; **"New playlist"** form (name, artists to include, number of songs, public on/off, cover picture), so nobody edits .json files.
  - **Backup:** "Back up now", last backup date, list of backed-up playlists, "Open backups folder", "Back up every week" on/off.
  - **YouTube Music / SimpMusic:** sign-in wizard, "Copy to YouTube Music" with tick boxes per playlist, progress, results (found / not found, with a "Search manually" link per missing song), SimpMusic how-to with pictures.
  - **Settings:** weekly refresh on/off and day/time (sets Task Scheduler itself), start with Windows, sign out of Spotify/YouTube, check connection (SpotP_Check built in).
- **Tray (like FolderLayout):** closing the window hides it to the tray. Right-click menu: Open SpotP, Refresh all playlists, Back up now, Copy to YouTube Music, Open backups folder, Quit. Popups when a job finishes.
- **Icon:** flat, professional "playlist" mark in Windows blue, used for the window, tray and desktop shortcut.

### Rules for every screen
- Plain words. No "token", "scope", "API", "JSON" or "headers" in the main screens (only in "Details").
- Every action is one click. Every long job shows progress and can be cancelled.
- Every error says what happened and what to do, with a button for it where possible.
- The scripts (SpotP.py, SpotP_Backup.py, SpotP_YTM.py) stay as the engine. The app calls them, so command-line use keeps working.

### Distribution (decided Dec 6): ship as .py, not .exe
- **Why:** users (and techies who vouch for it) can open and read every file, so trust comes from openness. A new PyInstaller .exe is often flagged by antivirus (unknown reputation, "packed" look), sometimes quarantined by Windows Defender. Fixing that needs a paid code-signing certificate.
- **Start SpotP launcher** (`Start_SpotP.bat`, short and readable):
  1. Checks for Python 3.10+. If it's missing, explains in plain words and offers to install it (`winget install Python.Python.3.12`), or opens python.org.
  2. First run only: installs requirements (`pip install --user -r requirements.txt`) with a "Getting SpotP ready…" message.
  3. Starts the app with `pythonw` (no black console window).
  4. Optional: "Create desktop shortcut" with the SpotP icon.
- **Trust checklist for the GitHub release:**
  - all code public, no obfuscation, no downloads at runtime except pip packages from PyPI
  - README "What SpotP connects to": only Spotify and YouTube Music. "What it stores": sign-ins and backups, only on your PC
  - release zip with SHA-256 checksum
- A .exe stays possible later as an *optional* extra, built from the same public code (Nuitka is reported to be flagged less often than PyInstaller).

### Development workflow
- **Version folders:** every release gets a clean copy in `versions\vX.Y.Z` (app files only, with no sign-ins, backups or personal playlists). `versions/` is local only and kept off GitHub by `.gitignore`.
- While building and testing: run the scripts directly (`python SpotP_App.py`). Fix and rerun in seconds, with errors visible in the console.
- Before each release: test once from a fresh copy using only the Start SpotP launcher, the way a new user would.

### Decided (Dec 6)
- **Look:** clean, professional Windows 11 style. It follows the Windows light/dark setting and uses one blue accent, with no game or novelty themes. SpotP should look like a serious tool people can trust with their accounts and backups.
- **Window:** SpotP runs a small private web server on this PC (127.0.0.1 only, random key at every start), and the window is Microsoft Edge in app mode (Chrome if Edge is missing). pywebview was dropped because on Windows it needs pythonnet, which has lagged on Python 3.14.
- **Tray:** pystray + Pillow.
- **Personal playlists** (like Vice.json and its cover) stay on the PC and are kept off GitHub by `.gitignore`. The repo ships only `_template.json`.

## Status (Dec 6, 2026)

- SpotP, SpotP_Backup and SpotP_YTM are tested against stand-in Spotify and YouTube Music servers. Dec 6: first live runs worked. SpotP created a 100-song playlist with cover, and SpotP_Backup saved 10 owned playlists, 297 Liked Songs and 55 followed links. Spotify sent ISRC codes for every song, so ISRC matching for YTM is worth doing. SpotP_YTM live dry run: 824 of 840 found (98%), 4 matching bugs found and fixed in v1.1.3 (one long video for many songs, wrong artist, remix vs original, Cyrillic). Rerun the dry run before the real copy. The first real runs need Spotify Premium (app owner) and a YouTube Music sign-in.
- Before paying for Premium: check that **Create app** works at developer.spotify.com/dashboard (Spotify paused new apps at the end of 2025 and reopened on Feb 11, 2026 with the Premium rule).

## Spotify limits to remember (Development Mode, since Feb/Mar 2026)

- The app owner needs Premium. Added test users (max 5, under User Management) don't need it.
- One Development Mode app per developer, so reuse the same Client ID for all tools.
- Songs are only returned for playlists you **own or collaborate on**. Followed playlists give metadata only.
- `/tracks` endpoints are renamed to `/items`, and the `track` field to `item` (SpotP accepts both).
- Search: max 10 results per request, default 5. Pages can come back shorter than asked (5 instead of 10), so never treat a short page as the end: move the offset by what came back (fixed in v1.2.2).
- Saving/following moved to `PUT /me/library` (relevant if we ever restore Liked Songs).
- **Artist search is unreliable for full catalogs** (Dec 6: `artist:"Led Zeppelin"` gave Spotify total 5). Artist playlists use discography mode (v1.2.4): `/search type=artist`, then `/artists/{id}/albums`, then `/albums/{id}`, with search as the fallback.
- **Rate limits (429):** big playlists (50+ artists) trigger "wait 120s" pauses. Since v1.2.5 album lists are cached (`artist_cache.json`, 30 days) and big lists are read 3 random pages first, then 1 more page per refresh. Since v1.2.6 album songs are cached too. A Retry-After over 3 min stops the job and is saved in `spotify_pause.json`; no calls before that time (Dec 6: Fallout, 44 artists, got repeated long timeouts, while v1.2.5 retried every 120 s). Calls are spaced 0.5 s apart (v1.2.7). After any 429 the gap doubles (max 4 s) and `spotify_pause.json` keeps `gentle_until` = 24 h, so later runs start at 1 s. Dec 10: v1.2.5 log showed the 429 came on the first album-list call, before any song was added; the penalty was left from the v1.2.4 retries. Adding songs is 1 call per 100 songs.
- `genre:` search filters return almost nothing now (0-2 songs each in the first live run). Use `artist:"Name"` searches for a style-focused playlist.
- `external_ids` (ISRC) may be missing in Development Mode. The backup stores it when Spotify sends it.

## YouTube Music / SimpMusic

- **Covers aren't copied to YouTube Music** (found Dec 6): YouTube Music uses the first song's album art (a copied playlist showed its first song's album cover). ytmusicapi has no cover upload, so it has to be done by hand: the pencil icon on the cover > upload the picture. The app should show this as a tip, with buttons to open the playlist and the cover file.
- Short YouTube playlist IDs (13 characters, e.g. `PLM1Nb2WppWMs`) are valid. The links open fine.

- **uBlock Origin blocks the setup** (found Dec 6): with uBlock on, the `browse` request needed for `--setup` doesn't show up or can't be copied. Turn uBlock off for music.youtube.com while copying the headers, then turn it back on. This is in the README and in the steps `--setup` prints.

- ytmusicapi browser sign-in works. ytmusicapi's OAuth sign-in is reported as rejected by YouTube for user-made clients, so we use browser headers.
- SimpMusic shows the YouTube account's playlists after signing in to Google in SimpMusic.
- SimpMusic has its own import (Settings > Backup > Import playlists), but only from files made by its web converter, which reads InnerTune/OuterTune/Metrolist/ArchiveTune backups. The format isn't documented, so we go through YouTube Music instead.

## Ideas / to do

- [x] **Tray app (v1.2):** themed SpotP icon. The window hides to a system-tray icon with a right-click menu (Refresh all, Refresh <playlist>, Back up now, Copy to YouTube Music, Open backups folder, Open log, Quit), same as FolderLayout.
- [x] **"Original versions only" tick box (v1.2.4)** (asked Dec 6, Led Zeppelin example): pick the artist's original recordings only.
  - Already done: `exact_artist` (only songs that credit the artist, so no covers, tributes or karaoke by others) and one copy per song.
  - Missing: which copy is kept. It's whichever Spotify lists first, which can be live, demo, a rough mix or a compilation track.
  - Plan: skip titles tagged live / demo / rough mix / alternate / take / remix / instrumental / acoustic / edit / karaoke; prefer `album.album_type` "album" or "single" over "compilation"; when the same song appears twice, keep the album version. **Keep remasters** (same recording; most classic catalogs are "Remaster").
  - Show in the playlist form as a tick box, on by default for new playlists; setting name `originals_only`.
- [x] **Cache album tracks too (v1.2.6):** album songs are cached (uri, name, artists, length, explicit/playable only). A refresh uses cached albums first, plus 1 new album per artist.
- [ ] **Show Spotify's "slow down" waits** in the progress line, not only in Details.
- [ ] **Restore:** rebuild a deleted Spotify playlist from a backup (`SpotP_Restore.py`, uses `POST /me/playlists` + `/items`).
- [ ] **Liked Songs on YouTube:** option to also "like" the matched songs on YouTube Music (`rate_song LIKE`), so they land in SimpMusic's YouTube Liked list.
- [ ] **Better matching:** use the ISRC when Spotify gives one. Add a `ytm_fixes.json` where wrong or missing matches can be set by hand (Spotify link -> YouTube link).
- [ ] **Two-way sync:** remove songs on YouTube that were removed on Spotify (opt-in only, never by default).
- [ ] **Remote Dash card:** show the SpotP playlists and a "Refresh now" button in the RDH themes via `import SpotP` (`saved_playlist_url`, `build`).
- [ ] **Backup cleanup:** keep the last N backups (setting), delete older ones.
- [ ] **Other targets:** Apple Music / Tidal / Deezer via the CSV files and TuneMyMusic, or direct APIs later.
- [ ] **Linux:** test on the Surface (Mint). The scripts are plain Python; add `.sh` launchers and a cron line.
- [ ] Add MIT `LICENSE` before publishing (same as the other repos).

## Support links (v1.2.8)
- Buy Me a Coffee: https://buymeacoffee.com/skydev1975n
- Square: https://square.link/u/V0XEInQx
- Bitcoin: 3KTYCLkBbWiJEiszsNtQheNNH8Gmxtk2LE
- Anti Ripple: https://antiripple.github.io · GitHub: https://github.com/skydev1975-coder
- Same set as TrialGuard. In SpotP: sidebar page `support`, tray item, README section. The window opens a page with `#key=...&page=support`.

## YouTube Music playlists (v1.3.0)
- Playlist file key `"service": "spotify" | "youtube"` (default spotify). `build()` sends youtube to `build_youtube()`.
- `YTSource` (SpotP.py) reads YouTube Music through ytmusicapi: search(filter=artists) exact name -> get_artist -> get_artist_albums (full lists of albums and singles) -> get_album. Tracks are turned into Spotify-shaped dicts (`uri` = "yt:<videoId>", `_loose_artist`), so `collect_tracks` applies the same rules. A non-artist search uses search(filter=songs).
- Cache: the same `artist_cache.json`, keys `yt_artists`, `yt_albums`, `yt_tracks` (30 days). 0.3 s between YouTube calls.
- Playlist id is kept in `playlist_state.json` as `yt:<playlist key>`. Refresh: get_playlist -> remove songs no longer picked (and duplicates) -> add new ones (SpotP_YTM._add, falls back to one by one) -> edit_playlist (title, description, privacy). Deleted on YouTube Music -> made again.
- `_loose_artist`: YouTube Music often credits "Artist & Band" as one name, so the artist check also accepts the base name for YouTube songs (Spotify unchanged).
- Tests: test_yt.py (fake YTMusic), test_mixed.py (Refresh all with both), test1-5 (Spotify).

## Song lists (v1.3.2)
- Playlist key `"songs": ["Artist - Song", ...]`. `parse_song_line` splits at the first " - " / " – " / " — ". The app puts lines with a separator into `songs`, plain lines into artist searches. Commas split only a single-line box.
- `collect_tracks` looks songs up first (pinned, list order, all kept: total = max(max_tracks, songs)). Spotify: `track:"T" artist:"A"`, then `T A`. YouTube Music: one song search. `song_match_score`: title (exact / without version / 75% words), artist (full, part of "A & B", or base name), original +2, not compilation +1, popularity tiebreak; wrong artist = 0.
- Cache: `artist_cache.json` keys `songs` / `yt_songs` per line+market (found 30 days, not found 7 days). Not found -> result `missing`, shown in the window.
- Test: test_songs.py (the 100-line Fallout list from Dec 12).


## v1.4.0 notes (Dec 12, 2026)
- Soundtracks: playlist files have `"albums": [{"id","name","artist","service"}]`. Album songs are pinned first, in album order, then `songs` lines. Soundtrack playlists use shuffle off, min 0 / max 60 minutes, no artist limit.
- Album search: Spotify `/search?type=album` (limit 10, one retry with " soundtrack" if under 3 results); YouTube Music `search(filter="albums")`. Album songs reuse the album cache (`artist_cache.json`).
- Idea: MusicBrainz tracklist lookup for licensed game songs (free API, 1 request/second). Not built yet; pasting the tracklist covers it for now.
- Spotify pace: MIN_GAP 1.0 s, GENTLE_GAP 2.0 s, MAX_GAP 6.0 s (Dec 10: a 20-hour pause after a big refresh).

## v1.5.0 notes (Dec 20, 2026)
- Restore: `SpotP_Backup.restore_backup(folder, ids)` makes new private playlists only (POST /me/playlists, POST items in 100s); never PUT/DELETE. Spotify only: YouTube Music already has "Copy to YouTube Music". Liked Songs come back as a playlist (adding to Liked Songs needs another permission).
- Import: `App.import_from(path)` copies IMPORT_FILES, playlists\*.json, covers\*, backups\<date>\. Newer file wins; playlist_state.json is merged (this folder's links win). `import_find` looks in the parent folder, Documents\GitHub, Documents\GitHub_Projects, Downloads, Desktop and versions\ (3 levels deep).
- MusicBrainz: `/ws/2/release/?query=(name) AND secondarytype:soundtrack`, falls back to no type filter; tracklist from `/ws/2/release/{id}?inc=recordings+artist-credits`. User-Agent names SpotP; 1.1 s between calls. Lines are written "Artist - Song" (an artist with a comma would break "Song, Artist").
- Not tested against the real MusicBrainz from the build machine (blocked there); tested with their JSON format.

## Profile folder and .exe (v1.6.0, Working Rules 10-11 and the shipping rule)
- `SpotP_Profile.py`: DATA_DIR = Documents\\sky_Apps\\SpotP (Windows Documents via SHGetFolderPathW, so a OneDrive-moved Documents works; Linux: xdg-user-dir DOCUMENTS). Made on first start with playlists/ and backups/. If it has no SpotP files yet, the old files next to the app are copied once (nothing deleted). Same pattern as FolderLayout 1.2.0.
- APP_DIR = the app's own files (sys._MEIPASS inside the .exe). START_DIR = where the app was started. `SPOTP_DATA_DIR` overrides the profile (tests).
- Export = one .zip of the profile (sign-ins included; _before_import_ copies and app_instance.json left out). Import checks the .zip (no ../ paths, must hold SpotP files), keeps the current files in _before_import_<date>, then copies in. Save/Open windows (tkinter) start in Documents\\sky_Apps and are centered with an invisible owner window.
- Window centered: --window-size/--window-position from the screen's work area (SPI_GETWORKAREA).
- `SpotP_App.py --auto refresh|backup [names]`: Task Scheduler mode, no window, log in the profile (SpotP_log.txt). The .bat "auto" modes call it, so tasks made by older versions keep working. `--selftest`: imports, app files, local server, Export/Import round trip; exit code 0/1 (SPOTP_SELFTEST_LOG gets the text).
- `.github/workflows/release.yml`: on a v* tag, PyInstaller builds SpotP<ver>.exe (x64) and SpotP<ver>_32bit.exe (x86) on windows-latest, runs --selftest with Python removed from PATH, then makes the release: both .exe files, SpotP<ver>.zip (git archive), and a SHA-256 + VirusTotal table added to .github/release_notes.md.
- Old tests test4/test5 expect the v1.3 timing (0.5 s gap); v1.5.0 uses 1 s / 2 s / 6 s on purpose, so they fail on v1.5.0 too.
