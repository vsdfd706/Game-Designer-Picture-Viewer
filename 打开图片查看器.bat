@echo off
title Image Viewer
rem Run from the directory that contains this script, so a cloned repo works anywhere.
cd /d "%~dp0"

rem Pick a working Python. Prefer the bundled one on this machine, then py,
rem then a real python.exe on PATH (skipping the Microsoft Store stub).
set "PY="
for /d %%D in ("%USERPROFILE%\.workbuddy\binaries\python\versions\*") do (
    if exist "%%D\python.exe" set "PY=%%D\python.exe"
)
if not defined PY (
    where py >nul 2>nul
    if not errorlevel 1 set "PY=py"
)
if not defined PY (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        echo %%P | "%SystemRoot%\System32\find.exe" /i /v "WindowsApps" >nul
        if not errorlevel 1 set "PY=%%P"
    )
)
if not defined PY (
    echo Python not found. Install Python 3.10+ and check "Add to PATH".
    pause
    exit /b 1
)

echo Using Python: %PY%
"%PY%" -m pip show Pillow >nul 2>nul
if errorlevel 1 "%PY%" -m pip install Pillow
"%PY%" -m pip show pyglet >nul 2>nul
if errorlevel 1 "%PY%" -m pip install pyglet

"%PY%" gameview.py
if errorlevel 1 (
    echo.
    echo Viewer exited with an error. Copy the message above.
    pause
)
