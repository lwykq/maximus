@echo off
rem Double-click to start Maximus. The first start gets what he needs.
setlocal
title Maximus
cd /d "%~dp0"
if not exist "pyproject.toml" goto nofiles
if exist ".setting-up" goto setup
if not exist ".venv\Scripts\pythonw.exe" goto setup

:start
start "" ".venv\Scripts\pythonw.exe" -m maximus
exit /b 0

:setup
echo.
echo   Ave! Setting up Maximus. This happens only once and takes a few minutes.
echo.
echo setting up> ".setting-up"
if not exist ".setting-up" goto nowrite
call :finduv
if defined UV goto sync
echo   He needs uv, a small free tool that gets the right Python for him.
echo   It's made by Astral: https://docs.astral.sh/uv
echo.
choice /c YN /n /m "  Install uv now? [Y/N] "
if errorlevel 2 goto nouv
echo.
winget install --id astral-sh.uv --exact --source winget
call :finduv
if not defined UV goto nouv

:sync
echo   Getting his parts...
echo.
"%UV%" sync --no-dev --locked
if errorlevel 1 goto failed
del ".setting-up"
echo.
choice /c YN /n /m "  Done! Put a Maximus icon on your desktop? [Y/N] "
if not errorlevel 2 ".venv\Scripts\python.exe" -m maximus --shortcut
goto start

:finduv
rem A program that was only just installed isn't always on the PATH yet.
set "UV="
for /f "delims=" %%u in ('where uv.exe 2^>nul') do if not defined UV set "UV=%%u"
if not defined UV if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV=%USERPROFILE%\.local\bin\uv.exe"
if not defined UV if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe" set "UV=%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe"
if not defined UV if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UV=%USERPROFILE%\.cargo\bin\uv.exe"
exit /b 0

:nofiles
echo.
echo   Maximus can't find the rest of his files.
echo   Unzip the whole folder first: right-click the zip and pick Extract All. Then start him from there.
goto stop

:nowrite
echo   He can't save anything in this folder. Move it somewhere else, like your Desktop, and start him again.
goto stop

:nouv
echo.
echo   Without uv he can't set himself up. Get it from https://docs.astral.sh/uv and start him again.
goto stop

:failed
echo.
echo   That didn't work. Check your internet and start him again. He carries on where he stopped.

:stop
echo.
pause
exit /b 1
