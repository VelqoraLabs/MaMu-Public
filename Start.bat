@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 goto try_py
python violet.py
if errorlevel 1 goto failed
exit /b 0
:try_py
where py >nul 2>&1
if errorlevel 1 goto missing
py -3 violet.py
if errorlevel 1 goto failed
exit /b 0
:missing
echo Python not found. Python 3.10 or newer is required.
pause
exit /b 1
:failed
echo.
echo MaMu Player could not start. See the error above.
echo Log: %LOCALAPPDATA%\MaMuPublic\error.log
pause
exit /b 1
