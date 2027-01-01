@echo off
setlocal
cd /d "%~dp0"
title InnovalOBD2

where py >nul 2>&1
if %ERRORLEVEL%==0 (
  py -3 -c "import matplotlib" >nul 2>&1
  if errorlevel 1 (
    echo Installazione di matplotlib...
    py -3 -m pip install -r requirements.txt
  )
  py -3 -m innovalobd2
  goto :end
)

where python >nul 2>&1
if %ERRORLEVEL%==0 (
  python -c "import matplotlib" >nul 2>&1
  if errorlevel 1 (
    echo Installazione di matplotlib...
    python -m pip install -r requirements.txt
  )
  python -m innovalobd2
  goto :end
)

echo Python 3 non trovato.
echo Installare Python 3.10 o successivo da https://www.python.org/downloads/
echo Durante l'installazione selezionare "Add python.exe to PATH" e il componente tcl/tk.
pause
exit /b 1

:end
if errorlevel 1 pause
