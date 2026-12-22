@echo off
rem Creates KeyClack's Python environment (outside OneDrive) and installs what it needs.
set "VENV=%LOCALAPPDATA%\keyboard-sounds-venv"
where python >nul 2>nul || (
    echo Python is not installed. Get it from https://www.python.org/downloads/ and tick "Add to PATH".
    pause
    exit /b 1
)
if not exist "%VENV%\Scripts\python.exe" python -m venv "%VENV%" || goto :fail
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%~dp0requirements.txt" || goto :fail
echo KeyClack is ready. Double-click "Start KeyClack.bat" to open it.
if not "%1"=="nopause" pause
exit /b 0
:fail
echo Setup failed. See the messages above.
pause
exit /b 1
