@echo off
rem Dong goi MuseConnect.exe (can: pip install playwright pillow pystray pyinstaller)
rem Kem theo: museconnect_v2.py (che do V2) va thu muc skills\ (bo skill dua vao Muse)
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --console --name MuseConnect --collect-all playwright --hidden-import pystray._win32 --hidden-import museconnect_v2 --add-data "%~dp0skills;skills" --workpath build --distpath dist --specpath build museconnect.py
echo.
echo Xong: %~dp0dist\MuseConnect.exe
