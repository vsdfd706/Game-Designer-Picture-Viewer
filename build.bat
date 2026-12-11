@echo off
title Image Viewer Builder
cd /d "%~dp0"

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
echo Cleaning old build cache...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist ImageViewer.spec del ImageViewer.spec

echo Installing dependencies...
"%PY%" -m pip install -U Pillow pyinstaller pyglet

echo Building EXE...
"%PY%" -m PyInstaller --onefile --noconsole --name ImageViewer ^
    --icon app.ico ^
    --hidden-import PIL.ImageGrab ^
    --hidden-import pyglet ^
    --hidden-import pyglet.gl ^
    --hidden-import pyglet.graphics ^
    --hidden-import pyglet.image ^
    --hidden-import pyglet.shapes ^
    --hidden-import pyglet.sprite ^
    --hidden-import pyglet.window ^
    --hidden-import pyglet.clock ^
    --hidden-import pyglet.text ^
    --hidden-import ui ^
    --hidden-import ui.theme ^
    --hidden-import ui.widgets ^
    --collect-all pyglet ^
    gameview.py

echo Done!
if exist dist\ImageViewer.exe (
    echo SUCCESS: dist\ImageViewer.exe
    explorer dist
) else (
    echo FAILED: check errors above
)
pause
exit /b 0

:nopython
echo Python was not found.
echo Install Python 3.10+ from https://www.python.org/downloads/
echo and make sure "Add Python to PATH" is checked, then run this again.
pause
exit /b 1
