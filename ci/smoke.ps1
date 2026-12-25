$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$files = @(Get-ChildItem "$root/out/installers/*-setup.exe" -File)
if ($files.Count -ne 1) { throw 'Expected one NSIS installer' }
$exe = "$root/apps/desktop/src-tauri/target/x86_64-pc-windows-msvc/release/endoresearch.exe"
$app = Start-Process -FilePath $exe -PassThru
try {
    $deadline = [DateTime]::UtcNow.AddSeconds(60)
    do {
        Start-Sleep -Milliseconds 250
        $app.Refresh()
        if ($app.HasExited) { throw 'Application exited before rendering' }
        if ([DateTime]::UtcNow -gt $deadline) { throw 'Frontend timed out' }
    } until ($app.MainWindowTitle -ceq 'EndoResearch' -and $app.MainWindowHandle -ne 0)
    if (!$app.CloseMainWindow()) { throw 'Failed to request shutdown' }
    if (!$app.WaitForExit(15000)) { throw 'Shutdown timed out' }
    if ($app.ExitCode -ne 0) { throw "Exit code $($app.ExitCode)" }
    Write-Output 'Frontend ready and shutdown verified'
} finally {
    if (!$app.HasExited) { $app.Kill() }
}
