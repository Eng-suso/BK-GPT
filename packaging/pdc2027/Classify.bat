@echo off
rem Classify.bat ^<test log^> ^<base log^> ^<model^> ^<classified log^>   (full paths, no extension)
"%~dp0python\python.exe" -I -X utf8 "%~dp0delir\scripts\pdc_submission.py" classify "%~1" "%~2" "%~3" "%~4"
exit /b %ERRORLEVEL%
