@echo off
setlocal
title Deskmate
cd /d "%~dp0"
echo.
if not exist "setup.py" (
  echo   Unpack the whole zip first: right-click it, choose Extract All, and run Start in the new folder.
  goto stop
)
set "PY=runtime\python\python.exe"
set "FROM=https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
if exist "%PY%" goto setup
echo   Getting Python, 21 MB...
if not exist runtime mkdir runtime
curl.exe -L --fail --retry 5 -# -o runtime\python.tar.gz "%FROM%" || goto failed
certutil -hashfile runtime\python.tar.gz SHA256 | findstr /i 8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932 >nul || goto failed
tar.exe -xf runtime\python.tar.gz -C runtime || goto failed
del runtime\python.tar.gz
:setup
"%PY%" -I setup.py %* || goto stop
exit /b 0
:failed
echo.
echo   Python could not be downloaded. Check the internet connection and run Start again.
:stop
echo.
pause
exit /b 1
