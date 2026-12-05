@echo off
rem Arranca SecondBrain. La primera vez abre el configurador.
cd /d "%~dp0"
set UV_SYSTEM_CERTS=1
where uv >nul 2>nul
if not errorlevel 1 goto run
echo No se encontro "uv", necesario para ejecutar SecondBrain.
set /p ANSWER=Instalarlo ahora con winget? (s/N):
if /i not "%ANSWER%"=="s" goto missing
winget install --id astral-sh.uv -e
echo Cierra esta ventana y vuelve a ejecutar start.bat.
pause
exit /b 0
:missing
echo Instalalo desde https://docs.astral.sh/uv/ y vuelve a ejecutar start.bat.
pause
exit /b 1
:run
call uv run --python 3.12 --no-dev secondbrain %*
if errorlevel 1 pause
