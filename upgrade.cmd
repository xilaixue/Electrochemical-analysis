@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
py -3.11 -I -c "import sys" >nul 2>nul
if errorlevel 1 (
    python -I -B -X utf8 install.py --choose-project --upgrade
) else (
    py -3.11 -I -B -X utf8 install.py --choose-project --upgrade
)
set "RC=%ERRORLEVEL%"
popd
pause
exit /b %RC%
