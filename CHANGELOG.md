# SpotP - Changelog

## v1.2.8 - Dec 10, 2026: Support SpotP

**New**
- **Support SpotP** page in the sidebar: Buy me a coffee, Donate by card (Square), and the Bitcoin address with a Copy button. It also links to the Anti Ripple website and skyDev on GitHub.
- Right-click the tray icon > **Support SpotP** opens the same page.
- The README has a Support section. The buttons only open those websites; SpotP sends them nothing.

## v1.2.7 - Dec 10, 2026: Gentler on Spotify

**Changed**
- SpotP waits longer between Spotify requests: half a second normally, so it stays under Spotify's limit (it counts requests per 30 seconds).
- When Spotify says "slow down", SpotP doubles the wait between requests (up to 4 seconds) and stays at least that slow for the next 24 hours, in later refreshes too. Before, it went straight back to full speed and got another penalty.
- Songs were already added 100 at a time in one request; reading albums is what counts, so that's where the waiting is.

## v1.2.6 - Dec 6, 2026: Spotify timeouts

**Fixed**
- A refresh could hang for over an hour with "Spotify asked to slow down, waiting 120s..." again and again (Fallout: 1 song in, "102 min left"). Spotify had asked for a much longer wait, SpotP waited only 2 minutes and asked again, and asking during a timeout can make it longer. Now SpotP waits out short pauses (up to 3 minutes). For a longer one it stops right away with "Spotify has paused SpotP for 62 min. Try again after 10:07 PM." Refreshes started before that time don't contact Spotify at all, and that includes Refresh all and the weekly refresh.

**Changed**
- SpotP asks Spotify much less: it also remembers each album's songs (in `artist_cache.json`, 30 days). A refresh reuses albums it already read and adds one new album per artist for variety. Calls are spaced out a little (4 per second at most).

## v1.2.5 - Dec 6, 2026: Smarter discography + Stop button

**Fixed**
- Artists with few songs of their own got none (Cole Porter: 0). SpotP stopped after about 20 songs read, even when they were all by other singers. It now keeps opening albums until enough songs really qualify. It opens the artist's own albums before songbooks by others, and looks further while nothing has qualified yet.
- Duets and band variants went over the per-artist limit (Roy Brown got 7, Bing Crosby 8, with a limit of 4). Every credited artist now counts, and "Roy Brown & His Mighty Mighty Men", "Bing Crosby with ... Orchestra" or "X feat. Y" count toward the same artist.
- An artist listed twice was searched twice. Repeated names are removed when a playlist is saved, and ignored in older playlist files.
- Names with quote marks (Arthur "Big Boy" Crudup) are read correctly.

**New**
- **Stop button** for Refresh and Refresh all. It also works during Spotify's "slow down" waits and stops within a second. A stopped refresh leaves the playlist on Spotify unchanged.
- SpotP remembers each artist's album list for 30 days (`artist_cache.json`, kept off GitHub). Big catalogs (Peggy Lee, 79 albums) are read a few random pages at a time instead of all at once, and each refresh adds one more page. That means fewer Spotify calls and fewer "wait 120s" pauses.
- The log shows how many albums were opened, how many songs qualified, and whether the album list came from memory.

## v1.2.4 - Dec 6, 2026: Discography mode + Original versions only

**Fixed**
- Artist playlists got only a handful of songs (Led Zeppelin: 5 of 100). Spotify's search returned just 5 results for the artist ("Spotify total 5"), so search can't be trusted for a full catalog.

