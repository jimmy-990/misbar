@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo This deletes the MISBAR database and rebuilds the demo data on next start.
pause
if exist data\misbar.db del /q data\misbar.db data\misbar.db-wal data\misbar.db-shm 2>nul
echo Done. Run run_windows.bat
pause
