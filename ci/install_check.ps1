# Run exclusively on disposable Windows hosts, never over an existing installation.
param([string]$Installer, [string]$BuiltEngine)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'Requires a disposable hosted Windows runner'
}
if (Test-Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EndoResearch') {
    throw 'Refusing to replace an existing installation'
}
$destination = Join-Path $env:TEMP ("Endo 中文 " + [guid]::NewGuid().ToString('N'))
$installed = Join-Path $destination 'endoresearch.exe'
$service = Join-Path $destination 'engine\endo\endo.exe'
$uninstaller = Join-Path $destination 'uninstall.exe'
$controller = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
$originalPath = $env:PATH

function Invoke-SetupCheck([string]$Binary, [string]$Arguments) {
    $process = Start-Process -FilePath $Binary -ArgumentList $Arguments -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "Setup exit code $($process.ExitCode)" }
}

$signature = (Get-AuthenticodeSignature -LiteralPath $Installer).Status
Write-Output "Installer Authenticode status: $signature"
if ($signature -notin @('Valid', 'NotSigned')) { throw 'Unexpected installer signature status' }
$step = 'silent install'
trap {
    Write-Output "::error::Installed application verification failed at $step"
    throw
}
Write-Output "::notice::Installer Authenticode status $signature"
Invoke-SetupCheck $Installer "/S /D=$destination"
try {
    $step = 'installed file locations'
    foreach ($path in @($installed, $service, $uninstaller, "$destination\Windows.txt")) {
        if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw 'Incomplete installation' }
    }
    # The external test controller uses its absolute path. Child apps see only Windows.
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    if (Get-Command python.exe,node.exe,cargo.exe -ErrorAction SilentlyContinue) {
        throw 'Development tools unexpectedly available on PATH'
    }
    $step = 'resource comparison and migration'
    $key = & $controller "$PSScriptRoot\installed.py" installed $BuiltEngine $service
    if ($LASTEXITCODE -ne 0 -or !$key) { throw 'Installed CLI and migration check failed' }
    $step = 'installed MCP'
    & $controller "$PSScriptRoot\mcp_smoke.py" $service
    if ($LASTEXITCODE -ne 0) { throw 'Installed MCP round trip failed' }
    $step = 'installed WebView2 frontend'
    Test-DesktopWindow $installed
    $step = 'uninstall'
} finally {
    $env:PATH = $originalPath
    if (Test-Path -LiteralPath $uninstaller) { Invoke-SetupCheck $uninstaller '/S' }
}
$step = 'executable removal'
if ((Test-Path -LiteralPath $installed) -or (Test-Path -LiteralPath $service)) {
    throw 'Uninstaller left executable files'
}
$step = 'post-uninstall database integrity'
& $controller "$PSScriptRoot\installed.py" uninstalled $key
if ($LASTEXITCODE -ne 0) { throw 'Project retention check failed' }
Write-Output 'Installed desktop, CLI, MCP, migration backup and data retention verified'
