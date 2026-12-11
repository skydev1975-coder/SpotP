@echo off
rem SpotP_YTM - copy your latest SpotP backup to YouTube Music (and SimpMusic).
rem   SpotP_YTM.bat --setup        sign in to YouTube Music once
rem   SpotP_YTM.bat --dry-run      show matches, change nothing
rem   SpotP_YTM.bat "Liked Songs"  only that playlist
cd /d "%~dp0"
python SpotP_YTM.py %*
pause
