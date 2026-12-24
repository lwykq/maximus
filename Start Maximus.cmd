@echo off
rem Double-click to start Maximus. The first start gets what he needs.
setlocal
title Maximus
cd /d "%~dp0"
if not exist "pyproject.toml" goto nofiles
if exist ".setting-up" goto setup
if not exist ".venv\Scripts\pythonw.exe" goto setup
rem A new version can need new parts.
fc /b "uv.lock" ".venv\parts.lock" >nul 2>&1 || goto setup

:start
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
if defined NEW echo setting up> ".setting-up"
if defined NEW if not exist ".setting-up" goto nowrite
call :finduv
if not defined UV call :getuv
if not defined UV goto failed
"%UV%" sync --no-dev --locked
if errorlevel 1 goto failed
copy /y "uv.lock" ".venv\parts.lock" >nul
if exist ".setup" rmdir /s /q ".setup"
if defined NEW ".venv\Scripts\python.exe" -m maximus --shortcut
if exist ".setting-up" del ".setting-up"
goto start

:finduv
rem uv is the free tool by Astral that gets the right Python and his parts.
set "UV="
for /f "delims=" %%u in ('where uv.exe 2^>nul') do if not defined UV set "UV=%%u"
if not defined UV if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV=%USERPROFILE%\.local\bin\uv.exe"
exit /b 0

:getuv
rem Nobody has to install it. He uses his own copy in this folder and throws it away when he's done.
set "UV_CACHE_DIR=%~dp0.setup\parts"
set "SYS=%SystemRoot%\System32"
if not exist ".setup" mkdir ".setup"
echo   Getting uv, the tool that sets him up...
"%SYS%\curl.exe" -fsSL --retry 3 -o ".setup\uv.zip" "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip"
if errorlevel 1 exit /b 1
"%SYS%\certutil.exe" -hashfile ".setup\uv.zip" SHA256 | "%SYS%\findstr.exe" /i "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f" >nul
if errorlevel 1 exit /b 1
"%SYS%\tar.exe" -xf ".setup\uv.zip" -C ".setup"
if exist ".setup\uv.exe" set "UV=%~dp0.setup\uv.exe"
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
