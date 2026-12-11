[CmdletBinding()]
param([string]$PreviousVersion = '1.0.4')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$version = (Get-Content -LiteralPath (Join-Path $root 'package.json') -Raw | ConvertFrom-Json).version
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Dieser Installationstest ist nur für eine isolierte GitHub-Actions-Windows-VM vorgesehen.' }
if ([version]$version -le [version]$PreviousVersion) { throw 'Test benötigt eine neuere Installerversion.' }
$testRoot = Join-Path $env:RUNNER_TEMP ('winwhisper-upgrade-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testRoot | Out-Null
$oldDir = Join-Path $testRoot 'WinWhisper Studio Alt'
$newDir = Join-Path $testRoot 'WinWhisper Studio Neu'
$oldName = "WinWhisper-Studio-$PreviousVersion-Setup-x64.exe"
$oldSetup = Join-Path $testRoot $oldName
$newSetup = Join-Path $root "dist\WinWhisper-Studio-$version-Setup-x64.exe"
if (-not (Test-Path -LiteralPath $newSetup -PathType Leaf)) { throw 'Neues Setup fehlt.' }
$base = "https://github.com/derdigitalaffine/winwhisper/releases/download/v$PreviousVersion"
Invoke-WebRequest -Uri "$base/$oldName" -OutFile $oldSetup
Invoke-WebRequest -Uri "$base/$oldName.sha256" -OutFile "$oldSetup.sha256"
$expected = (Get-Content -LiteralPath "$oldSetup.sha256" -Raw).Trim().Split(' ')[0]
if ($expected -notmatch '^[a-fA-F0-9]{64}$' -or (Get-FileHash -LiteralPath $oldSetup -Algorithm SHA256).Hash -ne $expected) { throw 'Prüfsumme der veröffentlichten Altversion falsch.' }

function Invoke-Setup([string]$File, [string]$Directory, [bool]$ExpectSuccess = $true, [string]$Scope = '/currentuser') {
    # /D must be the last argument and unquoted, even when the path has spaces.
    $process = Start-Process -FilePath $File -ArgumentList "/S $Scope /D=$Directory" -Wait -PassThru
    if (($process.ExitCode -eq 0) -ne $ExpectSuccess) { throw "Unerwarteter Setup-Exitcode: $($process.ExitCode)" }
}

function Get-WinWhisperRegistration {
    # electron-builder records a versioned DisplayName by default; the
    # DisplayVersion property remains the independent version assertion.
    $name = '^WinWhisper Studio(?: \d+\.\d+\.\d+(?:\.\d+)?)?(?: \([^()]+\))?
}

function Assert-Installation([string]$Directory, [string]$ExpectedVersion) {
    $exe = Join-Path $Directory 'WinWhisper Studio.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Programmdatei fehlt: $exe" }
    $entries = @(Get-WinWhisperRegistration)
    if ($entries.Count -ne 1 -or $entries[0].DisplayVersion -ne $ExpectedVersion -or
        $entries[0].PSPath -notlike '*HKEY_CURRENT_USER\*') {
        $found = ($entries | ForEach-Object { "$($_.DisplayName) [$($_.DisplayVersion)] $($_.PSPath)" }) -join '; '
        throw "Erwartet genau eine Benutzer-Registrierung für $ExpectedVersion. Gefunden: $($entries.Count) ($found)"
    }
    return $entries[0]
}

if (@(Get-WinWhisperRegistration).Count -ne 0) { throw 'Test-VM enthält bereits WinWhisper.' }
Invoke-Setup $oldSetup $oldDir
$oldEntry = Assert-Installation $oldDir $PreviousVersion

# Simulate real user-owned project/model/settings data outside the install folder.
$userData = Join-Path $env:APPDATA 'WinWhisper Studio'
$sentinels = @{}
foreach ($relative in @('workspace\projects\upgrade-test.json','workspace\recordings\upgrade-test.wav','workspace\models\upgrade-test.bin','remote-profiles.json')) {
    $file = Join-Path $userData $relative
    if (Test-Path -LiteralPath $file) { throw "Unerwartete vorhandene Testdatei: $file" }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $file) | Out-Null
    [IO.File]::WriteAllText($file, "preserve-" + [guid]::NewGuid().ToString())
    $sentinels[$file] = (Get-FileHash -LiteralPath $file).Hash
}
function Assert-UserData {
    foreach ($file in $sentinels.Keys) {
        if (-not (Test-Path -LiteralPath $file) -or (Get-FileHash -LiteralPath $file).Hash -ne $sentinels[$file]) { throw "Benutzerdaten verändert: $file" }
    }
}

# Changing scope is blocked rather than leaving a second installation.
Invoke-Setup $newSetup $newDir $false '/allusers'
$null = Assert-Installation $oldDir $PreviousVersion
Assert-UserData

# A broken registration must not overwrite an existing installation.
$oldUninstaller = Join-Path $oldDir 'Uninstall WinWhisper Studio.exe'
if (-not (Test-Path -LiteralPath $oldUninstaller)) { throw 'Alt-Uninstaller fehlt.' }
Rename-Item -LiteralPath $oldUninstaller -NewName 'uninstaller-test-disabled.exe'
try {
    Invoke-Setup $newSetup $oldDir $false
    $null = Assert-Installation $oldDir $PreviousVersion
    Assert-UserData
} finally {
    Rename-Item -LiteralPath (Join-Path $oldDir 'uninstaller-test-disabled.exe') -NewName 'Uninstall WinWhisper Studio.exe'
}

