param([Parameter(Mandatory = $true)][string]$Path, [switch]$Recurse, [switch]$HardenEmpty)
$ErrorActionPreference = 'Stop'
# Strict allowlist, not an effective-access calculation: unfamiliar allow ACEs,
# including inherited and inherit-only entries, fail closed.
$item = Get-Item -LiteralPath $Path -Force
$current = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$allowed = @($current, 'S-1-5-18', 'S-1-5-32-544') # process identity, SYSTEM, Administrators
if ($HardenEmpty) {
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Only a regular empty job output directory may be hardened' }
    if (@(Get-ChildItem -LiteralPath $item.FullName -Force).Count -ne 0) { throw 'Refusing to change ACL on a nonempty directory' }
    & icacls $item.FullName /inheritance:r /grant:r ("*${current}:(OI)(CI)F") '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Unable to protect job output directory' }
}
$unexpected = 0
$checked = 0
$pending = [System.Collections.Generic.Stack[System.IO.FileSystemInfo]]::new()
$pending.Push($item)
while ($pending.Count -gt 0) {
    $entry = $pending.Pop()
    if (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse point is not an accepted private path' }
    $checked++
    if ($checked -gt 100000) { throw 'ACL tree exceeds the bounded review limit' }
    $acl = Get-Acl -LiteralPath $entry.FullName
    foreach ($ace in $acl.Access) {
        if ($ace.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow) { continue }
        try { $sid = $ace.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value }
        catch { throw 'An ACL identity could not be resolved; refusing to classify the path private' }
        if ($sid -notin $allowed) { $unexpected++ }
    }
    if ($Recurse -and $entry.PSIsContainer) {
        foreach ($child in Get-ChildItem -LiteralPath $entry.FullName -Force) { $pending.Push($child) }
    }
}
[pscustomobject]@{
    path = $item.FullName
    private_allowlist_pass = ($unexpected -eq 0)
    unexpected_allow_ace_count = $unexpected
    entries_checked = $checked
    assessment = 'Strict ACE allowlist only; verify parent traversal, service identity, and network shares separately.'
} | ConvertTo-Json -Compress
