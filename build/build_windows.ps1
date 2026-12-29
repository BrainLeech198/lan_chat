$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

$env:LAN_CHAT_VERSION = python -c "from lan_chat.version import __version__; print(__version__)"
if (-not $env:LAN_CHAT_VERSION) {
    throw "Could not read the application version."
}

$buildPython = Join-Path -Path $projectRoot -ChildPath '.venv-build\Scripts\python.exe'
if (-not (Test-Path $buildPython)) {
    python -m venv .venv-build
}
& $buildPython -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) {
    throw "Installing build dependencies failed (exit code $LASTEXITCODE)."
}
& $buildPython -m PyInstaller --noconfirm --clean build/lan_chat.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed (exit code $LASTEXITCODE)."
}

$test = Start-Process -FilePath "$projectRoot/dist/LANChat.exe" -ArgumentList "--self-test" -WindowStyle Hidden -PassThru -Wait
if ($test.ExitCode -ne 0) {
    throw "Packaged LANChat connection test failed."
}

$compiler = $env:ISCC
if (-not $compiler) {
    $compiler = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6/ISCC.exe"
}
if (-not (Test-Path $compiler)) {
    throw "Inno Setup 6 was not found. Install it or set the ISCC environment variable."
}
& $compiler "/DAppVersion=$env:LAN_CHAT_VERSION" "build/LANChat.iss"
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup build failed (exit code $LASTEXITCODE)."
}
