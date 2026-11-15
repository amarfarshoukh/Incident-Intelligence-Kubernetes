<#
CNRS-L OIP Docker Runtime Data Preparation
Run this from Website_Design_Final_FYP root.
It copies only the runtime files/folders needed by the website into backend/data.
It does NOT copy venv, __pycache__, raw experiments, or the database.
#>

$ErrorActionPreference = "Stop"

$ProjectRoot = (Get-Location).Path
$BackendRoot = Join-Path $ProjectRoot "backend"
$FrontendRoot = Join-Path $ProjectRoot "frontend"

if (!(Test-Path $BackendRoot)) {
    Write-Host "ERROR: backend folder not found. Run this from Website_Design_Final_FYP root." -ForegroundColor Red
    exit 1
}

$IncidentProjectRoot = Split-Path $ProjectRoot -Parent
$GitHubRoot = Split-Path $IncidentProjectRoot -Parent

$FypSource = Join-Path $GitHubRoot "FYP-Operational-Intelligence"
$IncidentSource = $IncidentProjectRoot

$DataRoot = Join-Path $BackendRoot "data"
$DestFyp = Join-Path $DataRoot "FYP-Operational-Intelligence"
$DestIncident = Join-Path $DataRoot "Incident_Project"
$DestAdminWork = Join-Path $BackendRoot "admin_work"

Write-Host "Project root: $ProjectRoot" -ForegroundColor Cyan
Write-Host "FYP source:   $FypSource" -ForegroundColor Cyan
Write-Host "Incident source: $IncidentSource" -ForegroundColor Cyan
Write-Host "Destination data root: $DataRoot" -ForegroundColor Cyan

New-Item -ItemType Directory -Force -Path $DataRoot, $DestFyp, $DestIncident, $DestAdminWork | Out-Null

function Copy-FileIfExists($Source, $Target) {
    if (Test-Path $Source -PathType Leaf) {
        $TargetDir = Split-Path $Target -Parent
        New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
        Copy-Item $Source $Target -Force
        Write-Host "COPIED file: $Source -> $Target" -ForegroundColor Green
    } else {
        Write-Host "MISSING file: $Source" -ForegroundColor Yellow
    }
}

function Copy-FolderIfExists($Source, $Target) {
    if (Test-Path $Source -PathType Container) {
        New-Item -ItemType Directory -Force -Path $Target | Out-Null
        robocopy $Source $Target /E /XD __pycache__ .git .ipynb_checkpoints venv env node_modules /XF *.pyc *.log | Out-Null
        if ($LASTEXITCODE -le 7) {
            $global:LASTEXITCODE = 0
            Write-Host "COPIED folder: $Source -> $Target" -ForegroundColor Green
        } else {
            Write-Host "ROBOCOPY ERROR for: $Source" -ForegroundColor Red
            exit $LASTEXITCODE
        }
    } else {
        Write-Host "MISSING folder: $Source" -ForegroundColor Yellow
    }
}

# 1) Layer 8 runtime files used by geospatial, heatmap, dashboard, intelligence, risk, and assistant
$Layer8Source = Join-Path $FypSource "layer8"
$Layer8Dest = Join-Path $DestFyp "layer8"
New-Item -ItemType Directory -Force -Path $Layer8Dest | Out-Null

$Layer8Files = @(
    "geojson_knowledge_base_preview.json",
    "geojson_alias_dictionary_v2.json",
    "geojson_knowledge_base_v2.pkl",
    "geojson_knowledge_base.pkl",
    "geojson_alias_dictionary.json"
)

foreach ($f in $Layer8Files) {
    Copy-FileIfExists (Join-Path $Layer8Source $f) (Join-Path $Layer8Dest $f)
}

# 2) Optional multilingual GeoJSON folders used by admin/layer8 maintenance code
$GeojsonAllLang = Join-Path $FypSource "geojson_all_languages"
if (Test-Path $GeojsonAllLang) {
    Copy-FolderIfExists $GeojsonAllLang (Join-Path $DestFyp "geojson_all_languages")
}

# 3) Keywords used by Admin and Intelligence Explorer
$KeywordsSource = Join-Path $IncidentSource "keywords"
Copy-FolderIfExists $KeywordsSource (Join-Path $DestIncident "keywords")

