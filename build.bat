@echo off
echo === PyCode IDE — Build ===
echo.

pip install pyinstaller pywin32
if errorlevel 1 (
    echo [ERROR] pip install failed
    pause
    exit /b 1
)

echo Building exe...
pyinstaller --onefile --noconsole ^
    --name PyCode ^
    --icon pycode.ico ^
    --add-data "ui;ui" ^
    --add-data "pycode.png;." ^
    --hidden-import win32crypt ^
    main.py

if errorlevel 1 (
    echo [ERROR] PyInstaller build failed
    pause
    exit /b 1
)

echo.
echo Done! exe is in dist\PyCode.exe
echo Copy dist\PyCode.exe + pycode.png to your USB drive.
echo A data\ folder will be created next to it on first run.
pause
