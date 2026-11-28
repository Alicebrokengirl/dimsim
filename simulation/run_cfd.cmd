@echo off
setlocal
if defined DYM_WSL_DISTRO (
  wsl.exe -d %DYM_WSL_DISTRO% --cd "%~dp0." -- bash ./run_cfd.sh %*
) else (
  wsl.exe --cd "%~dp0." -- bash ./run_cfd.sh %*
)
exit /b %errorlevel%
