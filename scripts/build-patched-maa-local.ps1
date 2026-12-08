param(
    [string]$OutputDir = ''
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$maaTag = 'v6.23.2'
$officialSha256 = 'a368dea09acca7c4ea2ad85cab0ba7c196c0b15b4bf2f5e023cf1552e42df6b3'

function Run([string]$Command, [string[]]$Arguments) {
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
}

if (-not $IsWindows -and $PSVersionTable.PSEdition -eq 'Core') { throw 'Run this script on Windows x64.' }
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 is required.' }
foreach ($command in @('git', 'bash', 'python', 'cmake', 'dotnet')) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { throw "Missing $command. See README.md for MAA build prerequisites." }
}
$sdkList = @(& dotnet --list-sdks)
if (-not @($sdkList | Where-Object { $_ -match '^8\.' }).Count) { throw '.NET 8 SDK is required.' }
$cmakeGenerators = & cmake --help | Out-String
if ($cmakeGenerators -notmatch 'Visual Studio 18 2026') { throw 'CMake must support the Visual Studio 18 2026 generator.' }
Run python @('--version')
Run python @((Join-Path $projectRoot 'scripts/check-badge-decision-bundle.py'))
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
if (-not (Test-Path -LiteralPath $vswhere)) { throw 'Visual Studio 2026 C++ Build Tools are required.' }
$vsInstall = & $vswhere -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -version '[18.0,19.0)' -latest -property installationPath
if (-not $vsInstall) { throw 'Visual Studio 2026 C++ Build Tools are required by the pinned MAA build preset.' }

