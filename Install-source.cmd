@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv || goto error
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto error
".venv\Scripts\python.exe" download_models.py || goto error
echo Done. Launch .venv\Scripts\pythonw.exe dot_voice_gui.py
pause
exit /b 0
:error
echo Installation failed. See the error above.
pause
exit /b 1
