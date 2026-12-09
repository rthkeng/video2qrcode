<#
.SYNOPSIS
    Prepare a fresh Windows 11 PC to run FrameIO_Uploader.exe (Frame.io drop-folder -> QR kiosk).

.DESCRIPTION
    There is nothing to *install* for the app itself: the PyInstaller onefile bundle already
    carries python312.dll, VCRUNTIME140.dll / VCRUNTIME140_1.dll, ucrtbase.dll + the
    api-ms-win-* shims, and its own OpenSSL (libcrypto/libssl). No Python, no pip, no
    Visual C++ redistributable, no .NET.

    What a fresh PC does need is environment prep, which this script performs:
      1. locate the exe and remove the "downloaded from the internet" block (SmartScreen MOTW)
      2. prove port 8000 is free (used only by the short-lived local OAuth callback)
      3. confirm the data folder is writable
      4. confirm outbound HTTPS to the exact hosts the app talks to
      5. optionally trust the app's self-signed cert machine-wide  (-TrustCert, after first run)
      6. optionally launch the app automatically at logon          (-AutoStart)

    Read-only by default with -CheckOnly. Changes need admin rights; the script re-launches
    itself elevated unless -CheckOnly/-DryRun is given.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_target_pc.ps1 -CheckOnly
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_target_pc.ps1
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_target_pc.ps1 -TrustCert -AutoStart
#>
#Requires -Version 5.0
[CmdletBinding()]
param(
    [string]   $AppDir    = '',                  # folder holding FrameIO_Uploader.exe (default: this script's folder, then .\dist)
    [string]   $ExeName   = 'FrameIO_Uploader.exe',
    [ValidateRange(1, 65535)][int] $Port = 8000, # keep in sync with the Adobe app redirect URI https://localhost:<port>/callback
    [switch]   $CheckOnly,                        # report only, change nothing
    [switch]   $DryRun,                           # print the changes it would make
    [switch]   $NoFirewall,                       # accepted for compatibility; no inbound rule is needed
    [switch]   $TrustCert,                        # import data\cert.pem into LocalMachine\Root
    [string]   $CertPath = '',
    [switch]   $AutoStart                         # scheduled task: start the app at logon
)

$ErrorActionPreference = 'Stop'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}

