@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "try { $root = Join-Path $env:LOCALAPPDATA 'StrongholdAssistant\BadgeNight\nightly-runs'; if (-not (Test-Path -LiteralPath $root)) { throw 'No BadgeNight run folder found.' }; $run = Get-ChildItem -LiteralPath $root -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1; if ($null -eq $run) { throw 'No BadgeNight report found.' }; $desktop = [Environment]::GetFolderPath('Desktop'); $zip = Join-Path $desktop ('Stronghold-report-' + $run.Name + '.zip'); Compress-Archive -LiteralPath $run.FullName -DestinationPath $zip -Force -ErrorAction Stop; Write-Host ('Report ready: ' + $zip); Write-Host 'Send this ZIP together with the game result screenshot.' } catch { Write-Host ('Report collection failed: ' + $_.Exception.Message); exit 1 }"
set "result=%ERRORLEVEL%"
pause
exit /b %result%
