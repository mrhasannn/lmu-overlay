@echo off
rem Python sadece exe'yi uretmek icin bir kez gerekir. Uretilen exe Python istemez.
cd /d "%~dp0"
if not exist lmu_reader\lmu_data.py (
  echo HATA: lmu_reader klasoru bulunamadi. Zip'in tamamini cikar, sadece lmu_hybrid.py'yi kopyalama.
  pause
  exit /b 1
)
python -m pip install pyside6 pyinstaller || goto :err
python -m PyInstaller --onefile --noconsole --name LMUHybrid --paths . ^
  --hidden-import lmu_reader.lmu_data --hidden-import lmu_reader.lmu_mmap ^
  --hidden-import corner_coach --hidden-import track_map ^
  lmu_hybrid.py || goto :err
echo.
echo Hazir: dist\LMUHybrid.exe
pause
exit /b 0
:err
echo Hata olustu.
pause
