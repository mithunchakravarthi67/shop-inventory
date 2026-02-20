@echo off
REM Install required packages
pip install flask pandas waitress pdfkit openpyxl

REM Run app with pythonw and log output
start "" "C:\Users\mithun chakravarthi\AppData\Local\Microsoft\WindowsApps\python.exe" "%~dp0shop_app.py" > "%~dp0run_log.txt" 2>&1