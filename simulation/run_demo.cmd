@echo off
setlocal
if not defined DYM_ISAAC_PYTHON set "DYM_ISAAC_PYTHON=C:\isaac\venv\Scripts\python.exe"
if not exist "%DYM_ISAAC_PYTHON%" (
  echo Set DYM_ISAAC_PYTHON to the Python executable with Isaac Sim 5.1.
  exit /b 1
)
set "OMNI_KIT_ACCEPT_EULA=YES"
"%DYM_ISAAC_PYTHON%" "%~dp0isaac_app.py" %*
exit /b %errorlevel%
