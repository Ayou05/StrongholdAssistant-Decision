param([string]$AppDirectory = 'src/StrongholdAssistant.Host/bin/Release/net8.0-windows')

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$app = (Resolve-Path (Join-Path $AppDirectory 'StrongholdAssistant.exe')).Path
$AppDirectory = Split-Path $app -Parent
$stamp = [guid]::NewGuid().ToString('N')
$checkDirectory = Join-Path ([IO.Path]::GetTempPath()) "StrongholdAssistant-Update-$stamp"
$profileRoot = Join-Path $checkDirectory 'profile'
$statusPath = Join-Path $checkDirectory "startup-$stamp.status"
$framePath = Join-Path $checkDirectory 'blank.png'
$recognitionPath = Join-Path $checkDirectory 'recognition.json'
New-Item -ItemType Directory -Path $checkDirectory -Force | Out-Null

# A blank frame must fail as unreadable, after loading the native OCR runtime.
Add-Type -AssemblyName System.Drawing
$bitmap = [System.Drawing.Bitmap]::new(1920, 1080)
try { $bitmap.Save($framePath, [System.Drawing.Imaging.ImageFormat]::Png) }
finally { $bitmap.Dispose() }
$recognizer = Start-Process -FilePath $app -ArgumentList @('--check-recognition', "`"$framePath`"", "`"$recognitionPath`"") `
    -WorkingDirectory $AppDirectory -PassThru
try {
    if (-not $recognizer.WaitForExit(60000)) { throw 'Native recognition did not finish within 60 seconds.' }
    if ($recognizer.ExitCode -ne 1 -or -not (Test-Path $recognitionPath)) {
        throw "Recognition check did not reject the blank frame as expected (exit $($recognizer.ExitCode))."
    }
}
finally {
    $recognizer.Refresh()
    if (-not $recognizer.HasExited) { Stop-Process -Id $recognizer.Id -Force -ErrorAction SilentlyContinue }
    $recognizer.Dispose()
}
$recognition = Get-Content $recognitionPath -Raw | ConvertFrom-Json
if (-not $recognition.failure -or $recognition.result -or
    $recognition.failure -match '(?i:dll|library|framework|native|module|onnxruntime)') {
    throw "Native recognition check failed: $(Get-Content $recognitionPath -Raw)"
}
Write-Host "Native recognition loaded; blank frame rejected: $($recognition.failure)"

# The no-game profile is isolated. The app's own WebView2 ready message is the
# criterion, so a process that merely stays alive does not pass this check.
$previousResult = $env:STRONGHOLD_UPDATE_STARTUP_RESULT
$previousRoot = $env:STRONGHOLD_STARTUP_CHECK_ROOT
$env:STRONGHOLD_UPDATE_STARTUP_RESULT = $statusPath
$env:STRONGHOLD_STARTUP_CHECK_ROOT = $profileRoot
$profileName = 'ci-' + $stamp.Substring(0, 12)
$process = $null
try {
    $process = Start-Process -FilePath $app -ArgumentList @('--no-game', '--profile', $profileName) `
        -WorkingDirectory $AppDirectory -PassThru
    $deadline = [DateTime]::UtcNow.AddSeconds(60)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (Test-Path $statusPath) {
            $status = (Get-Content $statusPath -Raw).Trim()
            if ($status -eq 'ready') {
                $process.Refresh()
                if ($process.HasExited) { throw "UI reported ready but the host exited ($($process.ExitCode))." }
                Write-Host 'Windows host opened the no-game WebView2 interface and reported ready.'
                exit 0
            }
            throw "Windows UI startup reported: $status"
        }
        $process.Refresh()
        if ($process.HasExited) { throw "Windows UI host exited before ready ($($process.ExitCode))." }
        Start-Sleep -Milliseconds 500
    }
    throw 'Windows UI did not report ready within 60 seconds.'
}
finally {
    $env:STRONGHOLD_UPDATE_STARTUP_RESULT = $previousResult
    $env:STRONGHOLD_STARTUP_CHECK_ROOT = $previousRoot
    if ($process) {
        $process.Refresh()
        if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
        $process.Dispose()
    }
}
