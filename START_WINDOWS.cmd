@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto fail
)
if not exist ".venv\cineus-skia-ready" (
  .venv\Scripts\python.exe -m pip install -r requirements.lock || goto fail
  echo ok>.venv\cineus-skia-ready
)
if not exist "dist\index.html" (
  call npm ci || goto fail
  call npm run build || goto fail
)
echo Cineus Next - Press Ctrl+C here to stop.
.venv\Scripts\python.exe run.py || goto fail
exit /b
:fail
echo Check Python 3.12, Node.js 24 and the messages above.
pause
exit /b 1
