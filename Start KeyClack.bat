@echo off
rem Double-click to open KeyClack. First run sets things up automatically.
set "VENV=%LOCALAPPDATA%\keyboard-sounds-venv"
if not exist "%VENV%\Scripts\pythonw.exe" (
    echo First run: setting up KeyClack. This takes a minute...
    call "%~dp0Setup.bat" nopause || exit /b 1
)
start "" "%VENV%\Scripts\pythonw.exe" "%~dp0KeyClack.pyw"
