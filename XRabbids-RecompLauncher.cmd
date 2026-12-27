@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--launcher-prepare" goto prepare
if not exist "%~dp0game\XRabbids.exe" (
  echo XRabbids is not prepared. Use RecompLauncher Easy Setup and provide your own game copy.
  exit /b 2
)
call "%~dp0game\XRabbids.exe" %*
exit /b %errorlevel%
:prepare
shift
"%~dp0bundle\python\python.exe" -m installer.recomplauncher --launcher-prepare %*
exit /b %errorlevel%
