@echo off
setlocal
cd /d "%~dp0"
set "TESTPILOT_DB=%~dp0data\testpilot_collab.db"
set "TESTPILOT_DEV_MODE=1"
set "TESTPILOT_AUTH_REQUIRED=1"
if not defined TESTPILOT_PROVIDER if exist ".local-model\qwen.gguf" set "TESTPILOT_PROVIDER=qwen-cpu"
echo TestPilot collaboration http://127.0.0.1:8001/app/
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m uvicorn testpilot.api:app --app-dir src --host 127.0.0.1 --port 8001
) else (
  uv run python -m uvicorn testpilot.api:app --app-dir src --host 127.0.0.1 --port 8001
)
if errorlevel 1 pause
