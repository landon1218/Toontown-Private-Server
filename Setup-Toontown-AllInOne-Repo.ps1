param(
    [string]$RepoRoot = "B:\open-toontown-develop",
    [string]$RepoName = "Toontown-Private-Server",
    [string]$CommitMessage = "Create Toontown all-in-one client and server repository"
)

$ErrorActionPreference = "Stop"

function Assert-Command {
    param([string]$Name)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' was not found in PATH."
    }
}

function Invoke-Native {
    param(
        [Parameter(Mandatory=$true)][string]$Exe,
        [Parameter(ValueFromRemainingArguments=$true)][string[]]$Args
    )

    & $Exe @Args
    if ($LASTEXITCODE -ne 0) {
        throw "$Exe failed with exit code $LASTEXITCODE."
    }
}

Write-Host ""
Write-Host "===== TOONTOWN ALL-IN-ONE GITHUB SETUP =====" -ForegroundColor Cyan
Write-Host "Source folder : $RepoRoot"
Write-Host "GitHub repo   : $RepoName (PRIVATE)"
Write-Host ""

if (-not (Test-Path -LiteralPath $RepoRoot -PathType Container)) {
    throw "Repo root does not exist: $RepoRoot"
}

Assert-Command git
Assert-Command gh

Set-Location -LiteralPath $RepoRoot

Write-Host "Checking GitHub login..."
Invoke-Native gh auth status