if (-not $OutputDir) {
    $OutputDir = Join-Path $projectRoot ('out/patched-maa-local-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
}
$work = [IO.Path]::GetFullPath($OutputDir)
if (Test-Path -LiteralPath $work) { throw "Output folder already exists: $work" }
New-Item -ItemType Directory -Path $work | Out-Null
$maaSource = Join-Path $work 'maa-source'
$bundle = Join-Path $work 'bundle'
$maaBundle = Join-Path $bundle 'maa-patched'
New-Item -ItemType Directory -Path $bundle | Out-Null
Write-Host "Building from $projectRoot into $work"

Run git @('clone', '--branch', $maaTag, '--depth', '1', 'https://github.com/MaaAssistantArknights/MaaAssistantArknights.git', $maaSource)
Push-Location $maaSource
try {
    Run git @('config', 'core.autocrlf', 'false')
    Run git @('checkout-index', '--force', '--all')
    Run bash @('./.github/scripts/sync-optional-submodules.sh', '--init', '--depth', '1', 'src/MaaUtils', '3rdparty/EmulatorExtras')
    Run python @('tools/maadeps-download.py', 'x64-windows')

    Run python @((Join-Path $projectRoot 'scripts/apply-maa-windows-patches.py'), $maaSource)
    Run python @((Join-Path $projectRoot 'scripts/check-maa-equipment-catalog.py'), (Join-Path $projectRoot 'data/equipment.json'), 'resource/stronghold_protocol/regulation/purchase.json')
    Run cmake @('-B', 'build', '--preset', 'windows-x64')
    Run cmake @('--build', '--preset', 'windows-x64-Release', '--target', 'MaaCore', '--parallel', [string][Environment]::ProcessorCount)
} finally { Pop-Location }

Run dotnet @('publish', (Join-Path $projectRoot 'src/StrongholdAssistant.BadgeNight'), '-c', 'Release', '-r', 'win-x64', '--self-contained', 'true', '-p:PublishSingleFile=true', '-p:DebugType=None', '-p:DebugSymbols=false', '-o', $bundle)
Run dotnet @('run', '--project', (Join-Path $projectRoot 'tools/BadgeNightStrategyReplay/BadgeNightStrategyReplay.csproj'), '-c', 'Release')
$recognizer = Join-Path $bundle 'recognizer'
Run dotnet @('publish', (Join-Path $projectRoot 'src/StrongholdAssistant.OpeningRecognizer'), '-c', 'Release', '-r', 'win-x64', '--self-contained', 'true', '-p:PublishSingleFile=true', '-p:DebugType=None', '-p:DebugSymbols=false', '-o', $recognizer)
Get-ChildItem (Join-Path $recognizer 'runtimes') -Directory -ErrorAction SilentlyContinue | Where-Object Name -ne 'win-x64' | Remove-Item -Recurse -Force

$dataDir = Join-Path $bundle 'data'
New-Item -ItemType Directory -Path (Join-Path $dataDir 'model/ocr') -Force | Out-Null
foreach ($file in @('operators.json', 'covenants.json', 'covenant_ids.json', 'codex_extra.json', 'bosses.json', 'strategies.json')) {
    Copy-Item (Join-Path $projectRoot (Join-Path 'data' $file)) $dataDir
}
Copy-Item (Join-Path $projectRoot 'data/model/ocr/*') (Join-Path $dataDir 'model/ocr')
$archive = Join-Path $work 'maa-official.zip'
$url = "https://github.com/MaaAssistantArknights/MaaAssistantArknights/releases/download/$maaTag/MAA-$maaTag-win-x64.zip"
Invoke-WebRequest $url -OutFile $archive -UseBasicParsing
$actual = (Get-FileHash $archive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $officialSha256) { throw "Official MAA archive checksum mismatch: $actual" }
Expand-Archive $archive -DestinationPath $maaBundle
$maaRoot = Get-ChildItem $maaBundle -Filter MaaCore.dll -Recurse | Select-Object -First 1 -ExpandProperty DirectoryName
if (-not $maaRoot) { throw 'Official MAA archive has no MaaCore.dll.' }
$core = Get-ChildItem (Join-Path $maaSource 'build') -Filter MaaCore.dll -Recurse | Where-Object { $_.FullName -match 'Release' } | Select-Object -First 1
if (-not $core) { throw 'Patched MaaCore.dll was not built.' }
Copy-Item $core.FullName (Join-Path $maaRoot 'MaaCore.dll') -Force
Set-Content (Join-Path $maaRoot 'STRONGHOLD-EXTERNAL-SHOP-V1') 'External shop request v1; opt-in only.' -Encoding ascii
Copy-Item (Join-Path $maaSource 'resource/tasks/StrongholdProtocol/StrongholdProtocol.json') (Join-Path $maaRoot 'resource/tasks/StrongholdProtocol/StrongholdProtocol.json') -Force
Copy-Item (Join-Path $maaSource 'resource/stronghold_protocol/regulation/purchase.json') (Join-Path $maaRoot 'resource/stronghold_protocol/regulation/purchase.json') -Force
$relative = $maaRoot.Substring($maaBundle.Length).TrimStart([char[]]@('\', '/'))
$launcher = @('@echo off', 'cd /d "%~dp0"', ('BadgeNight.exe --maa-dir "%~dp0maa-patched\{0}" %*' -f $relative))
$launcher | Set-Content (Join-Path $bundle 'Run-Patched-BadgeNight.cmd') -Encoding ascii
Copy-Item (Join-Path $projectRoot 'scripts/overnight/带补丁测试包说明.md') $bundle
Get-FileHash (Join-Path $maaRoot 'MaaCore.dll') -Algorithm SHA256 | Format-List | Out-File (Join-Path $bundle 'PATCHED-CORE-SHA256.txt')

$prepare = & (Join-Path $bundle 'BadgeNight.exe') --prepare-only 2>&1 | Out-String
if ($LASTEXITCODE -ne 0 -or $prepare -notmatch 'maa-patched') { throw "Bundled MAA was not selected: $prepare" }
$smoke = Join-Path $work 'opening-smoke.json'
$openingFrame = Join-Path $projectRoot 'src/StrongholdAssistant.Tests/TestData/ban-sample-2-1920x1080.png'
if (Test-Path -LiteralPath $openingFrame) {
    Run (Join-Path $recognizer 'OpeningRecognizer.exe') @($openingFrame, $smoke, $dataDir)
    $opening = Get-Content $smoke -Raw | ConvertFrom-Json
    if (-not $opening.result -or $opening.failure -or $opening.result.CoreCovenants.Count -ne 10 -or $opening.result.AdditionalCovenants.Count -ne 16) { throw 'Opening recognition smoke test failed.' }
    $actualCoreBans = @($opening.result.CoreCovenants | Where-Object IsBanned | ForEach-Object Name | Sort-Object)
    $expectedCoreBans = @('维多利亚', '阿戈尔', '叙拉古', '乌萨斯', '莱塔尼亚') | Sort-Object
    $actualExtraBans = @($opening.result.AdditionalCovenants | Where-Object IsBanned | ForEach-Object Name | Sort-Object)
    $expectedExtraBans = @('精准', '助力', '不屈', '聚合', '奥术') | Sort-Object
    if (Compare-Object $actualCoreBans $expectedCoreBans) { throw 'Opening core covenant bans differ from the saved frame.' }
    if (Compare-Object $actualExtraBans $expectedExtraBans) { throw 'Opening extra covenant bans differ from the saved frame.' }
} else {
    Write-Warning 'Private opening screenshot is absent; image recognition smoke test was skipped.'
}
Run dotnet @('run', '--project', (Join-Path $projectRoot 'tools/tests/ShopObservationBridgeSmoke'), '--', $dataDir)

$zip = Join-Path $work 'patched-maa-badge-night-windows.zip'
Compress-Archive -Path (Join-Path $bundle '*') -DestinationPath $zip
$zipHash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant()
$sourceCommit = 'source-archive-unverified'
if (Test-Path -LiteralPath (Join-Path $projectRoot '.git')) {
    $sourceCommit = & git -C $projectRoot rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Could not identify source commit.' }
}
@("Source: $sourceCommit", "MAA: $maaTag", "SHA256: $zipHash") | Set-Content (Join-Path $work 'BUILD-RESULT.txt')
Write-Host "Ready: $zip"
Write-Host "SHA256: $zipHash"
