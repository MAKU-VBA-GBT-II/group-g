@echo off
REM PrimeBee - Windows cift tiklama kisayolu
cd /d "%~dp0"
where py >nul 2>nul && (py -3 baslat.py %*) || (python baslat.py %*)
pause
