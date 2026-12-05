@echo off
rem Builds the Windows app on this PC.  Needs Python 3.12+ and Node.js 22 (both from their websites, "Add to PATH" ticked).
rem Run it from anywhere; it works from the folder above this one.
setlocal
cd /d "%~dp0.."
where python >nul 2>nul || (echo Python isn't installed or isn't on PATH. Get it from python.org & pause & exit /b 1)
where npm >nul 2>nul || (echo Node.js isn't installed or isn't on PATH. Get it from nodejs.org & pause & exit /b 1)

echo [1/4] Building the web front end...
pushd frontend
call npm ci --no-audit --no-fund || goto :fail
call npm run build || goto :fail
popd

echo [2/4] Setting up Python...
if not exist .venv-desktop python -m venv .venv-desktop || goto :fail
call .venv-desktop\Scripts\activate.bat
python -m pip install --quiet --upgrade pip
pip install --quiet -r desktop\requirements.txt || goto :fail

echo [3/4] Building Fiscally Fit.exe (takes a few minutes)...
if exist backend\static rmdir /s /q backend\static
xcopy /e /i /q frontend\dist backend\static >nul
pyinstaller --noconfirm --log-level WARN --distpath dist --workpath build desktop\fiscallyfit.spec || goto :fail

echo [4/4] Done.
echo.
echo   Your app is in:  %cd%\dist\Fiscally Fit\Fiscally Fit.exe
echo   (keep the whole "Fiscally Fit" folder together; you can make a shortcut to the .exe)
echo.
explorer "dist\Fiscally Fit"
pause
exit /b 0

:fail
echo.
echo Something went wrong above. Scroll up for the first error.
pause
exit /b 1
