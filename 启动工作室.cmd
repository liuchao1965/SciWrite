@echo off
setlocal
cd /d "%~dp0"
if exist "%USERPROFILE%\miniconda3_jd_exp2\python.exe" (
  "%USERPROFILE%\miniconda3_jd_exp2\python.exe" -B src\main.py
) else (
  python -B src\main.py
)
if errorlevel 1 pause
