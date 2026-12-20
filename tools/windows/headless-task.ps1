# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

<#
.SYNOPSIS
Runs Nagstamon without a window as a task of Windows, from the start of the computer on, without anybody logged on.

.DESCRIPTION
Registers nagstamon_headless.py as a scheduled task of the current user. Windows asks for the password of this
account itself and keeps it; this script never sees, stores or logs it. The same account keeps the passwords of the
monitors in its keyring, so nothing changes there.

The task starts with the computer, is started again up to 3 times when it ends unexpectedly, and never runs twice.
What it prints goes to headless.log in the config folder. Whether it collects is told by /v1/health of the local API
and by heartbeat.json, if switched on.

The desktop stays as it is: only one of both may use the same config folder at a time.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File tools\windows\headless-task.ps1 -ConfigDir C:\Users\me\.nagstamon-server

.EXAMPLE
powershell -ExecutionPolicy Bypass -File tools\windows\headless-task.ps1 -Remove
#>

param(
    [string]$ConfigDir,
    [string]$Python = (Join-Path $PSScriptRoot '..\..\..\.venv\Scripts\python.exe'),
    [string]$TaskName = 'Nagstamon headless',
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output "Task '$TaskName' removed. The config folder stays as it is."
    return
}

if (-not $ConfigDir) {
    throw 'Tell the config folder with -ConfigDir. A folder of its own is best, the desktop can not use it meanwhile.'
}
$ConfigDir = (Resolve-Path $ConfigDir).Path
$Python = (Resolve-Path $Python).Path
$Script = (Resolve-Path (Join-Path $PSScriptRoot '..\..\nagstamon_headless.py')).Path
$Log = Join-Path $ConfigDir 'headless.log'

# cmd only appends what Nagstamon prints, the arguments are quoted for it
$Command = "`"$Python`" -u `"$Script`" `"$ConfigDir`" >> `"$Log`" 2>&1"
$Action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/d /c `"$Command`"" -WorkingDirectory (Split-Path $Script)
$Trigger = New-ScheduledTaskTrigger -AtStartup
$Settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$User = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

# Windows itself asks for the password, so the task may run without anybody logged on
$Credential = Get-Credential -UserName $User -Message "Password of $User, kept by Windows for the task '$TaskName'"
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -User $User -Password $Credential.GetNetworkCredential().Password -RunLevel Limited -Force | Out-Null

Write-Output "Task '$TaskName' registered for $User. It starts with the computer; to start it now:"
Write-Output "  Start-ScheduledTask -TaskName '$TaskName'"
Write-Output "Log: $Log"
