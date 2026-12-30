@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
py -3.11 -I -c "import sys" >nul 2>nul
if errorlevel 1 (
    python -I -B -X utf8 check_chat.py
) else (
    py -3.11 -I -B -X utf8 check_chat.py
)
set "RC=%ERRORLEVEL%"
popd
pause
exit /b %RC%
