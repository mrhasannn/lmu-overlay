@echo off
rem Python sadece exe'yi uretmek icin bir kez gerekir. Uretilen exe Python istemez.
python -m pip install pyside6 pyinstaller || goto :err
python -m PyInstaller --onefile --noconsole --name LMUHybrid ^
  --hidden-import lmu_reader.lmu_data --hidden-import lmu_reader.lmu_mmap ^
  lmu_hybrid.py || goto :err
echo.
echo Hazir: dist\LMUHybrid.exe
pause
exit /b 0
:err
echo Hata olustu.
pause
