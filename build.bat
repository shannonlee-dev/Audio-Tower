@echo off
setlocal
rem pushd supports a WSL UNC project path by allocating a temporary drive.
pushd "%~dp0"
if errorlevel 1 goto location_error

rem uv creates .venv-win from pyproject.toml and uv.lock.
set "UV=uv"
where uv >nul 2>&1
if not errorlevel 1 goto uv_ready
py -3 -c "import sys; assert sys.version_info >= (3, 12), 'Python 3.12+ is required'" >nul 2>&1
if errorlevel 1 goto python_error
set "UV=py -3 -m uv"
py -3 -m uv --version >nul 2>&1
if not errorlevel 1 goto uv_ready
py -3 -m pip install --user --upgrade uv
if errorlevel 1 goto uv_error
:uv_ready
set "UV_PROJECT_ENVIRONMENT=.venv-win"
rem The project often lives on a WSL share, where hardlinks fail.
set "UV_LINK_MODE=copy"
%UV% sync --locked
if not "%errorlevel%"=="0" goto failed
set "SPEAKING_PYTHON=.venv-win\Scripts\python.exe"
"%SPEAKING_PYTHON%" -m unittest discover -s tests -v
if not "%errorlevel%"=="0" goto failed
if not defined VOLUME_BOOSTER_ROOT set "VOLUME_BOOSTER_ROOT=%USERPROFILE%\__dev\volume-booster"
dotnet publish "%VOLUME_BOOSTER_ROOT%\src\VolumeBooster.ConsoleHost" -c Release -r win-x64 --self-contained false -o "%VOLUME_BOOSTER_ROOT%\publish\console"
if errorlevel 1 goto failed
"%SPEAKING_PYTHON%" -m PyInstaller --noconfirm --clean AudioTower.spec
if not "%errorlevel%"=="0" goto failed
if not exist "dist\AudioTower\AudioTower.exe" goto failed
"%SPEAKING_PYTHON%" scripts\package_release.py
if errorlevel 1 goto failed

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-shortcut.ps1" -ExecutablePath "%~dp0dist\AudioTower\AudioTower.exe"
if errorlevel 1 goto shortcut_error
echo.
echo Build succeeded: %~dp0dist\AudioTower\AudioTower.exe
echo Installed app and desktop shortcut: Audio Tower
popd
if /i not "%~1"=="--no-pause" pause
exit /b 0

:python_error
echo ERROR: Install uv, or Windows Python 3.12 or newer with the Python launcher.
goto failed
:uv_error
echo ERROR: Could not install uv. Install it from https://docs.astral.sh/uv/ and retry.
goto failed
:shortcut_error
echo ERROR: EXE was built, but shortcut installation failed. Close the app and retry.
goto failed
:failed
echo ERROR: Build or installation failed. See the error above.
popd
if /i not "%~1"=="--no-pause" pause
exit /b 1
:location_error
echo ERROR: Cannot access the project folder.
if /i not "%~1"=="--no-pause" pause
exit /b 1
