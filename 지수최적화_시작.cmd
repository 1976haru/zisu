@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto nopython
python zisu_player\launch.py
if errorlevel 1 pause
exit /b
:nopython
echo Python is not installed. Install it from python.org and run this file again.
pause
