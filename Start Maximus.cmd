@echo off
rem Double-click to start Maximus. The first start gets what he needs.
rem Everything he gets goes in this folder. The only other thing it makes is an icon on your desktop.
setlocal
title Maximus
cd /d "%~dp0"
if not exist "pyproject.toml" goto nofiles
if exist ".setting-up" goto setup
if not exist ".venv\Scripts\pythonw.exe" goto setup
rem A new version can need new parts.
fc /b "uv.lock" ".venv\parts.lock" >nul 2>&1 || goto setup

:start
set WAS="new"
if exist ".venv\folder.txt" set /p WAS=<".venv\folder.txt"
if not %WAS%=="%~dp0" call :moved
start "" ".venv\Scripts\pythonw.exe" -m maximus
exit /b 0

:setup
set "NEW="
if not exist ".venv\Scripts\pythonw.exe" set "NEW=1"
if exist ".setting-up" set "NEW=1"
echo.
if defined NEW echo   Ave! Maximus is getting ready. This can take a few minutes, but only the first time.
if not defined NEW echo   Maximus is getting his new parts.
echo   You don't have to do anything. He shows up on your screen when he's done.
echo.
if defined NEW echo   What's happening: he gets Python and the free tools he's made of, a few hundred MB.
if defined NEW echo   It all goes in this folder. The only other thing you get is an icon on your desktop.
if defined NEW echo   Changed your mind? Close this window and delete the folder.
echo.
if defined NEW echo setting up> ".setting-up"
if defined NEW if not exist ".setting-up" goto nowrite
rem uv is the free tool by Astral that gets the right Python and his parts. It comes with the zip.
set "UV=%~dp0uv\uv.exe"
if not exist "%UV%" set "UV=uv.exe"
rem Python stays in this folder too, and Windows doesn't get told about it.
set "UV_CACHE_DIR=%~dp0.setup"
set "UV_PYTHON_INSTALL_DIR=%~dp0.python"
set "UV_PYTHON_PREFERENCE=only-managed"
set "UV_PYTHON_INSTALL_REGISTRY=0"
set "UV_PYTHON_INSTALL_BIN=0"
"%UV%" sync --no-dev --locked
if errorlevel 1 goto failed
copy /y "uv.lock" ".venv\parts.lock" >nul
>".venv\folder.txt" echo "%~dp0"
if exist ".setup" rmdir /s /q ".setup"
if defined NEW ".venv\Scripts\python.exe" -m maximus --shortcut
if exist ".setting-up" del ".setting-up"
goto start

:moved
rem His folder has a new name or place, so he has to find his Python again and the icon needs the new address.
set "PY="
for /d %%p in (".python\cpython-*") do if exist "%%~fp\python.exe" set "PY=%%~fp"
if defined PY "%PY%\python.exe" -m venv --upgrade --without-pip ".venv"
if not %WAS%=="new" ".venv\Scripts\python.exe" -m maximus --shortcut
>".venv\folder.txt" echo "%~dp0"
exit /b 0

:nofiles
echo.
echo   Maximus can't find the rest of his files.
echo   Unzip the whole folder first: right-click the zip and pick Extract All. Then start him from there.
goto stop

:nowrite
echo   He can't save anything in this folder. Move it somewhere else, like your Desktop, and start him again.
goto stop

:failed
echo.
echo   That didn't work. Check your internet and start him again. He carries on where he stopped.

:stop
echo.
pause
exit /b 1
