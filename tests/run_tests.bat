@echo off
rem Run collector logic tests (uses tests/stub, no real WeChat needed)
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if exist ".venv\Scripts\python.exe" (
  .venv\Scripts\python.exe tests\test_collect.py
) else (
  python tests\test_collect.py
)
pause
