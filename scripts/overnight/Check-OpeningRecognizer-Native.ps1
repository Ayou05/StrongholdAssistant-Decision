param([string]$Bundle = 'bundle')

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$recognizer = Join-Path $Bundle 'recognizer/OpeningRecognizer.exe'
$data = Join-Path $Bundle 'data'
if (-not (Test-Path $recognizer) -or -not (Test-Path $data)) {
    throw 'Opening recognizer or its data directory is missing from the bundle'
}

$frame = Join-Path (Get-Location) 'opening-blank.png'
$output = Join-Path (Get-Location) 'opening-blank-result.json'
Add-Type -AssemblyName System.Drawing
$blank = [System.Drawing.Bitmap]::new(1920, 1080)
try { $blank.Save($frame, [System.Drawing.Imaging.ImageFormat]::Png) }
finally { $blank.Dispose() }

try {
    & $recognizer $frame $output $data
    $code = $LASTEXITCODE
    if ($code -ne 1 -or -not (Test-Path $output)) {
        throw "Opening recognizer did not return an unreadable-frame result (exit $code)"
    }
    $result = Get-Content $output -Raw | ConvertFrom-Json
    if (-not $result.failure -or $result.result) {
        throw "Unexpected blank-frame result: $(Get-Content $output -Raw)"
    }
    if ($result.failure -match '(?i:dll|library|framework|native|module)' ) {
        throw "Opening recognizer native runtime failed: $($result.failure)"
    }
    Write-Host "Opening recognizer loaded and rejected a blank frame: $($result.failure)"
}
finally {
    Remove-Item $frame, $output -ErrorAction SilentlyContinue
}
