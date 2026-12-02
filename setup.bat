@echo off
rem ASIN Video Pipeline - one-time setup for Windows.
rem Installs HyperFrames (HTML -> MP4), Kokoro TTS (local voiceover), Whisper
rem (word timestamps + verification), GSAP and Roboto fonts, then runs a smoke test.
rem Safe to re-run: every step is skipped when already done.
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set HF_VERSION=0.10.4
set KOKORO_RELEASE=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0

echo.
echo ==^> Checking prerequisites
where node >nul 2>nul || (echo ERROR: Node.js 22+ is required - https://nodejs.org & exit /b 1)
where npm >nul 2>nul || (echo ERROR: npm is required & exit /b 1)
where python >nul 2>nul || (echo ERROR: Python 3.10+ is required - https://www.python.org & exit /b 1)
where curl.exe >nul 2>nul || (echo ERROR: curl.exe is required ^(included in Windows 10 1803+^) & exit /b 1)
where ffmpeg >nul 2>nul || (
  where winget >nul 2>nul && winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
)
where ffmpeg >nul 2>nul || (echo ERROR: ffmpeg is required. Run: winget install Gyan.FFmpeg  ^(then reopen this terminal^) & exit /b 1)
for /f "delims=" %%v in ('node --version') do echo node %%v
python --version
ffmpeg -version | findstr /b "ffmpeg version"

echo.
echo ==^> Installing HyperFrames %HF_VERSION%
call npm install -g hyperframes@%HF_VERSION% || exit /b 1
call hyperframes telemetry disable >nul 2>nul
call hyperframes browser ensure || exit /b 1

echo.
echo ==^> Creating Python environment (.venv)
if not exist .venv\Scripts\python.exe python -m venv .venv || exit /b 1
call .venv\Scripts\python.exe -m pip install -q --upgrade pip
call .venv\Scripts\python.exe -m pip install -q kokoro-onnx soundfile faster-whisper numpy pillow || exit /b 1
call .venv\Scripts\python.exe -c "import kokoro_onnx, faster_whisper; print('python packages ok')" || exit /b 1

echo.
echo ==^> Downloading Kokoro models (models\)
if not exist models mkdir models
call :download models\kokoro-v1.0.onnx %KOKORO_RELEASE%/kokoro-v1.0.onnx 300000000 || exit /b 1
call :download models\voices-v1.0.bin %KOKORO_RELEASE%/voices-v1.0.bin 20000000 || exit /b 1
dir /-c models

echo.
echo ==^> Fetching GSAP + Roboto fonts into template\assets
if not exist template\assets mkdir template\assets
if not exist template\assets\gsap.min.js (
  set TMPD=%TEMP%\asin-pipeline-gsap
  if exist !TMPD! rmdir /s /q !TMPD!
  mkdir !TMPD!
  pushd !TMPD!
  call npm pack gsap@3 >nul || exit /b 1
  tar -xzf gsap-3*.tgz || exit /b 1
  popd
  copy /y !TMPD!\package\dist\gsap.min.js template\assets\gsap.min.js >nul || exit /b 1
  rmdir /s /q !TMPD!
)
if not exist template\assets\roboto-400.woff2 curl.exe -L --fail -o template\assets\roboto-400.woff2 "https://cdn.jsdelivr.net/npm/@fontsource/roboto@5/files/roboto-latin-400-normal.woff2" || exit /b 1
if not exist template\assets\roboto-700.woff2 curl.exe -L --fail -o template\assets\roboto-700.woff2 "https://cdn.jsdelivr.net/npm/@fontsource/roboto@5/files/roboto-latin-700-normal.woff2" || exit /b 1

if not exist pipeline\fonts mkdir pipeline\fonts
for %%W in (Bold SemiBold Medium Regular) do if not exist pipeline\fonts\NotoSans-%%W.ttf curl.exe -L --fail -o pipeline\fonts\NotoSans-%%W.ttf "https://github.com/notofonts/noto-fonts/raw/main/hinted/ttf/NotoSans/NotoSans-%%W.ttf" || exit /b 1
dir /-c template\assets

echo.
echo ==^> Whisper model + Kokoro smoke test
call .venv\Scripts\python.exe pipeline\setup_models.py || (
  echo.
  echo ERROR: smoke test failed. If the error mentions espeak, install espeak-ng:
  echo   https://github.com/espeak-ng/espeak-ng/releases  ^(MSI installer^)
  echo then re-run setup.bat.
  exit /b 1
)
call hyperframes doctor 2>nul | findstr /c:"Chrome" /c:"FFmpeg" /c:"Ready"

echo.
echo SETUP_OK - next: pipeline\make_video.bat examples\single-product\script.json work\demo
exit /b 0

:download
set "FILE=%~1"
set "URL=%~2"
set "MIN=%~3"
if exist "%FILE%" (
  for %%A in ("%FILE%") do if %%~zA GEQ %MIN% goto :eof
)
curl.exe -L --fail -o "%FILE%" "%URL%" || (echo ERROR downloading %URL% & exit /b 1)
goto :eof
