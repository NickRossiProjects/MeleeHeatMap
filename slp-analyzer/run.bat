@echo off
rem Sets up once, then reads the replays. Options are passed through: run.bat --since 2026-10-01
setlocal
set "VENV=%USERPROFILE%\.bubble-theory\analyzer\venv"
if not exist "%VENV%\Scripts\python.exe" py -3.12 -m venv "%VENV%" || goto fail
rem Install only when requirements.txt differs from what was last installed.
fc /b "%~dp0requirements.txt" "%VENV%\installed.txt" >nul 2>&1
if errorlevel 1 (
    "%VENV%\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt" || goto fail
    copy /y "%~dp0requirements.txt" "%VENV%\installed.txt" >nul
)
"%VENV%\Scripts\python.exe" "%~dp0analyze.py" %* || goto fail
exit /b 0
:fail
echo.
echo Something went wrong. The message above says what.
pause
exit /b 1
