@echo off
cd /d "%~dp0"
echo ============================================
echo   Django Local Server Launcher
echo ============================================
echo.
echo Starting server at http://127.0.0.1:8000/ ...
echo Press Ctrl+C to stop.
echo.

start http://127.0.0.1:8000/

call venv\Scripts\activate.bat
python manage.py runserver

echo.
echo Server stopped. Press any key to exit...
pause >nul