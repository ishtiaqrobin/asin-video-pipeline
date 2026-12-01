@echo off
rem Render a built project to MP4, embed chapters, and verify the result (Windows).
rem Usage: pipeline\render.bat <project-dir> <script.json> <work-dir> <out.mp4>
setlocal

set PROJECT=%~f1
set SCRIPT=%~f2
set WORK=%~f3
set OUT=%~f4
if "%WORKERS%"=="" set WORKERS=1
set PY=%~dp0..\.venv\Scripts\python.exe

cd /d "%PROJECT%" || exit /b 1

echo ==^> hyperframes check
call npm run check

echo ==^> rendering (workers=%WORKERS%)
call hyperframes render -o raw.mp4 -f 30 -w %WORKERS% || exit /b 1

echo ==^> embedding chapters
call "%PY%" "%~dp0chapters.py" "%SCRIPT%" "%WORK%" "%TEMP%\asin-pipeline-chapters.txt" || exit /b 1
ffmpeg -y -v error -i raw.mp4 -i "%TEMP%\asin-pipeline-chapters.txt" -map_metadata 1 -codec copy "%OUT%" || exit /b 1

echo ==^> verifying
ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_name,width,height -of default=noprint_wrappers=1 "%OUT%"
ffmpeg -i "%OUT%" -af volumedetect -f null - 2>&1 | findstr /c:"mean_volume" /c:"max_volume"
echo DONE: %OUT%
