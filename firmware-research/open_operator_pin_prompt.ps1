param([switch]$Preflight)
$ErrorActionPreference = 'Stop'
$researchRoot = $PSScriptRoot
$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$launcherPath = Join-Path $researchRoot ('private\operator-prompt-' + $stamp + '.json')
$launchState = [ordered]@{ phase = 'starting'; report = $null }
function Save-LaunchState([string]$phase) {
    $launchState.phase = $phase
    $launchState | ConvertTo-Json | Set-Content -LiteralPath $launcherPath -Encoding UTF8
}
Save-LaunchState 'starting'
try {
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$inventory = Get-Content -LiteralPath (Join-Path $researchRoot 'private\ble-nearby-20260912.json') -Raw | ConvertFrom-Json
$address = [string]$inventory.devices[0].address
if ($address -notmatch '^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$') { throw 'Invalid observed mower address.' }
$form = New-Object Windows.Forms.Form
$form.Text = 'Mower research - local PIN entry'
$form.ClientSize = New-Object Drawing.Size(480, 210)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$label = New-Object Windows.Forms.Label
$label.Text = "AM440 iQ: one operator login and firmware download check.`r`nNo installation or PIN retry. PIN is not logged.`r`nEnter your four-digit mower PIN locally below."
$label.Location = New-Object Drawing.Point(18, 18)
$label.Size = New-Object Drawing.Size(445, 70)
$box = New-Object Windows.Forms.TextBox
$box.UseSystemPasswordChar = $true
$box.MaxLength = 4
$box.Location = New-Object Drawing.Point(18, 100)
$box.Width = 180
$ok = New-Object Windows.Forms.Button
$ok.Text = 'Check for update'
$ok.Location = New-Object Drawing.Point(190, 155)
$ok.Size = New-Object Drawing.Size(150, 32)
$ok.DialogResult = [Windows.Forms.DialogResult]::OK
$cancel = New-Object Windows.Forms.Button
$cancel.Text = 'Cancel'
$cancel.Location = New-Object Drawing.Point(352, 155)
$cancel.Size = New-Object Drawing.Size(108, 32)
$cancel.DialogResult = [Windows.Forms.DialogResult]::Cancel
$form.Controls.AddRange(@($label, $box, $ok, $cancel))
$form.AcceptButton = $ok
$form.CancelButton = $cancel
if ($Preflight) { $form.Dispose(); Save-LaunchState 'preflight_passed'; exit }
Save-LaunchState 'awaiting_local_input'
if ($form.ShowDialog() -ne [Windows.Forms.DialogResult]::OK) { $form.Dispose(); Save-LaunchState 'cancelled'; exit }
$pin = $box.Text
$box.Text = ''
$form.Dispose()
if ($pin -notmatch '^[0-9]{4}$') { Save-LaunchState 'invalid_input_nothing_submitted'; exit 2 }
$outputPath = Join-Path $researchRoot ('private\operator-check-' + $stamp + '.json')
$launchState.report = $outputPath
$start = New-Object Diagnostics.ProcessStartInfo
$start.FileName = Join-Path $researchRoot 'tools\ble-venv\Scripts\python.exe'
$scriptPath = Join-Path $researchRoot 'ble_operator_check.py'
$start.Arguments = '"' + $scriptPath + '" --address ' + $address + ' --output "' + $outputPath + '" --pin-stdin'
$start.UseShellExecute = $false
$start.WorkingDirectory = $researchRoot
$start.CreateNoWindow = $true
$start.RedirectStandardInput = $true
$process = [Diagnostics.Process]::Start($start)
$process.StandardInput.WriteLine($pin)
$process.StandardInput.Close()
$pin = $null
Save-LaunchState 'helper_running'
$process.WaitForExit()
$launchState.helperExitCode = $process.ExitCode
Save-LaunchState 'helper_exited'
Write-Output ('Operator check finished. Report: ' + $outputPath)
exit $process.ExitCode
} catch {
    # Deliberately omit exception messages and invocation details: either can
    # include expanded local variables. Only a non-secret exception type is saved.
    $launchState.errorType = $_.Exception.GetType().FullName
    Save-LaunchState 'launcher_error'
    exit 2
} finally {
    $pin = $null
}
