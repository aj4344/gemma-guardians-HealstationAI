# HealStation AI - install on Windows 10/11 for one device (OPS-02).
#
#   powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1          # asks for the PIN
#   powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1 -DryRun  # show every step, change nothing
#
# Parameters
#   -Prefix DIR        where the program goes                        (default C:\HealStation)
#   -StateDir DIR      patient data, models and logs                 (default C:\ProgramData\HealStation)
#   -Model NAME        Ollama model to pull                          (default gemma4:e2b)
#   -SkipModels        do not download the speech or AI model now
#   -NoTask            do not register the start-at-sign-in task
#   -NonInteractive    never ask questions
#   -DryRun            print the steps
#
# The encryption key is kept in Windows Credential Manager (protected by your Windows account), not in a file next
# to the data. This script does not download or run installers for you: Python, Tesseract and Ollama are installed by
# you from their own sites (or winget), and the script tells you which are missing.
#
# NOTE: written for Windows PowerShell 5.1 and PowerShell 7. It could not be run in the environment it was written in.
[CmdletBinding()]
param(
    [string]$Prefix = 'C:\HealStation',
    [string]$StateDir = (Join-Path $env:ProgramData 'HealStation'),
    [string]$Model = 'gemma4:e2b',
    [switch]$SkipModels,
    [switch]$NoTask,
    [switch]$NonInteractive,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$Source = Split-Path -Parent $PSScriptRoot
$DataDir = Join-Path $StateDir 'data'
$ModelsDir = Join-Path $StateDir 'models'
$LogDir = Join-Path $StateDir 'logs'
$Venv = Join-Path $Prefix '.venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$TaskName = 'HealStation AI'

function Say([string]$text) { Write-Host ''; Write-Host "== $text" }
function Note([string]$text) { Write-Host "   $text" }
function Step([string]$text, [scriptblock]$action) {
    if ($DryRun) { Write-Host "   + $text" } else { & $action }
}
function Fail([string]$text) { Write-Host "error: $text" -ForegroundColor Red; exit 1 }

# ── 1. checks ────────────────────────────────────────────────────────────────────────────────────────────────────
Say 'Checking this machine'
if (-not (Test-Path (Join-Path $Source 'requirements.lock'))) { Fail "run this from a HealStation checkout ($Source has no requirements.lock)" }

$PythonLauncher = $null
foreach ($version in '3.12', '3.11', '3.13', '3.10') {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py "-$version" -c 'import sys' 2>$null
        if ($LASTEXITCODE -eq 0) { $PythonLauncher = @('py', "-$version"); break }
    }
}
if (-not $PythonLauncher) { Fail 'Python 3.10 to 3.13 is required. Install it from https://www.python.org/downloads/ (tick "Add py launcher"), then run this again.' }
Note ("Python: " + ($PythonLauncher -join ' '))

$Tesseract = Get-Command tesseract -ErrorAction SilentlyContinue
if (-not $Tesseract) {
    $candidate = Join-Path $env:ProgramFiles 'Tesseract-OCR\tesseract.exe'
    if (Test-Path $candidate) { $Tesseract = $candidate }
}
if ($Tesseract) {
    $languages = (& $(if ($Tesseract -is [string]) { $Tesseract } else { $Tesseract.Source }) --list-langs 2>&1) -join ' '
    foreach ($language in 'eng', 'hin', 'mar') {
        if ($languages -notmatch "\b$language\b") { Note "WARNING: Tesseract has no '$language' language data: scanned reports in that language cannot be read." }
    }
} else {
    Note 'WARNING: Tesseract OCR is not installed: scanned PDF pages and report photos cannot be read (text PDFs still work).'
    Note '         Install it (winget install UB-Mannheim.TesseractOCR) and add Hindi and Marathi in its installer.'
}
$freeGb = [math]::Round((Get-PSDrive -Name ((Split-Path -Qualifier $StateDir).TrimEnd(':'))).Free / 1GB, 1)
if ($freeGb -lt 10) { Note "WARNING: only $freeGb GB free for $StateDir; the models alone need several GB." }

# ── 2. the program ───────────────────────────────────────────────────────────────────────────────────────────────
Say "Program files in $Prefix"
if (-not (Test-Path (Join-Path $Source 'frontend\dist\index.html'))) {
    if (Get-Command npm -ErrorAction SilentlyContinue) {
        Step "(in $Source\frontend) npm ci; npm run build" { Push-Location (Join-Path $Source 'frontend'); npm ci; npm run build; Pop-Location }
    } else {
        Note 'WARNING: frontend\dist is missing and npm is not installed: only the API would be served.'
        Note '         Build it on another machine (cd frontend; npm ci; npm run build) and copy frontend\dist here.'
    }
}
Step "copy $Source to $Prefix (without .git, node_modules, tests, data, keys)" {
    New-Item -ItemType Directory -Force -Path $Prefix | Out-Null
    robocopy $Source $Prefix /E /NFL /NDL /NJH /NJS /NP /XD .git node_modules .venv tests data secrets __pycache__ /XF .env '*.key' | Out-Null
    if ($LASTEXITCODE -ge 8) { Fail "copying the program failed (robocopy exit $LASTEXITCODE)" }
}
Step "$($PythonLauncher -join ' ') -m venv $Venv" { & $PythonLauncher[0] $PythonLauncher[1] -m venv $Venv; if ($LASTEXITCODE -ne 0) { Fail 'could not create the virtual environment' } }
Note 'installing Python packages from requirements.lock (every package is checked against its hash)'
Step "$Py -m pip install --require-hashes --no-deps -r $Prefix\requirements.lock" {
    & $Py -m pip install --quiet --require-hashes --no-deps -r (Join-Path $Prefix 'requirements.lock')
    if ($LASTEXITCODE -ne 0) { Fail 'installing the packages failed (is the internet connected?)' }
}

