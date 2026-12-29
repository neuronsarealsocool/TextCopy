$ErrorActionPreference = 'Stop'
$folder = Join-Path $env:LOCALAPPDATA 'TextCopy\HappyEdge'
$target = Join-Path $folder 'extension'
New-Item -ItemType Directory -Path $target -Force | Out-Null
foreach ($file in 'worker.js','prompt.js','manifest.json') {
    Copy-Item -LiteralPath "$PSScriptRoot\extension\$file" -Destination $target -Force
}
Copy-Item -LiteralPath "$PSScriptRoot\EdgeHost.exe" -Destination $folder -Force
$manifest = Join-Path $folder 'host.json'
$hostData = @{
    name='com.textcopy.happy'
    description='TextCopy Happy Web prompt receiver'
    path=(Join-Path $folder 'EdgeHost.exe')
    type='stdio'
    allowed_origins=@('chrome-extension://ejjogmelphpcdbpaiahanigkpdgkfcjc/')
}
[IO.File]::WriteAllText($manifest, ($hostData | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
$key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Software\Microsoft\Edge\NativeMessagingHosts\com.textcopy.happy')
try { $key.SetValue('', $manifest) } finally { $key.Close() }
Write-Output "In edge://extensions select Load unpacked and choose $target"
