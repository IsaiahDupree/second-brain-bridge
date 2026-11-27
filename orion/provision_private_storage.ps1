param([Parameter(Mandatory=$true)][string]$CheckerPath,
      [Parameter(Mandatory=$true)][string]$ExpectedCheckerSha256)
$ErrorActionPreference = 'Stop'
# Creates only new, initially empty directories. Never changes an existing tree.
if ($ExpectedCheckerSha256 -notmatch '^[a-f0-9]{64}$') { throw 'A SHA-256 checker pin is required' }
$checker = (Get-Item -LiteralPath $CheckerPath -Force)
if ($checker.PSIsContainer -or ($checker.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Invalid checker' }
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $checker.FullName).Hash.ToLowerInvariant() -ne $ExpectedCheckerSha256) { throw 'Checker hash mismatch' }
$parent = Get-Item -LiteralPath $env:LOCALAPPDATA -Force
if (($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Local application data is a reparse point' }
$parentCheck = (& $checker.FullName -Path $parent.FullName | ConvertFrom-Json)
if (-not $parentCheck.private_allowlist_pass) { throw 'Application data parent is not private' }
$root = Join-Path $parent.FullName 'SecondBrainOrion'
if (Test-Path -LiteralPath $root) { throw 'Storage root already exists; inspect it rather than modifying it' }
New-Item -ItemType Directory -Path $root -ErrorAction Stop | Out-Null
$rootCheck = (& $checker.FullName -Path $root -HardenEmpty | ConvertFrom-Json)
if (-not $rootCheck.private_allowlist_pass) { throw 'Private root check failed; leave for inspection' }
foreach ($relative in @('private','private\jobs','vaults','registry')) {
  $path = Join-Path $root $relative
  New-Item -ItemType Directory -Path $path -ErrorAction Stop | Out-Null
  $result = (& $checker.FullName -Path $path | ConvertFrom-Json)
  if (-not $result.private_allowlist_pass) { throw 'Private directory check failed; leave for inspection' }
}
$tree = (& $checker.FullName -Path $root -Recurse | ConvertFrom-Json)
if (-not $tree.private_allowlist_pass -or $tree.entries_checked -ne 5) { throw 'Unexpected private storage tree' }
[pscustomobject]@{root=$root; identity=[Security.Principal.WindowsIdentity]::GetCurrent().Name; directories=4; entries_checked=$tree.entries_checked; private_allowlist_pass=$tree.private_allowlist_pass; contains_vault_data=$false} | ConvertTo-Json -Compress
