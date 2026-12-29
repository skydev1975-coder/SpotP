@echo off
rem SpotP - double-click to refresh ALL playlists now.
rem   SpotP.bat MyMix       refresh only playlists\MyMix.json
rem   SpotP.bat auto        (Task Scheduler) no pause, output saved to Documents\sky_Apps\SpotP\SpotP_log.txt
rem   SpotP.bat auto MyMix  same, only MyMix
cd /d "%~dp0"
if /i "%~1"=="auto" (
    python SpotP_App.py --auto refresh %2 %3
) else (
    python SpotP.py %*
    pause
)
