@echo off
rem Installs what is missing and starts the application. Double-click this file.
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
    echo Creating the Python environment...
    py -3.13 -m venv .venv 2>nul || py -3.12 -m venv .venv 2>nul || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo Python was not found. Install Python 3.13 from https://www.python.org/downloads/
    pause
    exit /b 1
)
if not exist ".venv\installed.txt" (
    echo Installing packages. This takes a few minutes the first time...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto failed
    echo done> ".venv\installed.txt"
)
if not exist "data\processed\erp.db" (
    echo Loading the sample data...
    ".venv\Scripts\python.exe" scripts\setup_database.py || goto failed
)
echo Starting. The application opens in your browser at http://localhost:8510
echo Keep this window open. Close it to stop the application, and start again after changing .env.
".venv\Scripts\python.exe" -m streamlit run app.py
echo.
echo The application has stopped. If you did not stop it, read the message above.
echo If the message says that port 8510 is not available, the application is already open: go to http://localhost:8510
pause
exit /b
:failed
echo Something went wrong. Read the message above.
pause
exit /b 1
