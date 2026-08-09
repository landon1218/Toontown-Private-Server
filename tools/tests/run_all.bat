@echo off
REM Regression tests for the custom Toon colors / glove shop feature.
REM Run from anywhere; paths are absolute.
setlocal
set PPYTHON=B:\Panda3D-1.11.0-x64\python\ppython.exe
set TESTS=B:\open-toontown-develop\tools\tests

echo === ToonDNA custom color round-trip ===
"%PPYTHON%" "%TESTS%\test_custom_colors_dna.py"
if errorlevel 1 goto fail

echo.
echo === Custom color security (clothing shop bypass) ===
"%PPYTHON%" "%TESTS%\test_custom_colors_security.py"
if errorlevel 1 goto fail

echo.
echo === Glove shop NPC registration ===
"%PPYTHON%" "%TESTS%\test_glove_shop.py"
if errorlevel 1 goto fail

echo.
echo === Building startup reset ===
"%PPYTHON%" "%TESTS%\test_building_startup_reset.py"
if errorlevel 1 goto fail

echo.
echo === Cogdominium Field Offices ===
"%PPYTHON%" "%TESTS%\test_field_office.py"
if errorlevel 1 goto fail

echo.
echo === Toon spectating ===
"%PPYTHON%" "%TESTS%\test_spectate.py"
if errorlevel 1 goto fail

echo.
echo ALL SUITES PASSED
exit /b 0

:fail
echo.
echo A SUITE FAILED
exit /b 1
