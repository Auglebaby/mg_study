@echo off
setlocal
pushd "%~dp0.."
if not exist "wenhao_service\.venv\Scripts\python.exe" (
  echo Install requirements-dev.txt in backend\wenhao_service\.venv first.
  pause
  popd
  exit /b 1
)
echo Portal:    http://127.0.0.1:18747/portal/
echo Workbench: http://127.0.0.1:18747/workbench/?demo=1
"wenhao_service\.venv\Scripts\python.exe" -B -X utf8 -m wenhao_service.portal --demo
if errorlevel 1 pause
popd
