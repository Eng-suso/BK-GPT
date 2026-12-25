@echo off
rem Discover.bat ^<training log^> ^<model^>   (full paths, no extension)
"%~dp0python\python.exe" -I -X utf8 "%~dp0delir\scripts\pdc_submission.py" discover "%~1" "%~2"
exit /b %ERRORLEVEL%
