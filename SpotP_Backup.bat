@echo off
rem SpotP_Backup - double-click to back up all your Spotify playlists into the backups folder.
rem   SpotP_Backup.bat --no-liked   skip Liked Songs
rem   SpotP_Backup.bat auto         (Task Scheduler) no pause, output saved to SpotP_log.txt
cd /d "%~dp0"
if /i "%~1"=="auto" (
    echo ==== %date% %time% backup >> SpotP_log.txt
    python SpotP_Backup.py %2 >> SpotP_log.txt 2>&1
) else (
    python SpotP_Backup.py %*
    pause
)
