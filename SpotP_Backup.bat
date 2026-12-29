@echo off
rem SpotP_Backup - double-click to back up all your Spotify playlists into the backups folder.
rem   SpotP_Backup.bat --no-liked   skip Liked Songs
rem   SpotP_Backup.bat auto         (Task Scheduler) no pause, output saved to Documents\sky_Apps\SpotP\SpotP_log.txt
cd /d "%~dp0"
if /i "%~1"=="auto" (
    python SpotP_App.py --auto backup %2
) else (
    python SpotP_Backup.py %*
    pause
)
