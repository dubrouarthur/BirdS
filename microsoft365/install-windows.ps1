#requires -Version 5.1
<#
.SYNOPSIS
    Pilote local Bird pour Word, Excel et PowerPoint sur Windows.
.DESCRIPTION
    Sans argument, choisissez dans le menu. -Mode Diagnose vérifie le poste hors ligne.
    -Mode Install enregistre le manifeste pour ce compte. -Mode Uninstall le retire.
    Utilisez un compte Windows courant. Respectez les règles de votre organisation.
    Le chargement local reprend la méthode XML hors Outlook de Microsoft OfficeDev,
    office-addin-dev-settings 4.0.1, dev-settings-windows.js, registerAddIn.
#>
[CmdletBinding()]
param([ValidateSet('Menu', 'Install', 'Diagnose', 'Uninstall')][string]$Mode = 'Menu')

$BirdId = '0264b839-7b44-42ac-b713-61cc3600fe69'
$BirdKey = 'SOFTWARE\Microsoft\Office\16.0\Wef\Developer'
$BirdUrl = 'https://www.askbird.io/microsoft365/manifest.xml'
# Pin the complete public XML, including permissions and every localized resource.
# Review changes to birds.web.ms365._manifest before updating both installers.
$BirdSha = '8a9f35c99a57ad6a875bc5e0157a0f7589ee0041e396683982b04a9cd20807bf'
$BirdFile = 'bird-microsoft365.xml'

function Get-BirdHome {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
        throw 'Ce pilote nécessite Windows et les applications de bureau Microsoft 365.'
    }
    $homeDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
    if ($homeDir -notmatch '^[A-Za-z]:\\' -or $homeDir -ne $env:LOCALAPPDATA) {
        throw 'Le dossier local du compte est indisponible ou redirigé.'
    }
    return $homeDir
}

function Assert-BirdUser {
    $user = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if ($user.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Rouvrez ce programme normalement, sans élévation de privilèges.'
    }
}

function Get-BirdPath {
    $path = Get-BirdHome
    foreach ($part in @('', 'Bird', 'Microsoft365', $BirdFile)) {
        if ($part) { $path = [IO.Path]::Combine($path, $part) }
        if (Test-Path -LiteralPath $path) {
            $item = Get-Item -LiteralPath $path -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
                ($item.PSIsContainer -eq ($part -eq $BirdFile))) {
                throw 'Un lien ou un fichier inattendu occupe le dossier du pilote. Opération annulée.'
            }
        }
    }
    return $path
}

function Get-BirdRegistration {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($BirdKey)
    if ($null -eq $key) { return }
    try {
        if ($null -ne $key.GetValue($BirdId, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)) {
            if ($key.GetValueKind($BirdId) -ne [Microsoft.Win32.RegistryValueKind]::String) {
                throw 'Une autre inscription utilise cet identifiant. Aucune modification.'
            }
            return $key.GetValue($BirdId)
        }
    } finally { $key.Dispose() }
}

function Set-BirdRegistration([string]$Path) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($BirdKey)
    try {
        if ($null -ne $key.GetValue($BirdId, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)) { throw 'Inscription modifiée. Relancez le diagnostic.' }
        $key.SetValue($BirdId, $Path, [Microsoft.Win32.RegistryValueKind]::String)
    } finally { $key.Dispose() }
}

function Remove-BirdRegistration([string]$Path) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($BirdKey, $true)
    try {
        if ((Get-BirdRegistration) -ne $Path) { throw 'Inscription modifiée. Relancez le diagnostic.' }
        $key.DeleteValue($BirdId)
    } finally { if ($key) { $key.Dispose() } }
}

function Receive-BirdManifest {
    # A bounded HTTPS response from one fixed endpoint. Never execute a download.
    $request = [Net.HttpWebRequest]::Create($BirdUrl)
    $request.AllowAutoRedirect = $false
    $request.Timeout = $request.ReadWriteTimeout = 15000
    $response = $request.GetResponse()
    try {
        if ([int]$response.StatusCode -ne 200 -or $response.ResponseUri.AbsoluteUri -cne $BirdUrl -or
            $response.ContentLength -gt 65536) { throw 'Réponse inattendue du serveur Bird.' }
        $stream = $response.GetResponseStream()
        $buffer = [byte[]]::new(65537)
        $n = 0
        while (($read = $stream.Read($buffer, $n, $buffer.Length - $n)) -gt 0) {
            $n += $read
            if ($n -gt 65536) { throw 'Manifeste trop volumineux.' }
        }
        if (!$n) { throw 'Manifeste vide.' }
        return ,([byte[]]$buffer[0..($n - 1)])
    } finally { $response.Dispose() }
}