**New**
- **Discography mode** (artist playlists): SpotP finds the artist and reads their albums and singles, then picks a fresh random mix each refresh. It reads albums in random order and stops when it has plenty to choose from, so playlists with many artists stay fast. If Spotify refuses the album lookup, it falls back to search and says so in the log.
- **"Original versions only"** tick box (on by default for new playlists): leaves out live, demo, rough mix, alternate/take, remix, instrumental, acoustic, edit and studio-outtake versions (e.g. "Basic Track with Guitar Overdubs"), live albums and compilations. Remasters are kept.
- Check connection tests the artist and album lookups (Find artist, Artist's albums, Album tracks).

## v1.2.3 - Dec 6, 2026: Diagnostics

**New**
- Each search logs how many results Spotify sent, in how many pages, Spotify's total, and why songs were skipped (duplicate, other artist, too short/long, not playable in your country, artist limit...).
- Every job's details are saved to `SpotP_jobs.log` in the SpotP folder (kept small), so problems can be checked after the window is closed.

## v1.2.2 - Dec 6, 2026

**Fixed**
- Playlists got only ~5 songs (e.g. 1 artist, 30 songs asked, 5 given). Spotify can send fewer search results per page than asked (5 instead of 10), and SpotP took a short page as "the end" and stopped. It now keeps going page by page until Spotify really has nothing more.

**Changed**
- The log shows how many search results were checked per artist.
- Check connection tests search paging (page 1 and page 2) and shows Spotify's total.

## v1.2.1 - Dec 6, 2026

**Fixed**
- Playlists with few artists got far fewer songs than asked (1 artist + 100 songs gave 9). The form now allows enough songs per artist and checks enough search results (up to 200) to fill the playlist.
- Songs up to 15 minutes are allowed in new playlists (was 8), so long tracks aren't skipped.
- "1 artists" now reads "1 artist".
- The app shows its correct version number.

**New**
- If Spotify doesn't have enough different songs, the result says so and suggests adding artists.

## v1.2.0 - Dec 6, 2026: The SpotP app

**New**
- **SpotP app** with a click-button interface: My playlists, Backup, YouTube Music & SimpMusic, Settings. No commands to type.
  - Setup wizard: Spotify Premium note, creating the Spotify app (with copy buttons), Client ID check, "Sign in with Spotify".
  - Playlists: New / Edit / Delete with a simple form (name, artists, number of songs, public, no explicit). Preview, Refresh, Open in Spotify.
  - Backup: Back up now, last backup summary, open the backups folder.
  - YouTube Music: guided sign-in (hidden paste box, ad-blocker and privacy warnings), pick playlists, Check matches, Copy, Stop and carry on later.
  - Settings: weekly refresh and backup on/off (sets Task Scheduler), Check connection, sign out, desktop shortcut, Quit.
  - Progress bar with "N of M" and time left, plain-language errors with what to do.
- **Tray icon** next to the clock: Open SpotP, Refresh all playlists, Back up now, Open backups folder, Quit. Notifies you when a job finishes.
- **Start_SpotP.bat** launcher: checks Python (offers to install it), installs add-ons on first start, opens the app without a console window.
- Professional look: Windows 11 style, follows the Windows light/dark setting, blue accent. New flat app icon.
- Private by design: the window is served by SpotP on 127.0.0.1 only, with a random key at every start. Only Spotify and YouTube Music links can be opened.

**Changed**
- YouTube Music copy picks playlists by ID, so playlists with the same name are handled separately.
- Engines report progress for the app (`progress=` in build, backup_all and import_backup).
- README rewritten for normal users first. Personal playlists (e.g. Vice.json) stay off GitHub.

**Fixed**
- Check connection crashed when Spotify answered with an unusual error format.

## v1.1.5 - Dec 6, 2026: YouTube Music matching, round 2 (from --why results)

**Fixed**
- An artist's own remixes were rejected. Spotify lists Skeler's remix of Enya's "Exile" simply as "Exile" by Skeler, while YouTube says "Enya - Exile (Skeler Remix)". A remix by the credited artist now counts as the same song.
- Different songs with the same tag matched ("Crush - Skeler Vision" -> "Code Red - Skeler Vision") and so did similar-looking titles ("In My System" -> "On My Knees"). The song names themselves must match now.
- YouTube titles like "ON MY KNEES // SKELER [OFFICIAL]" scored too low. `//`, `|` and [brackets] are understood now.
- "Extended" versions count as a different recording, like remix and live.
- Saved matches are redone once (match version 3).

## v1.1.4 - Dec 6, 2026

**New**
- `SpotP_YTM.py --why "song"`: shows what YouTube Music finds for a song and why each result matched or not.

**Fixed**
- Crash `UnicodeEncodeError: 'charmap' codec...` when output was saved to a file (`> file.txt`) and a song had Russian or other non-Latin letters. Windows saves such output in an old code page. All scripts now print `?` for letters it can't store instead of crashing.

## v1.1.3 - Dec 6, 2026: Better YouTube Music matching (from the first live dry run)

**Fixed**
- Different songs were matched to one long video ("Runnin' - Skeler Vision", "Crush - Skeler Vision" -> one "Skeler Vision" video). SpotP now compares the song name before Spotify's " - tag".
- Same title by another artist was accepted (IVOXYGEN "LIFESTYLE" -> Skeler "Lifestyle"). A wrong artist now rejects the match.
- Remixes were matched to the original ("Tel Aviv (Lvst Remix)" -> "Tel Aviv"). Remix, live, acoustic, instrumental, cover, slowed and similar must now agree on both sides.
- Russian and other non-Latin titles found nothing (their letters were thrown away). All alphabets are kept now.

**Changed**
- Each playlist now also shows "N duplicates skipped" (the same song twice, or single + album copy), so the numbers add up.
- Old saved matches are thrown away once, so every song gets looked up again with the better matching.

## v1.1.2 - Dec 6, 2026

- YouTube Music setup: added a warning to turn off uBlock Origin (or other blockers) for music.youtube.com. Blockers can hide the `browse` request that `--setup` needs. The warning is in the `--setup` steps, its error message, the README troubleshooting table and NOTES.md.

## v1.1.1 - Dec 6, 2026: First live run fix

**Fixed**
- Search failed with "403 Insufficient client scope" on real Spotify. The `market: "from_token"` setting needs an extra Spotify permission. SpotP now uses a country code (`"US"`) or no country at all. Old playlist files that still say `from_token` keep working.

**Changed**
- Example playlists now search by artist (`artist:"Name"`) instead of `genre:` and plain-word searches. Those mostly returned off-vibe songs (`genre:` searches find almost nothing on Spotify now). Up to 3 songs per artist.

**Fixed (after the second live dry run)**
- Spotify's artist search is loose ("NINA" also returned Nena, Nina Simone and Ninajirachi; "College" returned a Mozart choir). New setting `exact_artist` (on by default) keeps only songs that credit exactly the searched artist.

**New**
- `SpotP_Check.py`: tests the Spotify connection step by step and shows what works. It changes nothing and never prints your token.

## v1.1 - Dec 6, 2026: Backup + YouTube Music / SimpMusic

**New**
- `SpotP_Backup`: backs up every playlist you own or collaborate on, plus Liked Songs, to a dated folder: one JSON file, a CSV per playlist (works with TuneMyMusic/Soundiiz), and a list of followed playlists.
- `SpotP_YTM`: copies a backup to YouTube Music and so to SimpMusic. It matches songs by title, artist and length, tries official audio first and then music videos, and lists songs it couldn't find. Re-runs only add missing songs and never delete. It carries on where it stopped after an internet drop or Ctrl+C.
- Launchers `SpotP_Backup.bat` and `SpotP_YTM.bat`. Backups can run weekly through Task Scheduler.
- `NOTES.md` with Spotify's 2026 limits and the to-do list.

**Changed**
- SpotP now asks Spotify for read access to Liked Songs and collaborative playlists. The browser opens once on the next run to approve it.
- `.gitignore` also keeps the YouTube sign-in, backups and match files off GitHub.

## v1.0 - Dec 2, 2026: First release

- Spotify playlist maker: builds and refreshes playlists in your account from simple settings.
- One `.json` per playlist in `playlists\`, a shared Client ID, and weekly refresh through Task Scheduler.
- Can be used from other apps: `import SpotP`, `SpotP.build("MyMix")`.
