[CmdletBinding()]
param([switch]$AutoSend, [int]$WebPort = 8000, [int]$CdpPort = 9222)
$ErrorActionPreference = "Stop"
$env:PDD_CDP_URL = "http://127.0.0.1:$CdpPort"
$options = @("--shop", "--port", "$WebPort")
if ($AutoSend) { $options += "--auto-send" }
& (Join-Path $PSScriptRoot "..\start.bat") @options
exit $LASTEXITCODE
