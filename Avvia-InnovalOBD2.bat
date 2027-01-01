@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title InnovalOBD2

set "PYMODE="

py -3 -c "import sys" >nul 2>&1
if %ERRORLEVEL%==0 (
  set "PYMODE=py"
  goto :run
)

for /f "delims=" %%I in ('where python 2^>nul') do (
  echo %%I | find /i "\WindowsApps\" >nul
  if errorlevel 1 (
    "%%I" -c "import sys" >nul 2>&1
    if not errorlevel 1 (
      set "PYMODE=python"
      set "PYEXE=%%I"
      goto :run
    )
  )
)

echo Python 3 non trovato.
echo I collegamenti del Microsoft Store non sono un'installazione di Python.
echo Installare Python 3.10 o successivo da https://www.python.org/downloads/
echo Durante l'installazione selezionare "Add python.exe to PATH" e il componente tcl/tk.
pause
exit /b 1

:run
if "%PYMODE%"=="py" (
  py -3 -c "import matplotlib" >nul 2>&1
  if errorlevel 1 (
    echo Installazione di matplotlib...
    py -3 -m pip install -r requirements.txt
    if errorlevel 1 goto :fail
  )
  py -3 -m innovalobd2
  goto :end
)

"%PYEXE%" -c "import matplotlib" >nul 2>&1
if errorlevel 1 (
  echo Installazione di matplotlib...
  "%PYEXE%" -m pip install -r requirements.txt
  if errorlevel 1 goto :fail
)
"%PYEXE%" -m innovalobd2
goto :end

:fail
echo Avvio non riuscito.
pause
exit /b 1

:end
if errorlevel 1 pause