# 4) Copy important ML/runtime artifact files wherever they exist under FYP-Operational-Intelligence.
#    The relative folder structure is preserved.
$RuntimeArtifactNames = @(
    "incident_classifier_layer15.pkl",
    "incident_classifier_layer2.pkl",
    "operational_threat_model_V2.pkl",
    "incident_search_index.pkl",
    "events_repository.pkl",
    "multilingual_reports.pkl",
    "layer12_semantic_incident_embeddings.npy",
    "incident_embeddings.npy",
    "incident_metadata.pkl",
    "layer12_semantic_embeddings.npy",
    "layer12_incident_metadata.pkl"
)

if (Test-Path $FypSource) {
    foreach ($artifactName in $RuntimeArtifactNames) {
        $matches = Get-ChildItem -Path $FypSource -Recurse -File -Filter $artifactName -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -notmatch "\\(venv|env|__pycache__|\.git|\.ipynb_checkpoints|node_modules)\\" }

        if ($matches.Count -eq 0) {
            Write-Host "NOT FOUND artifact: $artifactName" -ForegroundColor Yellow
        }

        foreach ($m in $matches) {
            $rel = $m.FullName.Substring($FypSource.Length).TrimStart([char[]]@('\','/'))
            $target = Join-Path $DestFyp $rel
            Copy-FileIfExists $m.FullName $target
        }
    }
} else {
    Write-Host "FYP source folder not found: $FypSource" -ForegroundColor Red
}

# 5) Admin/notification writable JSON files. Create them if missing.
$WritableJsonFiles = @(
    "admin_change_log.json",
    "notifications_events.json",
    "notifications_read.json",
    "all_deleted_locations.json",
    "all_restored_locations.json",
    "all_deleted_taxonomy.json",
    "all_restored_taxonomy.json",
    "_delete_loc.json",
    "_restore_loc.json",
    "_delete_taxonomy.json",
    "_restore_taxonomy.json"
)

foreach ($jf in $WritableJsonFiles) {
    $p = Join-Path $DestAdminWork $jf
    if (!(Test-Path $p)) {
        "[]" | Out-File -FilePath $p -Encoding utf8
        Write-Host "CREATED writable JSON: $p" -ForegroundColor Green
    }
}

# 6) Add/update Docker runtime environment values
$EnvPath = Join-Path $ProjectRoot ".env"
if (!(Test-Path $EnvPath)) {
    if (Test-Path (Join-Path $ProjectRoot ".env.example")) {
        Copy-Item (Join-Path $ProjectRoot ".env.example") $EnvPath
        Write-Host "Created .env from .env.example" -ForegroundColor Green
    } else {
        New-Item -ItemType File -Force -Path $EnvPath | Out-Null
        Write-Host "Created empty .env" -ForegroundColor Green
    }
}

$EnvAdditions = @(
    "DATA_ROOT=/app/data",
    "FYP_PROJECT_DIR=/app/data/FYP-Operational-Intelligence",
    "INCIDENT_PROJECT_DIR=/app/data/Incident_Project",
    "PROJECT_ROOT_DIR=/app/data/Incident_Project",
    "ADMIN_WORK_DIR=/app/admin_work",
    "LAYER8_PREVIEW_PATH=/app/data/FYP-Operational-Intelligence/layer8/geojson_knowledge_base_preview.json",
    "LAYER8_ALIAS_PATH=/app/data/FYP-Operational-Intelligence/layer8/geojson_alias_dictionary_v2.json",
    "LAYER8_KB_PATH=/app/data/FYP-Operational-Intelligence/layer8/geojson_knowledge_base_v2.pkl",
    "INCIDENT_KEYWORDS_EN_PATH=/app/data/Incident_Project/keywords/IncidentKeywords in ENGLISH.txt",
    "INCIDENT_KEYWORDS_FR_PATH=/app/data/Incident_Project/keywords/IncidentKeywords in FRENCH.txt",
    "INCIDENT_KEYWORDS_AR_PATH=/app/data/Incident_Project/keywords/IncidentKeywords using UNDRR and HIP standarization.txt"
)

$existingEnv = Get-Content $EnvPath -Raw
foreach ($line in $EnvAdditions) {
    $key = ($line -split "=", 2)[0]
    if ($existingEnv -notmatch "(?m)^$([regex]::Escape($key))=") {
        Add-Content -Path $EnvPath -Value $line
        Write-Host "Added env: $key" -ForegroundColor Green
    } else {
        Write-Host "Env already exists: $key" -ForegroundColor DarkGray
    }
}

Write-Host ""
Write-Host "Runtime copy finished." -ForegroundColor Green
Write-Host "Next: run python scripts\patch_docker_runtime_paths.py" -ForegroundColor Cyan



