param([switch]$NoOpen)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$manifest = Get-Content -LiteralPath (Join-Path $root 'parts.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$name = [string]$manifest.installer
if ($name -notmatch '^LocalMusicStudio-[0-9A-Za-z.+-]+-Windows-x86_64\.zip$') { throw 'Unexpected installer filename.' }
$target = Join-Path $root $name
$partial = $target + '.partial'
if ((Test-Path -LiteralPath $target) -or (Test-Path -LiteralPath $partial)) { throw 'An installer or partial output already exists. Inspect it first.' }
$out = $null
try {
    $out = [IO.File]::Open($partial, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    $number = 0
    foreach ($part in $manifest.parts) {
        $number++
        $expected = $name + ('.part{0:000}' -f $number)
        if ($part.file -cne $expected) { throw 'Unexpected or out-of-order part filename.' }
        $path = Join-Path $root $expected
        if ((Get-Item -LiteralPath $path).Length -ne $part.bytes) { throw "Wrong part size: $expected" }
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $part.sha256) { throw "Checksum failed: $expected" }
        Write-Host "Verified $expected"
        $partStream = [IO.File]::OpenRead($path)
        try { $partStream.CopyTo($out, 8MB) } finally { $partStream.Dispose() }
    }
    $out.Dispose(); $out = $null
    if ((Get-Item -LiteralPath $partial).Length -ne $manifest.bytes -or
        (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash.ToLowerInvariant() -ne $manifest.sha256) {
        throw 'The complete ZIP failed verification.'
    }
    Move-Item -LiteralPath $partial -Destination $target
    Write-Host 'Verified. Extract the ZIP completely, then double-click Install.cmd inside it.'
    if (-not $NoOpen) { Invoke-Item -LiteralPath $target }
} catch {
    if ($out) { $out.Dispose() }
    if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial }
    throw
}
