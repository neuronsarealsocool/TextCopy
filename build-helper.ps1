$framework = "$env:windir\Microsoft.NET\Framework64\v4.0.30319"
New-Item -ItemType Directory -Force "$PSScriptRoot\build" | Out-Null
& "$framework\csc.exe" /nologo /target:exe "/out:$PSScriptRoot\build\ClipboardWatcher.exe" "/r:$framework\WPF\UIAutomationClient.dll" "/r:$framework\WPF\UIAutomationTypes.dll" "/r:$framework\WPF\WindowsBase.dll" "$PSScriptRoot\ClipboardWatcher.cs"
if ($LASTEXITCODE) { throw "Clipboard helper build failed" }
