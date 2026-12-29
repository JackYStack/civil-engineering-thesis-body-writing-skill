param(
    [string]$DestinationRoot = "$HOME\.codex\skills"
)

$ErrorActionPreference = "Stop"

$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillRoot = Resolve-Path (Join-Path $scriptPath "..")
$skillName = "civil-thesis-body-writing"
$destination = Join-Path $DestinationRoot $skillName

if (-not (Test-Path $DestinationRoot)) {
    New-Item -ItemType Directory -Path $DestinationRoot | Out-Null
}

$backup = $null
$fullTarget = [IO.Path]::GetFullPath($destination)
if ($skillRoot.Path -eq $fullTarget -or $fullTarget.StartsWith($skillRoot.Path + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Use a different source folder for installation."
}
if (Test-Path $destination) {
    $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $backup = "$destination.bak-$timestamp"
    Move-Item -LiteralPath $destination -Destination $backup
    Write-Host "Existing skill backed up to: $backup"
}

# Copy only portable sources. Keep the recipient's own local records on upgrade.
function Copy-CivilSkillFiles([string]$From, [string]$To) {
    New-Item -ItemType Directory -Path $To | Out-Null
    foreach ($item in Get-ChildItem -LiteralPath $From -Force) {
        if ($item.Name -in @(".git", ".worktrees", ".venv-validation", ".superpowers", ".local", "__pycache__")) { continue }
        if ($item.PSIsContainer) {
            Copy-CivilSkillFiles $item.FullName (Join-Path $To $item.Name)
        } else {
            Copy-Item -LiteralPath $item.FullName -Destination $To
        }
    }
}
Copy-CivilSkillFiles $skillRoot.Path $destination
if ($backup) {
    foreach ($rel in @("project-rules", "references/mechanics")) {
        $local = Join-Path (Join-Path $backup $rel) ".local"
        if (Test-Path -LiteralPath $local) {
            Copy-Item -LiteralPath $local -Destination (Join-Path $destination $rel) -Recurse -Force
        }
    }
}

Write-Host "Installed $skillName to: $destination"
Write-Host "Restart Codex to load the skill."
