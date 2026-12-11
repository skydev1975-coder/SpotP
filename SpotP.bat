@echo off
rem SpotP - double-click to refresh ALL playlists now.
rem   SpotP.bat MyMix       refresh only playlists\MyMix.json
rem   SpotP.bat auto        (Task Scheduler) no pause, output saved to SpotP_log.txt
rem   SpotP.bat auto MyMix  same, only MyMix
cd /d "%~dp0"
if /i "%~1"=="auto" (
    echo ==== %date% %time% >> SpotP_log.txt
    python SpotP.py %2 %3 >> SpotP_log.txt 2>&1
) else (
    python SpotP.py %*
    pause
)
