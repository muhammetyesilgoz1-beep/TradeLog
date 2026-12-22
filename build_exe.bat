@echo off
setlocal
cd /d "%~dp0"
title TradeLog - Windows Build

echo [1/3] Python paketleri kuruluyor...
py -m pip install --upgrade pyinstaller pillow
if errorlevel 1 goto :error

echo [2/3] TradeLog EXE olusturuluyor...
py -m PyInstaller --noconfirm --clean --onedir --add-data "assets\tradelog.ico;assets" --windowed --name TradeLog --icon "assets\tradelog.ico" --hidden-import PIL._tkinter_finder tradelog.py
if errorlevel 1 goto :error

echo [3/3] Tamamlandi.
echo EXE: dist\TradeLog\TradeLog.exe
echo Bu EXE'yi Inno Setup ile TradeLog_Setup.exe kurulum dosyasina donusturebilirsin.
pause
exit /b 0

:error
echo.
echo HATA: Derleme tamamlanamadi. Yukaridaki hata mesajini kontrol et.
pause
exit /b 1
