@echo off

rem ENV VAR checks

call:copyScripts "%ADSK_3DSMAX_x64_2015%"
call:copyScripts "%ADSK_3DSMAX_x64_2016%"
call:copyScripts "%ADSK_3DSMAX_x64_2017%"
call:copyScripts "%ADSK_3DSMAX_x64_2018%"
call:copyScripts "%ADSK_3DSMAX_x64_2019%"
call:copyScripts "%ADSK_3DSMAX_x64_2020%"
call:copyScripts "%ADSK_3DSMAX_x64_2021%"
call:copyScripts "%ADSK_3DSMAX_x64_2022%"
call:copyScripts "%ADSK_3DSMAX_x64_2023%"
call:copyScripts "%ADSK_3DSMAX_x64_2024%"
call:copyScripts "%ADSK_3DSMAX_x64_2025%"
call:copyScripts "%ADSK_3DSMAX_x64_2026%"
call:copyScripts "%ADSK_3DSMAX_x64_2027%"

pause
exit
goto:eof





:copyScripts
set "maxPath=%~1"
echo "CHECK %maxPath%"
if exist "%maxPath%\scripts\" (
echo "Copying Ninja Ripper importer files to %maxPath%"

mkdir "%maxPath%\scripts\import_nr"
mkdir "%maxPath%\scripts\import_nr\import_nr"
xcopy /Y /F "%~dp0\3dsmax\import_world.ms"            "%maxPath%\scripts\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_local.ms"            "%maxPath%\scripts\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nrdump.py"        "%maxPath%\scripts\import_nr\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nrfile.py"        "%maxPath%\scripts\import_nr\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nrimp.py"         "%maxPath%\scripts\import_nr\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nrtools.py"       "%maxPath%\scripts\import_nr\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nrqtgui.py"       "%maxPath%\scripts\import_nr\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nr3dsimp.py"      "%maxPath%\scripts\import_nr\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nr3dsimpmain.py"  "%maxPath%\scripts\import_nr\import_nr\"
xcopy /Y /F "%~dp0\3dsmax\import_nr\nrripdesc.py"     "%maxPath%\scripts\import_nr\import_nr\"
)
goto:eof



rem ====================================================================
:printError
color C
echo "ERROR: %~1"
pause
exit
goto:eof