# ── 3. folders and settings ──────────────────────────────────────────────────────────────────────────────────────
Say 'Folders and settings'
Step "create $DataDir, $ModelsDir, $LogDir readable only by $env:USERNAME, SYSTEM and Administrators" {
    foreach ($folder in $DataDir, $ModelsDir, $LogDir) { New-Item -ItemType Directory -Force -Path $folder | Out-Null }
    & icacls $StateDir /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' | Out-Null
}
$EnvFile = Join-Path $Prefix '.env'
if (Test-Path $EnvFile) {
    Note "keeping existing $EnvFile"
} else {
    Step "write $EnvFile (settings only, no secrets)" {
        @(
            '# HealStation AI settings. Documented in .env.example.',
            'DEPLOYMENT_MODE=single',
            'API_HOST=127.0.0.1',
            'API_PORT=8001',
            "DATA_DIR=$DataDir",
            "HF_HOME=$ModelsDir",
            'KEK_USE_KEYRING=true',
            'KEK_AUTO_CREATE=true',
            'LOCAL_STT_LOCAL_FILES_ONLY=true',
            "LOCAL_GEMMA_MODEL=$Model",
            'LOG_FORMAT=json'
        ) | Set-Content -Path $EnvFile -Encoding ascii
    }
}
Note 'The encryption key is created on first start in Windows Credential Manager (this Windows account).'
Note 'Seal a copy under a passphrase and keep it elsewhere:'
Note "  cd $Prefix; $Py -m healstation.cli export-key --out kek-export.json"

# ── 4. models ────────────────────────────────────────────────────────────────────────────────────────────────────
Say 'Models (needs internet once)'
if ($SkipModels) {
    Note ('skipped (-SkipModels). Later, while online: set LOCAL_STT_LOCAL_FILES_ONLY=false, run download_stt_model.py, then: ollama pull ' + $Model)
} else {
    Step "$Py download_stt_model.py" {
        $env:HF_HOME = $ModelsDir; $env:LOCAL_STT_LOCAL_FILES_ONLY = 'false'
        Push-Location $Prefix; & $Py download_stt_model.py; Pop-Location
        Remove-Item Env:\LOCAL_STT_LOCAL_FILES_ONLY
    }
    if (Get-Command ollama -ErrorAction SilentlyContinue) {
        Step "ollama pull $Model" { ollama pull $Model }
    } else {
        Note ('Ollama is not installed. Install it from https://ollama.com/download, then: ollama pull ' + $Model)
        Note 'Until then, assessments use the built-in emergency rules only.'
    }
}

# ── 5. first sign-in ─────────────────────────────────────────────────────────────────────────────────────────────
Say 'PIN for this device'
if (-not $NonInteractive -and -not $DryRun) {
    $secure = Read-Host '   Choose a PIN of 4-8 digits (empty = no PIN)' -AsSecureString
    $pin = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    if ($pin) {
        Push-Location $Prefix
        $pin | & $Py -m healstation.cli set-pin --pin-stdin
        Pop-Location
    } else { Note 'no PIN set' }
    $pin = $null
} else {
    Note "set one later: cd $Prefix; $Py -m healstation.cli set-pin"
}

# ── 6. start at sign-in ──────────────────────────────────────────────────────────────────────────────────────────
Say 'Start at sign-in'
if ($NoTask) {
    Note "skipped (-NoTask). Start by hand: cd $Prefix; $Py api.py"
} else {
    Step "register the scheduled task '$TaskName' (runs api.py at sign-in, logs to $LogDir\healstation.log)" {
        $command = "Set-Location '$Prefix'; & '$Py' api.py *>> '$LogDir\healstation.log'"
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -Command `"$command`""
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $settings = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
        Start-ScheduledTask -TaskName $TaskName
    }
    if (-not $DryRun) {
        Write-Host -NoNewline '   waiting for the service'
        for ($i = 0; $i -lt 60; $i++) {
            try {
                if ((Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8001/api/v2/health/live' -TimeoutSec 2).StatusCode -eq 200) { Write-Host ' - up'; break }
            } catch { Write-Host -NoNewline '.'; Start-Sleep -Seconds 1 }
        }
    }
}

# ── 7. check ─────────────────────────────────────────────────────────────────────────────────────────────────────
Say 'Readiness check'
Step "$Py check_offline_ready.py" { Push-Location $Prefix; & $Py check_offline_ready.py; Pop-Location }

Say 'Done'
Note ('Open http://127.0.0.1:8001 on this computer. Logs: ' + (Join-Path $LogDir 'healstation.log') + ' (they contain no patient details; delete old ones now and then).')
if ($DryRun) { Note '(dry run: nothing was changed)' }
