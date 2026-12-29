param([string]$Destination)
$ErrorActionPreference = 'Stop'
$source = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
if (-not $Destination) { $Destination = Join-Path $env:LOCALAPPDATA 'Programs\Local Music Studio Windows Beta' }
$Destination = [IO.Path]::GetFullPath($Destination)
if ([Environment]::Is64BitOperatingSystem -ne $true) { throw 'The Windows build requires 64-bit Windows.' }
if ($source -ne $Destination) {
    if (Test-Path -LiteralPath $Destination) {
        Write-Host "A previous installation is present at $Destination. Choose a new empty folder to preserve your saved work."
        throw 'Existing installation was preserved.'
    }
    New-Item -ItemType Directory -Path $Destination | Out-Null
    Get-ChildItem -LiteralPath $source -Force | Copy-Item -Destination $Destination -Recurse -Force
}
$firewall = Join-Path $Destination 'packaging\windows\firewall.ps1'
$redist = Join-Path $Destination 'prerequisites\vc_redist.x64.exe'
if (-not (Test-Path -LiteralPath $redist)) { throw 'The Microsoft C++ runtime installer is missing from this package.' }
$signature = Get-AuthenticodeSignature -LiteralPath $redist
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notlike '*Microsoft Corporation*') {
    throw 'The bundled Microsoft runtime signature could not be verified.'
}
function Quote-Ps([string]$value) { return "'" + $value.Replace("'", "''") + "'" }
$script = '$ErrorActionPreference = ''Stop''; ' +
    '$p = Start-Process -FilePath ' + (Quote-Ps $redist) +
    ' -ArgumentList ''/install /quiet /norestart'' -PassThru -Wait; ' +
    'if ($p.ExitCode -notin @(0,1638,3010)) { throw ''Microsoft runtime installation failed.'' }; ' +
    '& ' + (Quote-Ps $firewall) + ' -Root ' + (Quote-Ps $Destination)
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
Write-Host 'Approve the Windows prompt to install the Microsoft runtime and configure offline protection.'
$process = Start-Process powershell.exe -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand',$encoded -Wait -PassThru
if ($process.ExitCode -ne 0) { throw 'Offline setup did not finish. Your existing recordings and installations were preserved.' }
$python = Join-Path $Destination 'runtime\python.exe'
& $python -X utf8 (Join-Path $Destination 'windows_security.py')
if ($LASTEXITCODE -ne 0) { throw 'The offline protection check failed. The program was not started.' }
$shell = New-Object -ComObject WScript.Shell
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Local Music Studio Windows Beta.lnk'
$shortcut = $shell.CreateShortcut($menu)
$shortcut.TargetPath = Join-Path $Destination 'runtime\pythonw.exe'
$shortcut.Arguments = '-X utf8 "' + (Join-Path $Destination 'windows_launch.py') + '"'
$shortcut.WorkingDirectory = $Destination
$shortcut.Save()
Write-Host 'Installed. Open Local Music Studio Windows Beta from your Start menu.'
Start-Process -FilePath (Join-Path $Destination 'Launch.cmd') -WorkingDirectory $Destination
