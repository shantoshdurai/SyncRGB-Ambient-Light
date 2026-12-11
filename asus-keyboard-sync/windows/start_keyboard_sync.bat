@echo off
setlocal
for %%I in ("%~dp0..") do set "APP_DIR=%%~fI"

set "PY_EXE="
for /f "delims=" %%I in ('python -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
if not defined PY_EXE (
    for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
)
if not defined PY_EXE (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY_EXE=%%D\python.exe"
    )
)

if not defined PY_EXE (
    echo Python not found. Double-click install_rgb.bat first!
    pause
    exit /b 1
)

"%PY_EXE%" "%APP_DIR%\keyboard_sync.py" --fps 40 --smoothing 0.15 --threshold 1 --background %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="130" exit /b 130
if not "%RC%"=="0" (
    pause
    exit /b %RC%
)
exit /b 0