$script:ok = 0; $script:warn = 0; $script:fail = 0
function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "   OK    $m" -ForegroundColor Green; $script:ok++ }
function Note($m) { Write-Host "   NOTE  $m" -ForegroundColor Yellow; $script:warn++ }
function Bad($m)  { Write-Host "   FAIL  $m" -ForegroundColor Red;   $script:fail++ }
function DoWork($what, [scriptblock]$body) {
    if ($CheckOnly) { Note "skipped (CheckOnly): $what"; return }
    if ($DryRun)    { Note "would: $what"; return }
    & $body
    Ok $what
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# --- elevate unless this is a read-only pass -------------------------------------------------
if (-not $CheckOnly -and -not $DryRun -and -not (Test-Admin)) {
    Write-Host 'Administrator rights are needed for the certificate / startup steps.' -ForegroundColor Yellow
    Write-Host 'Re-launching elevated - accept the User Account Control prompt.' -ForegroundColor Yellow
    $args_ = @('-NoProfile','-ExecutionPolicy','Bypass','-File', "`"$($MyInvocation.MyCommand.Path)`"")
    foreach ($k in 'AppDir','ExeName','Port','CertPath') { if (Get-Variable $k -ValueOnly) { $args_ += "-$k"; $args_ += (Get-Variable $k -ValueOnly) } }
    foreach ($sw in 'NoFirewall','TrustCert','AutoStart') { if (Get-Variable $sw -ValueOnly) { $args_ += "-$sw" } }
    Start-Process powershell -Verb RunAs -ArgumentList $args_
    exit
}

# --- 1. locate the executable ----------------------------------------------------------------
Step 'Locating the application'
$candidates = @()
if ($AppDir) { $candidates += (Join-Path $AppDir $ExeName) }
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$candidates += (Join-Path $here $ExeName)
$candidates += (Join-Path $here ("dist\" + $ExeName))
$candidates += (Join-Path (Split-Path -Parent $here) ("dist\" + $ExeName))   # repo layout: deploy\..\dist
$candidates += (Join-Path (Get-Location) ("dist\" + $ExeName))
$exe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $exe) {
    Bad "no $ExeName found in: $($candidates -join '; ') - copy the dist\ folder to this PC first"
} else {
    $exe = (Resolve-Path $exe).Path
    $root = Split-Path -Parent $exe
    Ok ('exe: ' + $exe + ' (' + [math]::Round((Get-Item $exe).Length/1MB,1) + ' MB)')
    # SmartScreen / Mark-of-the-Web: a downloaded or unzipped exe is flagged and Windows may refuse it
    $streams = Get-Item $exe -Stream * -ErrorAction SilentlyContinue | Where-Object { $_.Stream -eq 'Zone.Identifier' }
    if ($streams) {
        DoWork "unblocked $ExeName (Zone.Identifier removed)" { Unblock-File -Path $exe }
    } else {
        Ok 'exe carries no Zone.Identifier (not blocked by SmartScreen)'
    }
}

# --- 2. runtime dependencies: nothing to install ---------------------------------------------
Step 'Runtime prerequisites'
Ok 'Windows 11 x64 assumed; no Python, pip, Visual C++ redistributable, OpenSSL or .NET needed'
Note 'the .exe bundles python312.dll, VCRUNTIME140*.dll, ucrtbase.dll, api-ms-win-* shims, libcrypto/libssl and the Tcl/Tk runtime'
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { Note "this shell is $env:PROCESSOR_ARCHITECTURE; the build is x64 only" }

# --- 3. port 8000 -------------------------------------------------------------------------------
Step "Port $Port"
$listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
if (-not $listeners) {
    Ok "port $Port is free"
} else {
    $names = $listeners | ForEach-Object { (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName } | Sort-Object -Unique
    if ($names -contains ($ExeName -replace '\.exe$','')) { Ok "already running: $ExeName is listening on $Port" }
    else { Bad "port $Port is taken by: $($names -join ', ') - stop that app or change the port in data\config.json AND the Adobe app redirect URI" }
}

# --- 4. firewall: no inbound rule is needed ----------------------------------------------------
Step 'Windows Defender Firewall'
Note 'no inbound rule needed: the app hosts no web UI; the OAuth callback listens on 127.0.0.1 only'

# --- 5. writable data folder --------------------------------------------------------------------
Step 'Data folder'
if ($exe) {
    $data = Join-Path $root 'data'
    if (-not (Test-Path $data)) {
        DoWork "created $data" { New-Item -ItemType Directory -Path $data | Out-Null }
    }
    if (Test-Path $data) {
        $probe = Join-Path $data ('.write-test-' + [guid]::NewGuid().ToString('N').Substring(0,8))
        try {
            Set-Content -Path $probe -Value 'x' -ErrorAction Stop
            Remove-Item $probe -Force
            Ok "data folder is writable: $data"
        } catch {
            Bad "data folder is NOT writable ($_) - move the app out of Program Files or grant Modify"
        }
    }
    Note 'first launch creates data\watch_folder, data\processed_folder, data\failed_folder, data\qr_codes and a self-signed cert'
}

# --- 6. outbound HTTPS to the hosts the app uses ------------------------------------------------
Step 'Outbound connectivity (TCP 443)'
$hosts = @('api.frame.io', 'ims-na1.adobelogin.com',
           'frameio-uploads-production.s3-accelerate.amazonaws.com', 's3.amazonaws.com')
foreach ($h in $hosts) {
    $client = New-Object Net.Sockets.TcpClient
    try {
        $ar = $client.BeginConnect($h, 443, $null, $null)
        if ($ar.AsyncWaitHandle.WaitOne(5000) -and $client.Connected) { Ok "$h :443 reachable" }
        else { Bad "$h :443 unreachable (proxy/firewall?) - uploads and login will fail" }
    } catch {
        Bad "$h :443 connect failed: $($_.Exception.Message)"
    } finally { $client.Close() }
}
Note 'the S3 upload host comes back from the Frame.io API, so allow generic HTTPS egress if a proxy is in play'

# --- 7. optional: trust the self-signed cert -----------------------------------------------------
Step 'HTTPS trust (kiosk browsers)'
if (-not $CertPath -and $exe) { $CertPath = Join-Path $root 'data\cert.pem' }
if (-not $TrustCert) {
    Note "not trusting the cert (pass -TrustCert). Without it the kiosk browser shows a 'not private' warning on https://localhost:$Port"
    if ($CertPath -and (Test-Path $CertPath)) { Note "cert found: $CertPath" } else { Note 'no data\cert.pem yet - it is generated on the first run of the app' }
} elseif (-not (Test-Path $CertPath)) {
    Bad "certificate not found: $CertPath - start the app once so it generates data\cert.pem, then re-run with -TrustCert"
} else {
    $cert = New-Object Security.Cryptography.X509Certificates.X509Certificate2 $CertPath
    $sanExt = $cert.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.17' }
    $sanText = if ($sanExt) { $sanExt.Format($false) } else { '' }
    $nameOk = ($cert.Subject -match 'CN=localhost') -or ($sanText -match 'localhost|127\.0\.0\.1')
    $dateOk = ($cert.NotBefore -le (Get-Date)) -and ($cert.NotAfter -ge (Get-Date))
    if (-not $nameOk) {
        Bad "refusing to trust ${CertPath}: certificate is not issued for localhost (subject: $($cert.Subject))"
    } elseif (-not $dateOk) {
        Bad "refusing to trust ${CertPath}: certificate is expired or not yet valid"
    } else {
        $thumb = $cert.Thumbprint
        $inStore = Get-ChildItem Cert:\LocalMachine\Root -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $thumb }
        if ($inStore) { Ok "cert already trusted (thumbprint $thumb)" }
        else {
            DoWork "imported $CertPath into LocalMachine\Root (thumbprint $thumb)" {
                Import-Certificate -FilePath $CertPath -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
            }
            Note 'a machine-wide trusted self-signed root is a security trade-off: fine for a locked-down kiosk, delete it with: Get-ChildItem Cert:\LocalMachine\Root | Where Thumbprint -eq <thumb> | Remove-Item'
        }
    }
}

# --- 8. optional: start at logon -----------------------------------------------------------------
Step 'Kiosk autostart'
$taskName = 'FrameIO QR Uploader'
if (-not $AutoStart) {
    Note 'no autostart configured (pass -AutoStart to add a logon task)'
} elseif (-not $exe) {
    Bad 'cannot register autostart: exe not found'
} else {
    $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($t) { Ok "logon task already present: $taskName" }
    else {
        DoWork "registered logon task: $taskName (working folder $root)" {
            $action  = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $root
            $trigger = New-ScheduledTaskTrigger -AtLogOn
            $set     = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
            Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $set -Description 'Frame.io drop-folder to QR code kiosk app' | Out-Null
        }
    }
    Note 'autostart still cannot log in to Adobe by itself: tokens are kept in memory, so a human signs in after every reboot'
}

# --- summary -------------------------------------------------------------------------------------
Step 'Summary'
Write-Host ("   checks passed: {0}   notes: {1}   failures: {2}" -f $script:ok, $script:warn, $script:fail)
if ($script:fail -eq 0) {
    Write-Host "`n   Next human step:" -ForegroundColor Cyan
    Write-Host "     1. start $ExeName (double-click, or the logon task)"
    Write-Host "     2. in Configuration, click 'Log in with Frame.io' and accept or trust the cert"
    Write-Host "     3. select the Frame.io destination folder, then Start service"
    Write-Host "     4. drop a video into data\watch_folder and check the Customer display"
} else {
    Write-Host "`n   Fix the FAIL items above, then re-run: setup_target_pc.ps1 -CheckOnly" -ForegroundColor Red
}
exit $(if ($script:fail -gt 0) { 1 } else { 0 })
