@echo off
cd /d "%~dp0"
if not exist .venv (
    echo Premiere installation, patiente quelques minutes...
    py -3 -m venv .venv || python -m venv .venv
    call .venv\Scripts\activate.bat
    python -m pip install --upgrade pip
    pip install -r requirements.txt
) else (
    call .venv\Scripts\activate.bat
)
python run.py %*
if errorlevel 1 pause
