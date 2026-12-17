@echo off
setlocal
"%~dp0plc-lint.exe" --codesys --open
if errorlevel 1 pause
