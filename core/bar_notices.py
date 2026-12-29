"""Windows Runtime bridge for the bar. A single child, only while opted in.

Windows PowerShell projects WinRT without an extra Python dependency. Requests
are ASCII JSON on stdin. Never interpolate program IDs into the script. Query
only on demand and discard every snapshot before waiting for the next request.
"""
import os

POWERSHELL = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"),
                          "System32", "WindowsPowerShell", "v1.0", "powershell.exe")

READER = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$listener = [Windows.UI.Notifications.Management.UserNotificationListener,Windows.UI.Notifications,ContentType=WindowsRuntime]::Current
$toast = [Windows.UI.Notifications.NotificationKinds,Windows.UI.Notifications,ContentType=WindowsRuntime]::Toast
$type = $listener.GetType().GetMethod('GetNotificationsAsync').ReturnType.GenericTypeArguments[0]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1

function Read-Toasts {
    $op = $listener.GetNotificationsAsync($toast)
    $asTask.MakeGenericMethod($type).Invoke($null, @($op)).GetAwaiter().GetResult()
}
"""

FILTER = r"""
function Newest($request) {
    if ($listener.GetAccessStatus().ToString() -ne 'Allowed') { return @{error='access'} }
    $latest = $null
    $after = [long]$request.after
    foreach ($n in (Read-Toasts)) {
        $when = $n.CreationTime.ToUnixTimeMilliseconds()
        if ($when -le $after -or $when -gt [long]$request.until) { continue }
        $id = $n.AppInfo.AppUserModelId
        if (!$id -or $request.apps -cnotcontains $id) { continue }
        $after = $when
        $latest = $n
    }
    if (!$latest) { return @{} }
    $result = @{id=$latest.AppInfo.AppUserModelId}
    if ($request.preview -eq $true) {
        $binding = $latest.Notification.Visual.GetBinding('ToastGeneric')
        if ($binding) {
            $words = ($binding.GetTextElements() | ForEach-Object { $_.Text }) -join ' '
            $result.text = $words.Substring(0, [Math]::Min(160, $words.Length))
        }
    }
    return $result
}
while ($null -ne ($line = [Console]::ReadLine())) {
    try {
        [Console]::WriteLine((Newest (ConvertFrom-Json -InputObject $line) | ConvertTo-Json -Compress))
    } catch {
        [Console]::WriteLine('{"error":"read"}')
        break
    }
}
"""