# A real upgrade in the existing location.
$obsolete = Join-Path $oldDir 'obsolete-version-marker.txt'
[IO.File]::WriteAllText($obsolete, 'old program file')
Invoke-Setup $newSetup $oldDir
$newEntry = Assert-Installation $oldDir $version
if (Test-Path -LiteralPath $obsolete) { throw 'Alte Programmdatei wurde nicht entfernt.' }
Assert-UserData

# Reinstall the same version to a different directory; old executable and
# registration must not remain as a second installation.
Invoke-Setup $newSetup $newDir
$newEntry = Assert-Installation $newDir $version
if (Test-Path -LiteralPath (Join-Path $oldDir 'WinWhisper Studio.exe')) { throw 'Alte Programmversion ist weiterhin vorhanden.' }
Assert-UserData

# Exercise downgrade protection without running an older, unguarded installer.
$registryPath = $newEntry.PSPath
Set-ItemProperty -LiteralPath $registryPath -Name DisplayVersion -Value '99.0.0'
try {
    Invoke-Setup $newSetup $newDir $false
    $null = Assert-Installation $newDir '99.0.0'
    Assert-UserData
} finally {
    Set-ItemProperty -LiteralPath $registryPath -Name DisplayVersion -Value $version
}
Write-Output "Upgrade $PreviousVersion -> $version, Reparatursperre, Pfadwechsel und Benutzerdaten-Erhalt erfolgreich."

    foreach ($path in @(
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall',
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall',
        'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'
    )) {
        # A freshly provisioned profile may not have this parent key.
        if (Test-Path -LiteralPath $path -PathType Container) {
            Get-ChildItem -LiteralPath $path |
                ForEach-Object { Get-ItemProperty -LiteralPath $_.PSPath } |
                Where-Object { $_.DisplayName -match $name }
        }
    }
}

function Assert-Installation([string]$Directory, [string]$ExpectedVersion) {
    $exe = Join-Path $Directory 'WinWhisper Studio.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Programmdatei fehlt: $exe" }
    $entries = @(Get-WinWhisperRegistration)
    if ($entries.Count -ne 1 -or $entries[0].DisplayVersion -ne $ExpectedVersion) {
        throw "Erwartet genau eine Registrierung für $ExpectedVersion."
    }
    return $entries[0]
}

if (@(Get-WinWhisperRegistration).Count -ne 0) { throw 'Test-VM enthält bereits WinWhisper.' }
Invoke-Setup $oldSetup $oldDir
$oldEntry = Assert-Installation $oldDir $PreviousVersion

# Simulate real user-owned project/model/settings data outside the install folder.
$userData = Join-Path $env:APPDATA 'WinWhisper Studio'
$sentinels = @{}
foreach ($relative in @('workspace\projects\upgrade-test.json','workspace\recordings\upgrade-test.wav','workspace\models\upgrade-test.bin','remote-profiles.json')) {
    $file = Join-Path $userData $relative
    if (Test-Path -LiteralPath $file) { throw "Unerwartete vorhandene Testdatei: $file" }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $file) | Out-Null
    [IO.File]::WriteAllText($file, "preserve-" + [guid]::NewGuid().ToString())
    $sentinels[$file] = (Get-FileHash -LiteralPath $file).Hash
}
function Assert-UserData {
    foreach ($file in $sentinels.Keys) {
        if (-not (Test-Path -LiteralPath $file) -or (Get-FileHash -LiteralPath $file).Hash -ne $sentinels[$file]) { throw "Benutzerdaten verändert: $file" }
    }
}

# Changing scope is blocked rather than leaving a second installation.
Invoke-Setup $newSetup $newDir $false '/allusers'
$null = Assert-Installation $oldDir $PreviousVersion
Assert-UserData

# A broken registration must not overwrite an existing installation.
$oldUninstaller = Join-Path $oldDir 'Uninstall WinWhisper Studio.exe'
if (-not (Test-Path -LiteralPath $oldUninstaller)) { throw 'Alt-Uninstaller fehlt.' }
Rename-Item -LiteralPath $oldUninstaller -NewName 'uninstaller-test-disabled.exe'
try {
    Invoke-Setup $newSetup $oldDir $false
    $null = Assert-Installation $oldDir $PreviousVersion
    Assert-UserData
} finally {
    Rename-Item -LiteralPath (Join-Path $oldDir 'uninstaller-test-disabled.exe') -NewName 'Uninstall WinWhisper Studio.exe'
}

# A real upgrade in the existing location.
$obsolete = Join-Path $oldDir 'obsolete-version-marker.txt'
[IO.File]::WriteAllText($obsolete, 'old program file')
Invoke-Setup $newSetup $oldDir
$newEntry = Assert-Installation $oldDir $version
if (Test-Path -LiteralPath $obsolete) { throw 'Alte Programmdatei wurde nicht entfernt.' }
Assert-UserData

# Reinstall the same version to a different directory; old executable and
# registration must not remain as a second installation.
Invoke-Setup $newSetup $newDir
$newEntry = Assert-Installation $newDir $version
if (Test-Path -LiteralPath (Join-Path $oldDir 'WinWhisper Studio.exe')) { throw 'Alte Programmversion ist weiterhin vorhanden.' }
Assert-UserData

# Exercise downgrade protection without running an older, unguarded installer.
$registryPath = $newEntry.PSPath
Set-ItemProperty -LiteralPath $registryPath -Name DisplayVersion -Value '99.0.0'
try {
    Invoke-Setup $newSetup $newDir $false
    $null = Assert-Installation $newDir '99.0.0'
    Assert-UserData
} finally {
    Set-ItemProperty -LiteralPath $registryPath -Name DisplayVersion -Value $version
}
Write-Output "Upgrade $PreviousVersion -> $version, Reparatursperre, Pfadwechsel und Benutzerdaten-Erhalt erfolgreich."
