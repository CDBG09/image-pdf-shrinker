[CmdletBinding()]
param(
    [switch]$OneFile,
    [string]$IsccPath
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$venvPath = Join-Path $projectRoot '.venv'
$activation = Join-Path $venvPath 'Scripts\Activate.ps1'
$python = Join-Path $venvPath 'Scripts\python.exe'
$ruff = Join-Path $venvPath 'Scripts\ruff.exe'

if (-not (Test-Path -LiteralPath $activation -PathType Leaf)) {
    throw '먼저 README의 개발 환경 설치 절차에 따라 .venv를 준비하세요.'
}
if (-not $IsccPath) {
    $compiler = Get-Command 'ISCC.exe' -CommandType Application -ErrorAction SilentlyContinue
    if (-not $compiler) {
        throw 'Inno Setup의 ISCC.exe 경로를 -IsccPath로 지정하세요.'
    }
    $IsccPath = $compiler.Source
}
$IsccPath = (Resolve-Path -LiteralPath $IsccPath).ProviderPath

function Invoke-BuildStep {
    param([string]$Program, [string[]]$CommandArguments)

    & $Program @CommandArguments
    if ($LASTEXITCODE -ne 0) {
        throw "빌드 단계 실패 ($([IO.Path]::GetFileName($Program)), 종료 코드 $LASTEXITCODE)."
    }
}

function New-BuildDirectory {
    param([string]$RelativePath)

    # PyInstaller가 이전 결과를 교체할 때 정션을 통해 작업 폴더 밖으로 나가지 않게 한다.
    $directory = $projectRoot
    foreach ($segment in $RelativePath.Split('\')) {
        $directory = Join-Path $directory $segment
        $item = Get-Item -LiteralPath $directory -Force -ErrorAction SilentlyContinue
        if ($item -and ((-not $item.PSIsContainer) -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
            throw "빌드 폴더에 일반 디렉터리가 아닌 항목이 있습니다 ($RelativePath)."
        }
        if (-not $item) {
            New-Item -ItemType Directory -Path $directory | Out-Null
        }
    }
    $resolved = (Resolve-Path -LiteralPath $directory).ProviderPath
    if (-not $resolved.StartsWith($projectRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw '빌드 폴더가 프로젝트 디렉터리 밖에 있습니다.'
    }
    return $resolved
}

$mode = if ($OneFile) { 'onefile' } else { 'onedir' }
$bundle = New-BuildDirectory "dist\$mode\image-shrinker"
$distPath = if ($OneFile) { $bundle } else { Split-Path -Parent $bundle }
$installerOutput = New-BuildDirectory 'dist\installer'
$buildDirectory = New-BuildDirectory "build\$mode"
$cache = New-BuildDirectory "build\pyinstaller-cache\$mode"
$oldCache = $env:PYINSTALLER_CONFIG_DIR
$activateHere = $env:VIRTUAL_ENV -ne $venvPath

Push-Location -LiteralPath $projectRoot
try {
    if ($activateHere) {
        . $activation
    }
    $env:PYINSTALLER_CONFIG_DIR = $cache

    Invoke-BuildStep $ruff @('format', '.')
    Invoke-BuildStep $ruff @('check', '.')
    Invoke-BuildStep $python @('-m', 'pytest', '-q')

    $version = @'
from pathlib import Path
import tomllib

with Path('pyproject.toml').open('rb') as source:
    print(tomllib.load(source)['project']['version'])
'@ | & $python -
    if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') {
        throw 'pyproject.toml에서 Windows 설치에 쓸 버전을 읽지 못했습니다.'
    }

    Write-Output "PyInstaller $mode 실행 파일 빌드 중…"
    $pyinstallerArgs = @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN', '--distpath', $distPath,
        '--workpath', $buildDirectory, 'packaging\image_shrinker.spec')
    if ($OneFile) {
        $pyinstallerArgs += @('--', '--onefile')
    }
    Invoke-BuildStep $python $pyinstallerArgs

    $gui = Join-Path $bundle 'image-shrinker.exe'
    $cli = Join-Path $bundle 'image-shrinker-cli.exe'
    if (-not (Test-Path -LiteralPath $gui -PathType Leaf) -or -not (Test-Path -LiteralPath $cli -PathType Leaf)) {
        throw '배포 폴더에서 GUI 또는 CLI 실행 파일을 찾지 못했습니다.'
    }
    Invoke-BuildStep $python @('scripts\stage_notices.py', $bundle, $IsccPath)
    Invoke-BuildStep $python @('scripts\smoke_build.py', $cli, '--work-root', $buildDirectory)

    $setupName = "image-shrinker-setup-$version"
    if ($OneFile) {
        $setupName += '-onefile'
    }
    Write-Output 'Windows 설치 프로그램 빌드 중…'
    Invoke-BuildStep $IsccPath @('/Q', "/DAppVersion=$version", "/DBuildDir=$bundle", "/O$installerOutput",
        "/F$setupName", 'installer\image_shrinker.iss')
    $installer = Join-Path $installerOutput "$setupName.exe"
    if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
        throw 'Windows 설치 프로그램이 만들어지지 않았습니다.'
    }
    Get-Item -LiteralPath $gui, $cli, $installer | Select-Object Name, Length
}
finally {
    $env:PYINSTALLER_CONFIG_DIR = $oldCache
    if ($activateHere -and (Get-Command deactivate -ErrorAction SilentlyContinue)) {
        deactivate
    }
    Pop-Location
}
