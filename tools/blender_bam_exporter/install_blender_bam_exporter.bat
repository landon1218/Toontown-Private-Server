@echo off
setlocal
set "ADDON=%~dp0blender_bam_exporter.py"
if not exist "%ADDON%" (
    echo Could not find %ADDON%
    exit /b 1
)
echo Install this file in Blender 2.92:
echo %ADDON%
echo.
echo Blender: Edit ^> Preferences ^> Add-ons ^> Install... ^> select the file above.
echo Then enable "Import-Export: Toontown BAM Exporter".
pause
