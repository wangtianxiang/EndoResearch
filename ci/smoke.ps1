$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$files = @(Get-ChildItem "$root/out/installers/*-setup.exe" -File)
if ($files.Count -ne 1) { throw 'Expected one NSIS installer' }
$exe = "$root/apps/desktop/src-tauri/target/x86_64-pc-windows-msvc/release/endoresearch.exe"
$engine = Join-Path (Split-Path $exe) 'engine/endo/endo.exe'
$library = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
$created = '{"op":"create","title":"Synthetic"}' | & $engine $library | ConvertFrom-Json
if (!$created.id) { throw 'Could not create project' }
$saved = @{op='save';id=$created.id;revision=1;name='Test';draft='Note'} |
    ConvertTo-Json -Compress | & $engine $library | ConvertFrom-Json
$opened = @{op='open';id=$created.id} | ConvertTo-Json -Compress | & $engine $library | ConvertFrom-Json
if ($saved.revision -ne 2 -or $opened.name -ne 'Test' -or $opened.experiment_id -ne $created.experiment_id) {
    throw 'Project round trip failed'
}
if ($opened.roster.samples.Count -ne 24 -or $opened.roster.plates -ne 2) {
    throw 'Default sample generation failed'
}
$opened.design.n = '7'
$opened.design.groups[0].label = 'Renamed'
$updated = @{op='save';id=$created.id;revision=2;name='Test';draft='Note';design=$opened.design} |
    ConvertTo-Json -Depth 6 -Compress | & $engine $library | ConvertFrom-Json
if ($updated.roster.samples.Count -ne 28 -or $updated.roster.plates -ne 3 -or
    $updated.roster.samples[0].id -ne $opened.roster.samples[0].id) {
    throw 'Design revision or sample identity check failed'
}
$moved = @{op='plate.swap';id=$created.id;revision=3;source=0;target=12} |
    ConvertTo-Json -Compress | & $engine $library | ConvertFrom-Json
$reopened = @{op='open';id=$created.id} | ConvertTo-Json -Compress | & $engine $library | ConvertFrom-Json
if ($moved.revision -ne 4 -or !$updated.layout.wells[0][0] -or
    $reopened.layout.wells[12][0] -ne $updated.layout.wells[0][0] -or
    $reopened.layout.wells[0][0] -ne $updated.layout.wells[12][0]) {
    throw 'Cross-plate swap did not persist'
}
$sheet = @{op='mix.export';id=$created.id;revision=4;plate=1;scope='all'} |
    ConvertTo-Json -Compress | & $engine $library | ConvertFrom-Json
if ($sheet.total -ne '30800' -or $sheet.rows.Count -ne 4 -or !$sheet.filename) {
    throw 'Mix summary failed'
}
$csv = Join-Path $library "$($created.id)/exports/$($sheet.filename)"
if (@(Import-Csv -LiteralPath $csv).Count -ne 4) { throw 'Mix CSV export failed' }
$tool = @{tool='plate_move';project_id=$created.id;object_id='plate01';expected_revision=4;
    request_id='smoke-swap';args=@{from='A1';to='B2';target_plate='plate02';mode='swap'}} |
    ConvertTo-Json -Depth 4 -Compress
$denied = $tool | & $engine $library --project-id $created.id | ConvertFrom-Json
if ($denied.error -ne 'PERMISSION_DENIED') { throw 'Read-only tool grant failed' }
foreach ($attempt in 1..2) {
    $reply = $tool | & $engine $library --project-id $created.id --allow-write | ConvertFrom-Json
    if ($reply.revision -ne 5 -or $reply.wells[0][0] -ne $reopened.layout.wells[17][0]) {
        throw 'Scoped tool replay failed'
    }
}
$changes = @{tool='project_changes';project_id=$created.id;after=4} |
    ConvertTo-Json -Compress | & $engine $library --project-id $created.id | ConvertFrom-Json
if ($changes.revision -ne 5 -or $changes.data.cursor -ne 6 -or
    $changes.data.events[0].artifact -ne $sheet.filename -or $changes.data.events[1].op -ne 'plate.swap') {
    throw 'Incremental project updates failed'
}
$context = @{tool='project_get_context';project_id=$created.id} |
    ConvertTo-Json -Compress | & $engine $library --project-id $created.id | ConvertFrom-Json
if ($context.data.design.n -ne '7' -or $context.data.PSObject.Properties['draft']) {
    throw 'Scoped design context failed'
}
$mix = @{tool='mix_calculate';project_id=$created.id;expected_revision=5;plate=1;scope='all'} |
    ConvertTo-Json -Compress | & $engine $library --project-id $created.id | ConvertFrom-Json
if ($mix.data.total -ne '30800') { throw 'Scoped mix calculation failed' }
$plan = @{tool='qpcr_plan';project_id=$created.id;expected_revision=5;plate=1} |
    ConvertTo-Json -Compress | & $engine $library --project-id $created.id | ConvertFrom-Json
if ($plan.data.wells.Count -ne 168 -or $plan.data.balances[0].remaining -ne '28') {
    throw 'Packaged PCR planner failed'
}
$xlsx = Join-Path $library 'preview.xlsx'
python -c "from openpyxl import Workbook; import sys; w=Workbook(); w.active.append(['sample','gene','ct']); w.active.append(['S','A',22]); w.save(sys.argv[1])" $xlsx
$content = [Convert]::ToBase64String([IO.File]::ReadAllBytes($xlsx))
$preview = @{tool='qpcr_import';project_id=$created.id;expected_revision=5;
    file=@{format='xlsx';content=$content};mapping=@{}} |
    ConvertTo-Json -Depth 5 -Compress | & $engine $library --project-id $created.id | ConvertFrom-Json
if ($preview.data.rows[0].ct -ne '22' -or $preview.data.rows[0].line -ne 2) {
    throw 'Packaged XLSX preview failed'
}
python "$root/ci/service_smoke.py" $engine $library $created.id
if ($LASTEXITCODE -ne 0) { throw "Bundled service smoke failed" }
python "$root/ci/mcp_smoke.py" $engine
if ($LASTEXITCODE -ne 0) { throw "MCP stdio smoke failed" }
function Test-DesktopWindow([string]$Binary) {
    $app = Start-Process -FilePath $Binary -PassThru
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
}

Test-DesktopWindow $exe
if ($env:GITHUB_ACTIONS -eq 'true') {
    & "$PSScriptRoot/install_check.ps1" -Installer $files[0].FullName -BuiltEngine $engine
}
