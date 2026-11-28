@echo off
setlocal
if not defined DYM_ISAAC_PYTHON set "DYM_ISAAC_PYTHON=C:\isaac\venv\Scripts\python.exe"
set "OMNI_KIT_ACCEPT_EULA=YES"
"%DYM_ISAAC_PYTHON%" "%~dp0render_scene.py"
