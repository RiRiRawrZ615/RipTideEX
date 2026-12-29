@echo off


for %%x in (A B C D E F G H I J K L M N O P Q R S T U V W X Y Z) do call:copyNrScripts %%x
goto:eof


:copyNrScripts
call:copyScripts %~1 "Program Files\Autodesk\Maya2027\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2026\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2025\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2024\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2023\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2022\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2021\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2020\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2019\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2018\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2017\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2016\bin\plug-ins\"
call:copyScripts %~1 "Program Files\Autodesk\Maya2015\bin\plug-ins\"
goto:eof



rem  %~1 %~2
:copyScripts
set "drive=%~1:\"
set "mayaPath=%drive%%~2"

if exist "%mayaPath%\" (
echo "Copying Ninja Ripper importer files to %mayaPath%"

mkdir "%mayaPath%\import_nr"
xcopy /Y /F "%~dp0\maya\import_nr.py"            "%mayaPath%\"
xcopy /Y /F "%~dp0\maya\import_nr\__init__.py"   "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\import_nr.py"  "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\nrmayaimp.py"  "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\nrdump.py"     "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\nrfile.py"     "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\nrimp.py"      "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\nrtools.py"    "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\nrqtgui.py"    "%mayaPath%\import_nr\"
xcopy /Y /F "%~dp0\maya\import_nr\nrripdesc.py"  "%mayaPath%\import_nr\"
)
goto:eof


rem ====================================================================
:printError
color C
echo "ERROR: %~1"
pause
exit
goto:eof
