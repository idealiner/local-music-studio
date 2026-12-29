param([Parameter(Mandatory=$true)][string]$Root)
$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath($Root)
$programs = @('runtime\python.exe', 'runtime\pythonw.exe', 'runtime\tools\ffmpeg.exe',
              'runtime\tools\ffprobe.exe', 'runtime\tools\ffplay.exe',
              'engines\ace-step\native\checkpoint-engine\ace-synth.exe')
$administrator = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $administrator) { throw 'Administrator approval is required to configure offline firewall protection.' }
$profiles = Get-NetFirewallProfile
if ($profiles | Where-Object { -not $_.Enabled }) {
    throw 'Enable Windows Firewall in Windows Security, then run Install.cmd again. No global firewall settings were changed.'
}
$sha = [Security.Cryptography.SHA256]::Create()
$rootId = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Root.ToLowerInvariant())))).Replace('-','').Substring(0,12)
foreach ($relative in $programs) {
    $program = Join-Path $Root $relative
    if (-not (Test-Path -LiteralPath $program -PathType Leaf)) { throw "Missing bundled program: $relative" }
    $name = 'LocalMusicStudio-' + $rootId + '-' + $relative.Replace('\','-')
    $existing = Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
    if ($existing) { Remove-NetFirewallRule -Name $name }
    New-NetFirewallRule -Name $name -DisplayName ('Local Music Studio offline - ' + $relative) `
        -Group 'Local Music Studio Offline' -Direction Outbound -Action Block -Enabled True `
        -Profile Any -Program $program -Protocol Any -RemoteAddress Any | Out-Null
}
Write-Host 'Offline outbound blocks configured for the six bundled programs.'
