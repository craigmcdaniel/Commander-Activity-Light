# Run from the same Windows user session as iCUE. No administrator required.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$name = 'Commander-Activity-Light'
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { throw 'Task already exists; remove or migrate it explicitly first' }
$venv = Join-Path $root '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $venv)) { throw 'Create the Python 3.12 venv and install requirements first' }
$python = & $venv -c 'import sys; print(sys._base_executable)'
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $python)) { throw 'Base Python not found' }
& $python -I -S -m py_compile (Join-Path $root 'activity_worker.py') (Join-Path $root 'activity_supervisor.py')
if ($LASTEXITCODE -ne 0) { throw 'Python compile failed' }
if (Test-Path (Join-Path $root 'runtime\stop')) { throw 'Remove the runtime/stop sentinel before installing' }
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $python -Argument ('-I -S -u "' + (Join-Path $root 'activity_supervisor.py') + '"') -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Local Commander green activity indicator' | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTask -TaskName $name | Select-Object TaskName,State