function Assert-BirdManifest([byte[]]$Data) {
    if (!$Data -or $Data.Length -gt 65536) { throw 'Taille du manifeste invalide.' }
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $actual = [BitConverter]::ToString($sha.ComputeHash($Data)).Replace('-', '') }
    finally { $sha.Dispose() }
    if ($actual -ne $BirdSha) {
        throw 'Ce manifeste diffère de la version vérifiée. Récupérez le pilote à jour sur www.askbird.io.'
    }
    # Only the byte-for-byte reviewed manifest is parsed. The registration
    # value must have exactly the public add-in ID, never the localhost pilot ID.
    $xml = [Xml.XmlDocument]::new()
    $xml.XmlResolver = $null
    $xml.LoadXml([Text.Encoding]::UTF8.GetString($Data))
    if ($xml.DocumentElement.Id -cne $BirdId) { throw 'Identifiant du complément incorrect.' }
}

function Invoke-BirdSetup([string]$Action) {
    $ErrorActionPreference = 'Stop'
    $path = Get-BirdPath
    $registration = Get-BirdRegistration
    if ($null -ne $registration -and $registration -ne $path) {
        throw 'Une autre installation occupe cet identifiant. Elle reste intacte.'
    }
    $exists = [IO.File]::Exists($path)
    if ($exists) {
        if ((Get-Item -LiteralPath $path).Length -gt 65536) { throw 'Fichier local inattendu.' }
        Assert-BirdManifest ([IO.File]::ReadAllBytes($path))
    }
    if ($Action -eq 'Diagnose') {
        if ($exists -and $registration) { Write-Host 'Bird est enregistré pour ce compte. Manifeste local vérifié.' }
        elseif ($exists -or $registration) { Write-Host 'Installation incomplète. Choisissez Installer pour la réparer.' }
        else { Write-Host 'Bird est absent de ce compte Windows.' }
        Write-Host 'Ce contrôle local ne vérifie ni la licence ni les règles de votre organisation.'
        return
    }
    Assert-BirdUser
    if ($Action -eq 'Uninstall') {
        if ($registration) { Remove-BirdRegistration $path }
        if ($exists -and (Get-BirdPath) -eq $path) { [IO.File]::Delete($path) }
        Write-Host 'Pilote retiré. Fermez puis rouvrez vos applications Office.'
        return
    }
    if ($Action -ne 'Install') { throw 'Action inconnue.' }
    if (!$exists) {
        $data = Receive-BirdManifest
        Assert-BirdManifest $data
        $dir = [IO.Path]::GetDirectoryName($path)
        [void][IO.Directory]::CreateDirectory($dir)
        if ((Get-BirdPath) -ne $path) { throw 'Le dossier de destination a changé.' }
        $temp = [IO.Path]::Combine($dir, [IO.Path]::GetRandomFileName())
        $out = [IO.File]::Open($temp, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try {
            try { $out.Write($data, 0, $data.Length) } finally { $out.Dispose() }
            [IO.File]::Move($temp, $path)
        } finally { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } }
    }
    if ((Get-BirdPath) -ne $path) { throw 'Le chemin a changé.' }
    Assert-BirdManifest ([IO.File]::ReadAllBytes($path))
    if (!$registration) { Set-BirdRegistration $path }
    if ((Get-BirdRegistration) -ne $path) { throw 'Inscription non confirmée. Relancez le diagnostic.' }
    Write-Host 'Bird est enregistré pour ce compte. Fermez puis rouvrez Word, Excel ou PowerPoint.'
    Write-Host 'Cherchez Bird dans Accueil ou Mes compléments. Pour mettre à jour le manifeste, désinstallez puis réinstallez.'
}

if ($MyInvocation.InvocationName -ne '.') {
    $interactive = $Mode -eq 'Menu'
    $result = 0
    try {
        Write-Host 'Bird pour Microsoft 365 | Pilote local pour ce compte Windows'
        Write-Host 'Le complément peut lire et modifier le document ouvert. Le volet est hébergé sur www.askbird.io.'
        if ($interactive) {
            Write-Host '1  Installer ou réparer'
            Write-Host '2  Vérifier cette installation'
            Write-Host '3  Désinstaller'
            Write-Host '0  Quitter'
            $choice = Read-Host 'Votre choix'
            $selected = @{ '1' = 'Install'; '2' = 'Diagnose'; '3' = 'Uninstall' }[$choice]
            if (!$selected) { return }
            $Mode = $selected
        }
        Invoke-BirdSetup $Mode
    } catch {
        Write-Host ('Opération interrompue. ' + $_.Exception.Message) -ForegroundColor Red
        $result = 1
    }
    if ($interactive -and !$result) { [void](Read-Host 'Entrée pour fermer') }
    exit $result
}