# Ask Git whether this is actually a repository.
# cmd.exe owns the stderr redirection here so Windows PowerShell 5.1 does not
# turn Git's expected "not a repository" probe message into a terminating error.
$escapedRepoRoot = $RepoRoot.Replace('"', '""')
$gitProbe = & cmd.exe /d /c "git -C `"$escapedRepoRoot`" rev-parse --is-inside-work-tree 2>nul"
$isGitRepo = ($LASTEXITCODE -eq 0 -and (($gitProbe | Out-String).Trim() -eq "true"))

if ($isGitRepo) {
    $existingRemotes = @(git remote)
    if ($LASTEXITCODE -ne 0) {
        throw "Git detected a repository, but its remotes could not be read."
    }

    if ($existingRemotes.Count -gt 0) {
        Write-Host ""
        Write-Host "STOPPED FOR SAFETY: This folder is already a Git repository with remote(s):" -ForegroundColor Yellow
        git remote -v
        Write-Host ""
        Write-Host "No files were deleted and no remote was changed."
        Write-Host "If this is an old/upstream repo, show me the output above and I can give you the safe migration command."
        exit 2
    }

    Write-Host "Existing local Git repository found with no remotes; using it."
    Invoke-Native git branch -M main
}
else {
    Write-Host "No existing Git repository found. Initializing a fresh repository..."
    Invoke-Native git init
    Invoke-Native git branch -M main
}

$gitignorePath = Join-Path $RepoRoot ".gitignore"
$marker = "# ===== Toontown all-in-one repo exclusions ====="

$ignoreBlock = @'
# ===== Toontown all-in-one repo exclusions =====

# Large game assets/resources are intentionally NOT stored in this code repo.
/resources/
/screenshots/

# Python bytecode / caches
**/__pycache__/
*.py[cod]
*.pyo
.pytest_cache/
.mypy_cache/

# Runtime logs / diagnostics
*.log
*.pid
*.tmp
*.temp
/tools/logs/

# Local editor-generated backups
/tools/toontask_editor_backups/
*.bak
*.bak_*
*.old

# Private credentials / signing material
/tools/client_dist/access_keys.json
.env
.env.*
!.env.example
*.pem
*.key
*.pfx
*.p12
id_rsa*
id_ed25519*

# Local archives / patch bundles
*.zip
*.7z
*.rar
*.tar
*.gz

# Virtual environments / build output
.venv/
venv/
env/
build/
dist/
*.egg-info/

# OS / shortcut clutter
Thumbs.db
.DS_Store
*.lnk
'@

if (Test-Path -LiteralPath $gitignorePath) {
    $currentIgnore = Get-Content -LiteralPath $gitignorePath -Raw
    if ($currentIgnore -notmatch [regex]::Escape($marker)) {
        Add-Content -LiteralPath $gitignorePath -Value ("`r`n" + $ignoreBlock) -Encoding UTF8
        Write-Host "Appended Toontown exclusions to existing .gitignore."
    }
    else {
        Write-Host ".gitignore already contains the Toontown exclusion block."
    }
}
else {
    Set-Content -LiteralPath $gitignorePath -Value $ignoreBlock -Encoding UTF8
    Write-Host "Created .gitignore."
}

# Create a small README only if the project does not already have one.
$readmePath = Join-Path $RepoRoot "README.md"
if (-not (Test-Path -LiteralPath $readmePath)) {
    $readme = @'
# Toontown Private Server

All-in-one source repository for the Toontown client and server code.

## Included

- Client and shared Python source
- AI/server source
- UberDOG/server source
- Windows launch and server-management scripts
- Development/editor/test tooling
- Configuration and other code-side project files

## Not included

The `resources/` directory is intentionally excluded from Git because it contains the large game assets.

Local runtime logs, Python caches, editor backups, archives, and private signing/access-key files are also excluded.
'@
    Set-Content -LiteralPath $readmePath -Value $readme -Encoding UTF8
    Write-Host "Created README.md."
}

Write-Host ""
Write-Host "Staging code..."
Invoke-Native git add .

# Explicit checks for the exclusions that matter most.
$trackedResources = @(git ls-files "resources/*")
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify whether resources are tracked."
}
if ($trackedResources.Count -gt 0) {
    throw "Safety check failed: files under resources/ are staged/tracked."
}

$trackedAccessKeys = @(git ls-files "tools/client_dist/access_keys.json")
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify access_keys.json tracking state."
}
if ($trackedAccessKeys.Count -gt 0) {
    throw "Safety check failed: tools/client_dist/access_keys.json is staged/tracked."
}

# Check staged files for GitHub-hostile large files.
$stagedFiles = @(git diff --cached --name-only --diff-filter=ACMR)
if ($LASTEXITCODE -ne 0) {
    throw "Could not enumerate staged files."
}

$largeFiles = @()

foreach ($relative in $stagedFiles) {
    if ([string]::IsNullOrWhiteSpace($relative)) { continue }

    $full = Join-Path $RepoRoot ($relative -replace '/', '\')
    if (Test-Path -LiteralPath $full -PathType Leaf) {
        $item = Get-Item -LiteralPath $full
        if ($item.Length -ge 90MB) {
            $largeFiles += [PSCustomObject]@{
                File = $relative
                MiB  = [math]::Round($item.Length / 1MB, 2)
            }
        }
    }
}

if ($largeFiles.Count -gt 0) {
    Write-Host ""
    Write-Host "STOPPED: staged files >= 90 MiB were found:" -ForegroundColor Red
    $largeFiles | Format-Table -AutoSize
    Write-Host "Nothing has been committed or pushed."
    exit 3
}

# Catch common credential filenames that might have been missed.
$suspiciousPatterns = @(
    '(^|/)\.env($|\.)',
    '(^|/)(id_rsa|id_ed25519)',
    '(?i)(private[_-]?key|secret|token|password|credentials).*\.(json|txt|pem|key|cfg|ini)$',
    '(?i)\.(pfx|p12|pem|key)$'
)

$suspicious = @()
foreach ($relative in $stagedFiles) {
    foreach ($pattern in $suspiciousPatterns) {
        if ($relative -match $pattern) {
            $suspicious += $relative
            break
        }
    }
}

if ($suspicious.Count -gt 0) {
    Write-Host ""
    Write-Host "STOPPED: possible credential/private-key filenames are staged:" -ForegroundColor Red
    $suspicious | Sort-Object -Unique | ForEach-Object { Write-Host "  $_" }
    Write-Host "Review these files before pushing. Nothing has been committed or pushed."
    exit 4
}

Write-Host ""
Write-Host "===== STAGED SUMMARY =====" -ForegroundColor Cyan
Write-Host ("Files staged : {0}" -f $stagedFiles.Count)

& git check-ignore "resources" 1>$null 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "resources/   : ignored (correct)" -ForegroundColor Green
}
else {
    Write-Host "resources/   : could not verify ignore rule" -ForegroundColor Yellow
}

& git check-ignore "tools/client_dist/access_keys.json" 1>$null 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "access keys  : ignored (correct)" -ForegroundColor Green
}
else {
    Write-Host "access keys  : could not verify ignore rule" -ForegroundColor Yellow
}

Write-Host ""
git status --short

if ($stagedFiles.Count -eq 0) {
    throw "Nothing is staged. No repository was created on GitHub."
}

Write-Host ""
$answer = Read-Host "Create PRIVATE GitHub repo '$RepoName' and push these staged files? Type YES"
if ($answer -cne "YES") {
    Write-Host "Cancelled before commit/push. Your source files were not changed."
    exit 0
}

# Make sure the requested remote repo does not already exist.
# Suppress gh's expected "not found" stderr using cmd.exe for PowerShell 5.1.
$escapedRepoName = $RepoName.Replace('"', '""')
& cmd.exe /d /c "gh repo view `"$escapedRepoName`" --json name 1>nul 2>nul"
$repoAlreadyExists = ($LASTEXITCODE -eq 0)

if ($repoAlreadyExists) {
    throw "GitHub repository '$RepoName' already exists. Stopping to avoid pushing to the wrong repo."
}

Write-Host ""
Write-Host "Creating initial commit..."
Invoke-Native git commit -m $CommitMessage

Write-Host ""
Write-Host "Creating PRIVATE GitHub repository and pushing main..."
Invoke-Native gh repo create $RepoName --private --source=. --remote=origin --push --description "Toontown client and server source in one repository; game resources excluded."

Write-Host ""
Write-Host "===== SUCCESS =====" -ForegroundColor Green
Write-Host "Repository created and pushed."
Write-Host ""
git remote -v
Write-Host ""
git status
