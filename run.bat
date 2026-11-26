@echo off
title Image Viewer Launcher
cd /d "%~dp0"
echo Image Viewer launcher

set "PY="
where py >nul 2>nul
if %errorlevel% EQU 0 set "PY=py"
if defined PY goto deps

rem Skip the Microsoft Store python.exe stub, keep the last real PATH python.
for /f "delims=" %%P in ('where python 2^>nul') do (
    echo %%P | find /i "WindowsApps" >nul
    if errorlevel 1 set "PY=%%P"
)
if defined PY goto deps

rem WorkBuddy bundled Python fallback.
for /d %%D in ("%USERPROFILE%\.workbuddy\binaries\python\versions\*") do (
    if exist "%%D\python.exe" set "PY=%%D\python.exe"
)
if defined PY goto deps
goto nopython

:deps
echo Using Python: %PY%
"%PY%" -m pip show Pillow >nul 2>nul
if errorlevel 1 "%PY%" -m pip install Pillow
"%PY%" -m pip show pyglet >nul 2>nul
if errorlevel 1 "%PY%" -m pip install pyglet

:start
echo Starting Image Viewer...
"%PY%" gameview.py
if errorlevel 1 goto fail
exit /b 0

:nopython
echo Python was not found.
echo Install Python 3.10+ from https://www.python.org/downloads/
echo and make sure "Add Python to PATH" is checked, then run this again.
pause
exit /b 1

:fail
echo.
echo Image Viewer exited with an error. Please copy the message above.
pause
exit /b 1
