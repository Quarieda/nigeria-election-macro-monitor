# Publish (or refresh) the standalone dashboard as a public web page on GitHub Pages.
# Link: https://quarieda.github.io/nigeria-election-macro-monitor/
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File scripts\publish_github_pages.ps1
# Note: no "$ErrorActionPreference = Stop" here - in Windows PowerShell 5.1 that turns any message a native
# tool (gh, git) writes to stderr into a fatal error. Each step's exit code is checked instead.
$repo = "Quarieda/nigeria-election-macro-monitor"
$url  = "https://quarieda.github.io/nigeria-election-macro-monitor/"
$src  = (Resolve-Path (Join-Path $PSScriptRoot "..\dashboard\Nigeria_Election_Macro_Monitor.html")).Path
$dir  = Join-Path $env:TEMP "em_pages"

function Step($what) { if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $what (exit code $LASTEXITCODE)"; exit 1 } }

cmd /c "gh repo view $repo >nul 2>&1"
$exists = ($LASTEXITCODE -eq 0)

if (Test-Path $dir) { Remove-Item -Recurse -Force $dir }
if ($exists) {
    gh repo clone $repo $dir; Step "download the existing page"
} else {
    New-Item -ItemType Directory $dir | Out-Null
}
Set-Location $dir
if (-not $exists) { git init -q -b main; Step "set up the local folder" }

Copy-Item $src index.html -Force
if (-not (Test-Path .nojekyll)) { New-Item .nojekyll -ItemType File | Out-Null }
git add index.html .nojekyll; Step "stage the page"
git diff --cached --quiet
if ($LASTEXITCODE -eq 0) { Write-Host "Web page already up to date: $url"; exit 0 }
git commit -q -m "Update Nigeria Election Macro Monitor ($(Get-Date -Format yyyy-MM-dd))"; Step "commit the page"

if ($exists) {
    git push -q; Step "upload the page"
} else {
    gh repo create $repo --public --description "Nigeria Election Macro Monitor (dashboard)" --source . --push
    Step "create the GitHub repository"
    gh api -X POST "repos/$repo/pages" -f "source[branch]=main" -f "source[path]=/" | Out-Null
    Step "turn on GitHub Pages"
}
Write-Host "Published. Live in 1-2 minutes at $url"
