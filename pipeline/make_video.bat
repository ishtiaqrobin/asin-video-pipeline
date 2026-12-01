@echo off
rem End-to-end: script.json -> narrated MP4 (Windows).
rem Usage: pipeline\make_video.bat <script.json> <work-dir> [out.mp4]
rem Product images referenced by the script (assets\<file>) must be placed in
rem <work-dir>\assets\ before running (or use make_placeholders.py for a demo).
setlocal
cd /d "%~dp0.."

set SCRIPT=%~1
set WORK=%~2
set OUT=%~3
if "%SCRIPT%"=="" (echo Usage: pipeline\make_video.bat ^<script.json^> ^<work-dir^> [out.mp4] & exit /b 1)
if "%WORK%"=="" (echo Usage: pipeline\make_video.bat ^<script.json^> ^<work-dir^> [out.mp4] & exit /b 1)
if "%OUT%"=="" set OUT=%WORK%\video.mp4

set PY=.venv\Scripts\python.exe
if not exist %PY% (echo Run setup.bat first & exit /b 1)
if not exist %WORK%\assets mkdir %WORK%\assets

echo ==^> 1/4 voiceover (Kokoro)
call %PY% pipeline\synth.py --script %SCRIPT% --out %WORK% || exit /b 1

echo ==^> 2/4 word timestamps (Whisper)
call %PY% pipeline\word_times.py --wav %WORK%\voice.wav --out %WORK%\words.json || exit /b 1

echo ==^> 3/4 composition (HyperFrames HTML)
call %PY% pipeline\build_composition.py --script %SCRIPT% --work %WORK% --project %WORK%\project || exit /b 1

echo ==^> 4/4 render + chapters + verify
call pipeline\render.bat %WORK%\project %SCRIPT% %WORK% %OUT% || exit /b 1
