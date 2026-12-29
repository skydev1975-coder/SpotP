# SpotP

**Create, back up and move your Spotify playlists. All with a few clicks.**

## Download

- **[SpotP1.6.0.exe](https://github.com/skydev1975-coder/SpotP/releases/download/v1.6.0/SpotP1.6.0.exe)**: double-click and go. Nothing to install. (Older 32-bit PC? Get [SpotP1.6.0_32bit.exe](https://github.com/skydev1975-coder/SpotP/releases/download/v1.6.0/SpotP1.6.0_32bit.exe).)
- **[SpotP1.6.0.zip](https://github.com/skydev1975-coder/SpotP/releases/download/v1.6.0/SpotP1.6.0.zip)**: the same app as plain Python files you can read first. Needs Python.

Which one? Take the **.exe** if you just want it to work. Take the **.zip** if you want to see every line of code before you run it.

<!-- VT -->

Apps made with Python and packed into an .exe sometimes get a **false alarm** from antivirus programs: to them, many unknown .exe files look alike. The .exe is built by GitHub from the same code that's in the .zip, and the SHA-256 of every file is in the [release notes](https://github.com/skydev1975-coder/SpotP/releases/latest), so you can check that yours is the real one.

SpotP is a free, open-source Windows app that:

- **creates playlists** from artists you choose, on **Spotify or YouTube Music**, and refreshes them with a new mix whenever you like
- **backs up** all your playlists and Liked Songs to your PC (JSON and spreadsheet-friendly CSV files)
- **copies** your playlists to **YouTube Music**, so they also appear in **SimpMusic** and other YouTube Music apps

Everything runs on your own PC. SpotP connects only to Spotify, YouTube Music and, when you click **Find the tracklist online**, MusicBrainz (a free music database; SpotP sends it only the game or movie name). Your sign-ins and backups never leave your computer. All the code is plain, readable Python, so you (or anyone you trust) can check exactly what it does.

Everything SpotP saves (sign-ins, playlists, backups) lives in **Documents\sky_Apps\SpotP**, a normal folder your backups already include. Moving to a new PC? **Settings > Export** makes one .zip, **Import** puts it back.

---

## Getting started

### 1. What you need
- Windows 10 or 11
- **Spotify Premium.** Spotify only lets Premium accounts use personal apps. (Playlists made on YouTube Music don't need Spotify.)
- The .zip only: Python 3.10 or newer. If you don't have it, SpotP offers to install it for you.

### 2. Start SpotP
1. **.exe:** double-click it. **.zip:** unzip it anywhere and double-click **`Start_SpotP.bat`** (the first start installs a few free add-ons, about a minute).
2. The SpotP window opens in the middle of your screen. Follow the **setup** steps:
   - create your free Spotify app (SpotP shows exactly what to type)
   - paste its Client ID
   - click **Sign in with Spotify**, then **Agree**

### Artists or exact songs
In the **Artists or songs** box, write one per line:
- `Peggy Lee` gives a fresh mix from her albums
- `Peggy Lee - Johnny Guitar` adds exactly that song

You can paste a whole tracklist. Listed songs come first, in your order; songs SpotP can't find are named after the refresh.

### Spotify or YouTube Music
When you make a playlist, pick **Make it on: Spotify** or **YouTube Music**. A YouTube Music playlist picks songs from YouTube Music's own catalog, with the same rules, and shows up in **SimpMusic** too. Connect YouTube Music first on the **YouTube Music** page.

Tip: in **Settings**, click **Create desktop shortcut** to get a SpotP icon on your desktop.

When you close the window, SpotP keeps running as an icon next to the clock (bottom-right). Right-click it for **Open SpotP**, **Refresh all playlists**, **Back up now** and **Quit**.

---

### Game and movie soundtracks
Click **Make a playlist > Game / Movie soundtrack**, type the name (for example *Need for Speed The Run*) and click **Search**. Tick the soundtrack album, check the playlist name and click **Make it**. The songs go in album order.
Some games use licensed songs that aren't on any soundtrack album. Open **Songs not on an album?** in the same window and paste the tracklist, one song per line as `Song, Artist` or `Artist - Song` (Wikipedia usually has it), or click **Find the tracklist online** to look it up on MusicBrainz.

### Restore playlists from a backup
Open **Backup > Restore playlists**, pick a backup, tick the playlists and click **Restore**. They're added to Spotify as new, private playlists. If you still have one with the same name, the copy is called "Name (restored)", so nothing you have is changed.

### Your profile: Documents\sky_Apps\SpotP
SpotP keeps everything it saves in **Documents\sky_Apps\SpotP**, never next to the app, so a new version (or the .exe) finds your sign-ins and playlists right away. The first time v1.6 opens, it copies the files from your old SpotP folder over by itself, once; the old folder isn't changed.
- **Settings > Export** saves your whole profile as one .zip (it holds your sign-ins, so keep it private). On a new PC, **Import** puts it back; a copy of what was there first is kept in the profile folder.
- Still have data in another old SpotP folder? **Settings > From an old SpotP folder** finds it and copies it in.

## Using SpotP

### My playlists
Click **New playlist**, give it a name, list a few artists (one per line) and choose how many songs. Then:
- **Preview songs** shows what would be picked, without changing anything.
- **Refresh** creates the playlist on Spotify, or replaces its songs with a fresh mix.
- **Open in Spotify**, **Edit** and **Delete** do what they say. Delete only removes the playlist from SpotP; the one on Spotify stays.

SpotP only picks songs that really credit the artists you listed.

Long refreshes show their progress. Click **Stop** to cancel one: the playlist on Spotify stays as it was.

SpotP remembers each artist's albums and songs (`artist_cache.json`, kept for 30 days), so later refreshes are quicker and ask Spotify for less.

### Backup
Click **Back up now**. SpotP saves every playlist you made, your collaborative playlists and your Liked Songs to the `backups` folder:
- `SpotP_backup.json`: everything, in one file
- one `.csv` per playlist (title, artist, album, ISRC, length, Spotify link). TuneMyMusic and Soundiiz can import these.
- `_followed.txt`: playlists by other people that you follow

Spotify only lets apps read the songs of playlists **you** own or collaborate on. Playlists you only follow are saved as name and link. To fully back one up, open it in Spotify, press Ctrl+A, right-click > **Add to playlist** > **New playlist**, then back up again.

### YouTube Music and SimpMusic
1. Open the **YouTube Music** page in SpotP and follow the one-time sign-in steps (about 2 minutes).
2. Tick the playlists to copy. Click **Check matches first** to preview, then **Copy to YouTube Music**.
3. In SimpMusic: **Settings > YouTube Account > Add an account**, and sign in with the same Google account. The playlists appear in **Library**.

How it works: each song is looked up on YouTube Music by title, artist and length, and remixes, live and other versions are kept apart. Songs that can't be found with confidence are skipped and listed so you can add them by hand. Copying again only adds missing songs. Nothing is ever deleted.

Two good-to-knows:
- YouTube Music doesn't let apps set playlist covers. To use your own picture, open the playlist on music.youtube.com and click the pencil on the cover.
- **Ad blockers** such as uBlock Origin can hide what the sign-in step needs. Pause it for music.youtube.com while you connect.

### Settings
- **Automatic weekly updates:** refresh all playlists and/or back up every week, even when SpotP is closed.
- **Check connection:** tests Spotify step by step and shows what works.
- **Accounts:** sign out of Spotify or YouTube Music.

---

## Privacy and safety

- SpotP's window is a page served by SpotP itself on `127.0.0.1` (this PC only). It is protected by a random key that changes at every start, and other websites can't talk to it.
- Your sign-ins are stored only in your profile folder (Documents\sky_Apps\SpotP): `.spotify_token.json` and `ytm_browser.json`. **Never share these files**, or the text you paste during the YouTube Music sign-in. They work like passwords. `.gitignore` keeps them out of GitHub.
- The buttons on the **Support SpotP** page only open those websites in your browser. SpotP sends them nothing. **Copy** puts the Bitcoin address on your own clipboard.
- SpotP uses Spotify's official sign-in (no password or secret stored) and the open-source [ytmusicapi](https://github.com/sigma67/ytmusicapi) library for YouTube Music.

---

## Troubleshooting

| What you see | What to do |
|---|---|
| "Spotify refused" / error 403 | The Spotify account that created the app needs Premium. Settings > **Check connection** shows what works. |
| Sign-in doesn't finish | Your Spotify app's Redirect URI must be exactly `http://127.0.0.1:8888/callback`. |
| YouTube Music: no `browse` request appears | Pause uBlock Origin or other blockers for music.youtube.com and reload the page. |
| "Your YouTube Music sign-in expired" | Do the YouTube Music sign-in steps again. |
| Many songs "not found" on YouTube Music | Usually small artists or region-locked songs. The list shows which ones; add them by hand. |
| "Spotify has paused SpotP" / a refresh seems stuck | Spotify limits how much personal apps may ask. Wait until the time shown: trying earlier makes the wait longer. Later refreshes ask much less, because SpotP remembers the albums it read. Click **Stop** to cancel a refresh at any time. |
| "This window is out of date" | SpotP was restarted. Close the window and open SpotP again. |

---

## For technical users

### Files

| File | What it is |
|---|---|
| `Start_SpotP.bat` | Launcher: checks Python, installs add-ons on first start, opens the app |
| `SpotP_App.py`, `ui/` | The app: local server, window, tray icon, and the page (`ui/index.html`) |
| `SpotP.py` | Engine: builds and refreshes playlists |
| `SpotP_Backup.py` | Engine: backs up all playlists |
| `SpotP_YTM.py` | Engine: copies a backup to YouTube Music |
| `SpotP_Check.py` | Connection test |
| `SpotP_Profile.py` | Where SpotP saves things (Documents\sky_Apps\SpotP), the one-time copy of old files, Export/Import |
| `SpotP.bat`, `SpotP_Backup.bat`, `SpotP_YTM.bat` | Command-line launchers |
| `playlists\_template.json` | Shows every playlist setting |
| `.github\workflows\release.yml` | How GitHub builds and tests the .exe files for each release |

Saved in **Documents\sky_Apps\SpotP** (made by SpotP):

| File | What it is |
|---|---|
| `playlists\*.json` | One file per playlist |
| `backups\` | Your backups |
| `artist_cache.json` | Artists' albums and their songs from earlier refreshes (safe to delete) |
| `spotify_pause.json` | When Spotify said SpotP may ask again, and to keep asking slowly for 24 h after a "slow down" |
| `SpotP_log.txt`, `SpotP_jobs.log` | What the weekly updates and the last jobs did |
| `tools\make_icon.py` | Redraws the app icon |
| `NOTES.md`, `CHANGELOG.md` | Plans and version history |

### Command line
Everything the app does also works without it:
```
python SpotP.py                     refresh every playlist
python SpotP.py MyMix --dry-run     preview playlists\MyMix.json
python SpotP_Backup.py              back up everything
python SpotP_YTM.py --setup         YouTube Music sign-in (paste headers)
python SpotP_YTM.py --dry-run       check matches;  without --dry-run: copy
python SpotP_YTM.py --why "Song"    show why a song matched or not
python SpotP_Check.py               connection test
python SpotP_App.py --auto refresh  what the weekly update runs (SpotP.exe --auto refresh works too)
python SpotP_App.py --selftest      checks that everything SpotP needs is there
```

### Use it in your own Python app
```python
import SpotP, SpotP_Backup, SpotP_YTM

result = SpotP.build("MyMix")           # {"url", "embed_url", "tracks", "picked", ...}
folder = SpotP_Backup.backup_all()
report = SpotP_YTM.import_backup(dry_run=True)
```
Errors are raised as `SpotP.SpotPError` / `SpotP_YTM.YTMError`, with plain-language messages.

### Playlist settings (`Documents\sky_Apps\SpotP\playlists\<Name>.json`)

| Setting | What it does |
|---|---|
| `playlist_name`, `description`, `public` | Name, text under the name ("Updated &lt;date&gt;" is added), visibility |
| `searches` | `artist:"Name"` per artist (recommended). Plain words match song titles; `year:1984-1989` works too |
| `exact_artist` | `true` (default): keep only songs that really credit the searched artist |
| `max_tracks`, `max_per_artist`, `results_per_search` | Size, variety, how many search results to check (10-200) |
| `skip_explicit`, `min_minutes`, `max_minutes`, `never_include_words` | Filters |
| `always_include` | Spotify track links that are always added first (e.g. your own songs) |
| `shuffle`, `market` | Mix the order each refresh; two-letter country code for playable songs (empty = any) |
| `cover_image` | A JPEG under 190 KB, uploaded when the playlist is created |

---

## Support SpotP

SpotP is free, with no ads and no tracking. If it helps you, you can help keep it going:

- ☕ [Buy me a coffee](https://buymeacoffee.com/skydev1975n)
- 💳 [Donate by card](https://square.link/u/V0XEInQx) (secure payment through Square)
- ₿ Bitcoin: `3KTYCLkBbWiJEiszsNtQheNNH8Gmxtk2LE`

The same links are in the app: click **Support SpotP** in the sidebar, or right-click the tray icon > **Support SpotP**.

Ideas or problems? [Open an issue](https://github.com/skydev1975-coder/SpotP/issues).

## License

MIT · Made by skyDev · [Anti Ripple](https://antiripple.github.io/apps/spotp.html) · [GitHub](https://github.com/skydev1975-coder)

---

## Fair use

SpotP uses Spotify's and YouTube's own accounts and sign-ins for your personal playlists. Please respect their terms: don't use it to fake plays, and don't sell playlist placement. Spotify doesn't pay playlist owners, and its rules forbid charging artists for a spot.

SpotP is not affiliated with Spotify, YouTube or Google.

**[Get more apps on App Hub](https://antiripple.github.io/hub/)**
