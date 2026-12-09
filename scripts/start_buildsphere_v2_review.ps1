#Requires -Version 7.0
param([switch]$Restart)
# This launcher intentionally leaves the external AI provider disabled.
# It never loads .env credentials and only manages processes it started.

$ErrorActionPreference='Stop'
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $repoRoot
if ((git branch --show-current) -ne 'feature/buildsphere-v2') { throw 'Switch to feature/buildsphere-v2 before starting this review.' }
if (-not (Test-Path -LiteralPath '.venv312/Scripts/python.exe')) { throw 'The existing .venv312 environment is required. See DEVELOPER_GUIDE.md.' }
$pythonExe=Join-Path $repoRoot '.venv312/Scripts/python.exe'
$reviewRoot=Join-Path $repoRoot 'outputs/v2-local-review'
$null=New-Item -ItemType Directory -Path $reviewRoot -Force
$metadata=Join-Path $reviewRoot 'processes.json'
$repoPattern=[regex]::Escape($repoRoot)
if (Test-Path -LiteralPath $metadata) {
 $old=Get-Content -LiteralPath $metadata -Raw | ConvertFrom-Json
 $recorded=@($old.api,$old.web,$old.worker)
 $all=@(Get-CimInstance Win32_Process)
 $running=@($all | Where-Object { $_.ProcessId -in $recorded })
 if ($running.Count -and -not $Restart) { throw 'Review processes are already recorded. Use -Restart after checking the local review.' }
 if ($Restart -and $running.Count) {
  foreach ($process in $running) {
   if ($process.CommandLine -notmatch $repoPattern -or $process.CommandLine -notmatch '(8022|3022|v2-local-review)') {
    throw ('Recorded process cannot be verified as this launcher owns it: '+$process.ProcessId+'. Inspect it manually; nothing was stopped.')
   }
  }
  $owned=[System.Collections.Generic.HashSet[int]]::new()
  foreach ($process in $running) { $null=$owned.Add([int]$process.ProcessId) }
  do {
   $found=$false
   foreach ($process in $all) { if ($owned.Contains([int]$process.ParentProcessId) -and $owned.Add([int]$process.ProcessId)) { $found=$true } }
  } while ($found)
  Stop-Process -Id @($owned) -ErrorAction SilentlyContinue
 }
}
foreach ($port in @(8022,3022)) {
 if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw ('Port '+$port+' is already in use; unrelated processes will not be stopped.') }
}
$env:PYTHON_DOTENV_DISABLED='1'
$env:ENVIRONMENT='development'
$env:AUTH_MODE='dev_header'
$env:DATABASE_URL='sqlite:///'+($reviewRoot.Replace('\','/'))+'/review-20261209.db'
$env:WORKSPACE_ROOT=$reviewRoot+'/workspace'
$env:LLM_PROVIDER='gemini'
$env:GEMINI_API_KEY=''
$env:GEMINI_MODEL='gemini-2.5-flash'
$env:LLM_MAX_ATTEMPTS='1'
$env:LLM_TASK_MAX_TOKENS='20000'
$env:LLM_RUN_MAX_TOKENS='20000'
$env:FAKE_LLM_SCRIPT=''
$env:API_KEY=[Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
& .venv312/Scripts/python.exe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
$seed=@'
import json
from src.platform.database import get_session_factory
from src.platform.repositories import users, organizations, projects
from src.platform.models import MembershipRole
with get_session_factory()() as db:
 u=users.get_by_email(db,'review@buildsphere.local') or users.create(db,email='review@buildsphere.local',name='Local Reviewer')
 o=organizations.get_by_slug(db,'v2-review') or organizations.create(db,name='BuildSphere Local Review',slug='v2-review')
 if not organizations.get_membership(db,organization_id=o.id,user_id=u.id): organizations.add_member(db,organization_id=o.id,user_id=u.id,role=MembershipRole.OWNER)
 p=projects.get_by_org_and_slug(db,organization_id=o.id,slug='buildsphere-source') or projects.create(db,organization_id=o.id,name='BuildSphere Source',slug='buildsphere-source',description='Actual development-branch source for local review. No simulated AI outputs.')
 db.commit()
 print(json.dumps({'user_id':u.id,'project_id':p.id,'organization_id':o.id}))
'@
$seedInfo=($seed | & .venv312/Scripts/python.exe -) | ConvertFrom-Json
$seedInfo | ConvertTo-Json | Set-Content -LiteralPath "$reviewRoot/identity.json"
$api=Start-Process -FilePath $pythonExe -ArgumentList '-m','uvicorn','api:app','--host','127.0.0.1','--port','8022' -WindowStyle Hidden -PassThru -RedirectStandardOutput "$reviewRoot/api-8022.log" -RedirectStandardError "$reviewRoot/api-8022-error.log"
$worker=Start-Process -FilePath $pythonExe -ArgumentList '-m','src.workflows.worker','--worker-id','v2-local-review','--poll-interval','0.5' -WindowStyle Hidden -PassThru -RedirectStandardOutput "$reviewRoot/worker-8022.log" -RedirectStandardError "$reviewRoot/worker-8022-error.log"
$env:BUILDSPHERE_API_URL='http://127.0.0.1:8022'
$env:BUILDSPHERE_API_KEY=$env:API_KEY
$env:BUILDSPHERE_AUTH_MODE='development'
$env:BUILDSPHERE_ALLOW_DEV_IDENTITY='true'
$env:BUILDSPHERE_DEV_USER_ID=$seedInfo.user_id
$env:NEXT_TELEMETRY_DISABLED='1'
$web=Start-Process -FilePath 'node.exe' -ArgumentList ('"'+(Join-Path $repoRoot 'web/node_modules/next/dist/bin/next')+'"'),'start' ,'--hostname','127.0.0.1','--port','3022' -WorkingDirectory (Join-Path (Get-Location) 'web') -WindowStyle Hidden -PassThru -RedirectStandardOutput "$reviewRoot/web-3022.log" -RedirectStandardError "$reviewRoot/web-3022-error.log"
@{api=$api.Id;worker=$worker.Id;web=$web.Id;url='http://127.0.0.1:3022';project=$seedInfo.project_id;application_sha=(git rev-parse HEAD);working_tree_changes=[bool](git status --porcelain --untracked-files=no);branch='feature/buildsphere-v2';provider_enabled=$false} | ConvertTo-Json | Set-Content -LiteralPath "$reviewRoot/processes.json"
$readyDeadline=[DateTime]::UtcNow.AddSeconds(30)
$apiReady=$false
while ([DateTime]::UtcNow -lt $readyDeadline) {
 try { $null=Invoke-WebRequest -Uri 'http://127.0.0.1:8022/health' -TimeoutSec 1 -ErrorAction Stop; $apiReady=$true; break }
 catch { Start-Sleep -Milliseconds 500 }
}
if (-not $apiReady) { throw 'Local API did not become ready within 30 seconds' }
$webReady=$false
$webDeadline=[DateTime]::UtcNow.AddSeconds(30)
while ([DateTime]::UtcNow -lt $webDeadline) {
 try { $session=Invoke-RestMethod -Uri 'http://127.0.0.1:3022/api/session' -TimeoutSec 1 -ErrorAction Stop; $webReady=$true; break }
 catch { Start-Sleep -Milliseconds 500 }
}
if (-not $webReady) { throw 'Local web server did not become ready within 30 seconds. Process metadata and logs are retained.' }
$session | Select-Object mode,apiConfigured
Write-Output 'Local review started at http://127.0.0.1:3022 using preserved review data.'
