@echo off
setlocal
rem LMU Hybrid - clean Racelogic-enabled Windows build
cd /d "%~dp0"
echo.
echo Building from: %CD%
echo.

if not exist lmu_reader\lmu_data.py (
  echo ERROR: lmu_reader folder is missing. Extract the COMPLETE project ZIP first.
  goto :err
)
if not exist assets\racelogic_lap.png (
  echo ERROR: assets\racelogic_lap.png is missing.
  goto :err
)
if not exist assets\racelogic_delta.png (
  echo ERROR: assets\racelogic_delta.png is missing.
  goto :err
)
findstr /C:"Racelogic Lap Timer" control_panel.py >nul || goto :missing_source
findstr /C:"Racelogic Delta" control_panel.py >nul || goto :missing_source
findstr /C:"LapTimerBox(cfg)" lmu_hybrid.py >nul || goto :missing_source
findstr /C:"DeltaBox(cfg)" lmu_hybrid.py >nul || goto :missing_source

python -m pip install --upgrade pyside6 pyinstaller || goto :err

rem Remove old build output/spec so an earlier build cannot be reused.
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist LMUHybrid.spec del /q LMUHybrid.spec

python -m PyInstaller --clean --noconfirm --onefile --noconsole --name LMUHybrid --paths . ^
  --hidden-import control_panel --hidden-import perf_box ^
  --hidden-import lmu_reader.lmu_data --hidden-import lmu_reader.lmu_mmap ^
  --hidden-import corner_coach --hidden-import track_map ^
  --add-data "assets;assets" lmu_hybrid.py || goto :err

if not exist dist\LMUHybrid.exe (
  echo ERROR: PyInstaller finished but dist\LMUHybrid.exe was not created.
  goto :err
)
echo.
echo SUCCESS: dist\LMUHybrid.exe
echo This build includes the Racelogic Lap Timer and Racelogic Delta controls.
pause
exit /b 0

:missing_source
echo ERROR: These source files do not contain the Racelogic integration.
echo Extract the newest lmu-overlay-main-racelogic-integrated ZIP and build from that folder.
goto :err

:err
echo.
echo BUILD FAILED. Review the error above.
pause
exit /b 1
