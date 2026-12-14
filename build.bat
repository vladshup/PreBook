@echo off
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean PreBook.spec
echo Ready: dist\PreBook.exe
