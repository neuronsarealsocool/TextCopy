$ErrorActionPreference = 'Stop'
$dest = "$PSScriptRoot\..\build\HappyEdge"
New-Item -ItemType Directory -Force $dest | Out-Null
& "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe "/out:$dest\EdgeHost.exe" /r:System.Web.Extensions.dll "$PSScriptRoot\EdgeHost.cs"
if ($LASTEXITCODE) { throw "Edge host build failed" }
Copy-Item "$PSScriptRoot\extension" -Destination $dest -Recurse -Force
Copy-Item "$PSScriptRoot\install.ps1" -Destination $dest -Force
