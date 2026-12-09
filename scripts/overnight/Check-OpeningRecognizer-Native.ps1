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
$titledFrame = Join-Path (Get-Location) 'opening-titled.png'
$titledOutput = Join-Path (Get-Location) 'opening-titled-result.json'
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

    $titled = [System.Drawing.Bitmap]::new(1920, 1080)
    try {
        $graphics = [System.Drawing.Graphics]::FromImage($titled)
        $font = [System.Drawing.Font]::new('Microsoft YaHei', 32)
        try {
            $graphics.Clear([System.Drawing.Color]::Black)
            $graphics.DrawString('核心盟约', $font, [System.Drawing.Brushes]::White, 150, 180)
            $graphics.DrawString('附加盟约', $font, [System.Drawing.Brushes]::White, 150, 470)
            $titled.Save($titledFrame, [System.Drawing.Imaging.ImageFormat]::Png)
        }
        finally { $font.Dispose(); $graphics.Dispose() }
    }
    finally { $titled.Dispose() }

    & $recognizer $titledFrame $titledOutput $data
    $code = $LASTEXITCODE
    if ($code -ne 1 -or -not (Test-Path $titledOutput)) {
        throw "Opening recognizer did not return a titled-frame result (exit $code)"
    }
    $titledResult = Get-Content $titledOutput -Raw | ConvertFrom-Json
    if ($titledResult.failure -notmatch '本次信息未完整读出') {
        throw "Synthetic section titles were not read: $(Get-Content $titledOutput -Raw)"
    }
    Write-Host "Opening recognizer read synthetic section titles: $($titledResult.failure)"
}
finally {
    Remove-Item $frame, $output, $titledFrame, $titledOutput -ErrorAction SilentlyContinue
}
exit 0
