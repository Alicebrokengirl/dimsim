@echo off
setlocal
if not defined DYM_ISAAC_PYTHON set "DYM_ISAAC_PYTHON=C:\isaac\venv\Scripts\python.exe"
if not exist "%DYM_ISAAC_PYTHON%" (
  echo Set DYM_ISAAC_PYTHON to the Isaac Sim Python executable.
  exit /b 1
)
set "OMNI_KIT_ACCEPT_EULA=YES"
"%DYM_ISAAC_PYTHON%" "%~dp0native_show.py" %*
exit /b %errorlevel%
