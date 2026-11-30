# Bird en local sur Windows, en une commande (PowerShell) :
#   irm https://www.askbird.io/install.ps1 | iex
#
# Deux chemins, choisis automatiquement :
#   1. WSL présent (recommandé, carte NVIDIA) : le script Linux de Bird tourne dans WSL. Il installe vLLM, sert le modèle
#      et démarre Bird. Windows ouvre ensuite http://127.0.0.1:8765, car WSL partage ses ports locaux avec Windows.
#   2. Pas de WSL, mais un serveur compatible OpenAI tourne déjà sous Windows (BIRD_VLLM_URL, ou LM Studio / Ollama /
#      vLLM détectés sur 127.0.0.1) : Bird s'installe sous Windows (Python 3.10+, git) et se branche dessus.
#   Sinon : le script explique en deux lignes comment activer WSL (wsl --install, un redémarrage).
# Rien n'est envoyé ailleurs : le modèle, vos messages et les outils restent sur votre machine.
#
# Réglages facultatifs (variables d'environnement) :
#   $env:HF_TOKEN       jeton Hugging Face (modèle privé)
#   $env:BIRD_VLLM_URL  un serveur compatible OpenAI déjà lancé, par exemple http://127.0.0.1:1234/v1
#   $env:BIRD_PORT      port de Bird (défaut 8765)
#   $env:BIRD_NO_WSL=1  ne pas utiliser WSL
#   $env:BIRD_SEARXNG_URL  votre instance SearXNG (recherche web complète) ; $env:BIRD_BRAVE_API_KEY  une clé Brave Search
# Ensuite (PowerShell) : ~\.bird\bird.cmd start | stop | status | logs | open | monitor, ou les raccourcis « Démarrer
# Bird » (la fenêtre reste : c'est le moniteur) et « Arrêter Bird » du Bureau et du menu Démarrer

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Site = 'https://www.askbird.io'
$Port = if ($env:BIRD_PORT) { [int]$env:BIRD_PORT } else { 8765 }
$BirdHome = Join-Path $HOME '.bird'
$Repo = if ($env:BIRD_REPO) { $env:BIRD_REPO } else { 'https://github.com/dubrouarthur/BirdS.git' }
$Ref = if ($env:BIRD_REF) { $env:BIRD_REF } else { 'ccr-f7b26c02-9v78gg' }
$Url = "http://127.0.0.1:$Port/"
$WebLink = if ($Port -eq 8765) { "$Site/#bird-local=$Port" } else { $Url }  # le chat web n'atteint que le port par défaut

function Say($m) { Write-Host "› $m" -ForegroundColor Cyan }
function Ok($m) { Write-Host "✓ $m" -ForegroundColor Green }
# an error stops the install with one red line (caught at the end), never a PowerShell stack trace
function Fail($m) { throw $m }

function Test-Http($u) {
  try { Invoke-RestMethod -Uri $u -TimeoutSec 3 -UseBasicParsing | Out-Null; return $true } catch { return $false }
}

function Wait-Bird {
  for ($i = 0; $i -lt 900; $i++) {
    if (Test-Http "$($Url)api/health") { return $true }
    Start-Sleep -Seconds 2
  }
  return $false
}

# l'oiseau (here-string entre apostrophes : aucun caractère interprété)
$BirdArt = @'
       ▀█▄▄                    ▄
        ▀████▄▄              ▄██
         ▀██████▄           ████
          ████████▄        █████
           █████████▄     ██████
           ▀█████████▄    █████
            ██████████▄  ██████
             ██████████▄▄███████▄▄▄▄
              ███████████████████▀
               ▀███████████████▀
              ▄▄█████████████▀
          ▄▄████████████▀▀▀
     ▄▄▄█████████▀▀▀▀
   ▀▀▀▀▀▀▀▀▀
'@
Write-Host ""
Write-Host $BirdArt -ForegroundColor Blue
Write-Host ""
Write-Host "   Bird  " -NoNewline
Write-Host "·  conçu en France" -ForegroundColor DarkGray
Write-Host "   Des petits modèles pour de vrais usages." -ForegroundColor DarkGray
Write-Host ""

# WSL gets part of Windows' memory (half by default). Give it more in %UserProfile%\.wslconfig, [wsl2] section only;
# the previous file is kept as .wslconfig.bak-bird
function Set-WslMemory($gb) {
  $path = Join-Path $HOME '.wslconfig'
  $lines = @()
  if (Test-Path $path) { $lines = @(Get-Content $path); Copy-Item $path "$path.bak-bird" -Force }
  $out = New-Object System.Collections.Generic.List[string]
  $section = ''
  $done = $false
  foreach ($l in $lines) {
    if ($l -match '^\s*\[(.+)\]\s*$') {
      $section = $Matches[1].Trim().ToLower()
      $out.Add($l)
      if ($section -eq 'wsl2' -and -not $done) { $out.Add("memory=${gb}GB"); $done = $true }
      continue
    }
    if ($section -eq 'wsl2' -and $l -match '^\s*memory\s*=') { continue }
    $out.Add($l)
  }
  if (-not $done) {
    if ($out.Count -gt 0) { $out.Add('') }
    $out.Add('[wsl2]')
    $out.Add("memory=${gb}GB")
  }
  Set-Content -Path $path -Value $out -Encoding ASCII
}

# Set-WslConfigValue : une clé d'une section de %UserProfile%\.wslconfig ; le reste du fichier n'est pas touché
function Set-WslConfigValue($section, $key, $value) {
  $path = Join-Path $HOME '.wslconfig'
  $lines = @()
  if (Test-Path $path) { $lines = @(Get-Content $path) }
  $out = New-Object System.Collections.Generic.List[string]
  $current = ''
  $done = $false
  foreach ($l in $lines) {
    if ($l -match '^\s*\[(.+)\]\s*$') {
      $current = $Matches[1].Trim().ToLower()
      $out.Add($l)
      if ($current -eq $section -and -not $done) { $out.Add("$key=$value"); $done = $true }
      continue
    }
    if ($current -eq $section -and $l -match ('^\s*' + [regex]::Escape($key) + '\s*=')) { continue }
    $out.Add($l)
  }
  if (-not $done) {
    if ($out.Count -gt 0) { $out.Add('') }
    $out.Add("[$section]")
    $out.Add("$key=$value")
  }
  Set-Content -Path $path -Value $out -Encoding ASCII
}

# WSL shuts an idle distribution down ([general] instanceIdleTimeout, 15 s by default), then its virtual machine
# ([wsl2] vmIdleTimeout, 60 s): closing the last WSL window can take Bird and its model with it. Bird keeps one WSL
# session open while it runs (bird.ps1, Start-KeepAlive), so nothing has to change. This offer removes the automatic
# stop for good; it is asked, never done silently, and the previous file is kept as .wslconfig.bak-bird-veille
function Test-WslKeepAwake {
  $path = Join-Path $HOME '.wslconfig'
  if (-not (Test-Path $path)) { return $false }
  return [bool](@(Get-Content $path) -match '^\s*instanceIdleTimeout\s*=\s*-1\s*$')
}
function Request-WslKeepAwake {
  if ($env:CI -or $env:BIRD_NO_PROMPT -or -not [Environment]::UserInteractive) { return }
  try { if ([Console]::IsInputRedirected) { return } } catch { return }
  if (Test-WslKeepAwake) { return }
  Write-Host ""
  Write-Host "WSL arrête Linux quand il le juge inactif, peu après la fermeture de sa dernière fenêtre : Bird peut s'arrêter avec lui." -ForegroundColor Yellow
  Write-Host "Bird garde donc une session WSL ouverte tant qu'il tourne : rien à régler. Vous pouvez aussi retirer cet arrêt"
  Write-Host "automatique dans $HOME\.wslconfig : [general] instanceIdleTimeout=-1 et [wsl2] vmIdleTimeout=-1 (WSL garde alors sa mémoire)."
  $answer = Read-Host "Modifier .wslconfig ? L'ancien fichier est gardé ; pris en compte au prochain démarrage de WSL. [o/N]"
  if ($answer -notmatch '^\s*(o|oui|y|yes)\s*$') { return }
  $path = Join-Path $HOME '.wslconfig'
  if (Test-Path $path) { Copy-Item $path "$path.bak-bird-veille" -Force }
  Set-WslConfigValue 'general' 'instanceIdleTimeout' '-1'
  Set-WslConfigValue 'wsl2' 'vmIdleTimeout' '-1'
  Ok "WSL ne s'arrêtera plus tout seul (réglage : $path ; pour revenir en arrière, retirez ces deux lignes)."
}

# ---- la commande « bird » de Windows : bird.ps1 (start | stop | status | logs | open), bird.cmd pour la lancer
# sans dépendre de la stratégie d'exécution de PowerShell, et les raccourcis du Bureau et du menu Démarrer
$BirdCli = @'
# bird — Bird local sous Windows. Généré par install.ps1.
#   ~\.bird\bird.cmd start    relance le modèle et Bird avec les réglages mémorisés (sans réinstaller)
#   ~\.bird\bird.cmd stop     arrête Bird et le modèle, et libère la carte graphique
#   ~\.bird\bird.cmd status   ce qui tourne ;  logs : les journaux ;  open : ouvre le chat
#   ~\.bird\bird.cmd monitor  le moniteur : la fenêtre reste, [Q] quitte et arrête, [D] détache ;  quit : comme stop
param([string]$Command = 'help', [switch]$Pause, [switch]$Json, [Parameter(ValueFromRemainingArguments = $true)]$Rest)
$ErrorActionPreference = 'Continue'
$WantJson = $Json -or (@($Rest) -contains '--json')
try { $Host.UI.RawUI.WindowTitle = 'Bird' } catch { }
$Mode = '__MODE__'
$Port = __PORT__
$WebLink = '__WEBLINK__'
$Base = '__BASE__'
$BirdHome = $PSScriptRoot
$Url = "http://127.0.0.1:$Port/"
$Logs = Join-Path $BirdHome 'logs'

function Say($m) { Write-Host "› $m" -ForegroundColor Cyan }
function Ok($m) { Write-Host "✓ $m" -ForegroundColor Green }
function Bad($m) { Write-Host "✗ $m" -ForegroundColor Red }
function Test-Http($u) {
  try { Invoke-RestMethod -Uri $u -TimeoutSec 3 -UseBasicParsing | Out-Null; return $true } catch { return $false }
}
# the Linux side, in WSL (the same « bird » command), told it runs for Windows
# (called as a statement, never captured: WSL keeps the console, its colours and « logs » that follow)
function Invoke-Wsl([string]$sub) {
  $env:BIRD_NO_BROWSER = '1'
  $env:WSLENV = (@($env:WSLENV) + 'BIRD_NO_BROWSER/u' | Where-Object { $_ }) -join ':'
  & wsl.exe -e sh -c "sh ~/.bird/bird $sub"
  $script:rc = $LASTEXITCODE
}
function Wait-Up {
  for ($i = 0; $i -lt 60; $i++) { if (Test-Http "$($Url)api/health") { return $true }; Start-Sleep -Seconds 2 }
  return $false
}
function Stop-Native {
  $p = Get-Content (Join-Path $BirdHome 'bird.pid') -ErrorAction SilentlyContinue
  $proc = if ($p) { Get-Process -Id ([int]$p) -ErrorAction SilentlyContinue } else { $null }
  Remove-Item (Join-Path $BirdHome 'bird.pid') -ErrorAction SilentlyContinue
  if (-not $proc -or $proc.ProcessName -notmatch 'python') { Ok 'Bird est déjà arrêté.'; return 0 }
  & taskkill.exe /T /F /PID $proc.Id 2>$null | Out-Null  # the process and its children
  for ($i = 0; $i -lt 10 -and (Test-Http "$($Url)api/health"); $i++) { Start-Sleep -Milliseconds 500 }
  if (Test-Http "$($Url)api/health") { Bad "Le port $Port répond encore : un autre programme l'occupe."; return 1 }
  Ok "Bird arrêté · port $Port libre"
  Say "Le serveur du modèle ($Base) n'est pas lancé par Bird : il continue."
  return 0
}
function Start-Native {
  $py = Join-Path $BirdHome 'venv\Scripts\python.exe'
  $app = Join-Path $BirdHome 'app'
  if (-not (Test-Path $py)) { Bad 'Installation introuvable : relancez la commande d''installation.'; return 1 }
  $proc = Start-Process -FilePath $py -WorkingDirectory $app -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $Logs 'bird.log') -RedirectStandardError (Join-Path $Logs 'bird.err.log') `
    -ArgumentList @('scripts\bird_local.py', '--vllm-url', $Base, '--port', "$Port", '--no-browser')
  Set-Content -Path (Join-Path $BirdHome 'bird.pid') -Value $proc.Id
  return 0
}

# ---- le moniteur : la fenêtre reste ouverte tant qu'on le souhaite
# a real console and a keyboard: never in CI, with BIRD_NO_PROMPT, or when input or output is redirected
function Test-Interactive {
  if ($env:CI -or $env:BIRD_NO_PROMPT -or -not [Environment]::UserInteractive) { return $false }
  try { return -not ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) } catch { return $false }
}
# the shortcut's window stays readable, then closes on a key or after the delay
function Wait-KeyOrDelay([int]$seconds) {
  if (-not (Test-Interactive)) { return }
  Write-Host ''
  Write-Host "Appuyez sur une touche pour fermer (fermeture automatique dans $seconds s)." -ForegroundColor DarkGray
  try {
    while ([Console]::KeyAvailable) { [void][Console]::ReadKey($true) }
    for ($t = 0; $t -lt $seconds * 10; $t++) {
      if ([Console]::KeyAvailable) { [void][Console]::ReadKey($true); return }
      Start-Sleep -Milliseconds 100
    }
  } catch { Start-Sleep -Seconds $seconds }
}
# WSL shuts an idle distribution down a few seconds after its last window closes (.wslconfig: instanceIdleTimeout,
# then vmIdleTimeout). One WSL session without a window stays open as long as Bird runs, then ends by itself
# (« bird keepalive » on the Linux side: one at a time, stopped by « bird stop »)
function Start-KeepAlive {
  if ($Mode -ne 'wsl') { return }
  try { Start-Process -FilePath 'wsl.exe' -WindowStyle Hidden -ArgumentList '-e sh -c "sh ~/.bird/bird keepalive"' | Out-Null } catch { }
}
function Write-Row([string]$text, $color) {
  $w = 79
  try { $w = [Math]::Max([Console]::WindowWidth - 1, 20) } catch { }
  if ($text.Length -gt $w) { $text = $text.Substring(0, $w) }
  if ($color) { Write-Host $text.PadRight($w) -ForegroundColor $color } else { Write-Host $text.PadRight($w) }
}
# Windows without WSL: the state, the addresses and the keys, redrawn in place. The card and the speed are not shown:
# the model server is yours (LM Studio, Ollama…), and nothing here reads them reliably
function Show-NativeMonitor {
  $ctrlC = $false
  try { $ctrlC = [Console]::TreatControlCAsInput; [Console]::TreatControlCAsInput = $true; [Console]::CursorVisible = $false } catch { }
  Clear-Host
  $note = ''
  try {
    while ($true) {
      $up = Test-Http "$($Url)api/health"
      try { [Console]::SetCursorPosition(0, 0) } catch { Clear-Host }
      Write-Row '  Bird · conçu en France' 'Blue'
      Write-Row ''
      if ($up) { Write-Row '  ● Bird prêt' 'Green' } else { Write-Row '  ○ Bird arrêté' 'DarkGray' }
      Write-Row ''
      Write-Row "  Ouvrir Bird   $WebLink"
      Write-Row "  En local      $Url"
      Write-Row "  Modèle        $Base (votre serveur : Bird ne l'arrête pas)"
      Write-Row ''
      Write-Row '  [O] Ouvrir Bird · [J] Journaux · [Q] Quitter et arrêter Bird · [D] Détacher (Bird continue)'
      Write-Row "  $note" 'DarkGray'
      $key = $null
      for ($t = 0; $t -lt 20 -and -not $key; $t++) {
        if ([Console]::KeyAvailable) { $key = [Console]::ReadKey($true) } else { Start-Sleep -Milliseconds 100 }
      }
      if (-not $key) { continue }
      $c = "$($key.KeyChar)".ToLower()
      $note = ''
      if ($c -eq 'q') { Clear-Host; $script:rc = Stop-Native; return }
      $isCtrlC = ($key.Key -eq [ConsoleKey]::C) -and (($key.Modifiers -band [ConsoleModifiers]::Control) -ne 0)
      if ($c -eq 'd' -or $isCtrlC -or $key.Key -eq [ConsoleKey]::Escape) { Clear-Host; return }
      if ($c -eq 'o') { Start-Process $WebLink; $note = "Bird s'ouvre dans votre navigateur." }
      if ($c -eq 'j') {
        Clear-Host
        Get-Content (Join-Path $Logs 'bird.log'), (Join-Path $Logs 'bird.err.log') -Tail 30 -ErrorAction SilentlyContinue
        Write-Host ''
        Write-Host 'Une touche pour revenir au moniteur.' -ForegroundColor DarkGray
        [void][Console]::ReadKey($true)
        Clear-Host
      }
    }
  } finally {
    try { [Console]::TreatControlCAsInput = $ctrlC; [Console]::CursorVisible = $true } catch { }
  }
}
# Show-Monitor: with WSL, the Linux « bird monitor » takes the window (card, speed, history, keys); without WSL, the
# small one above. rc 4: the Linux monitor is not installed (the caller keeps its simple end)
function Show-Monitor {
  Start-KeepAlive
  if (-not (Test-Interactive)) { return }
  if ($Mode -eq 'wsl') { Invoke-Wsl 'monitor' } else { Show-NativeMonitor }
  if ($script:rc -eq 4) { return }
  if (Test-Http "$($Url)api/health") {
    # detached: Bird goes on, and so does the WSL session that keeps it awake
    Start-KeepAlive
    if ($Mode -ne 'wsl') { Write-Host 'Bird continue de tourner. Y revenir : ~\.bird\bird.cmd monitor · arrêter : ~\.bird\bird.cmd stop' -ForegroundColor DarkGray }
  }
}

$rc = 0
switch -Regex ($Command) {
  '^(start|demarrer|démarrer)$' {
    if (Test-Http "$($Url)api/health") { Ok "Bird tourne déjà : $WebLink" }
    else {
      if ($Mode -eq 'wsl') { Invoke-Wsl 'start' } else { $rc = Start-Native }
      if ($rc -eq 0 -and (Wait-Up)) { Ok "Bird est prêt : $WebLink"; Start-Process $WebLink }
      elseif ($rc -eq 0) { Bad "Bird ne répond pas sur $Url. Journaux : ~\.bird\bird.cmd logs"; $rc = 1 }
    }
    # the window stays: the monitor. [Q] stops everything, then the window closes; a failure stays readable
    if ($rc -eq 0) {
      Show-Monitor
      if ($rc -eq 4) { $rc = 0; if ($Pause) { Wait-KeyOrDelay 30 } }
      elseif ($Pause -and -not (Test-Http "$($Url)api/health")) { Start-Sleep -Seconds 3 }  # [Q]: the stop summary, a moment
    } elseif ($Pause) { Wait-KeyOrDelay 60 }
  }
  '^(stop|arreter|arrêter|quit|quitter)$' {
    if ($Mode -eq 'wsl') { Invoke-Wsl 'stop' } else { $rc = Stop-Native }
    if ($Pause) { Wait-KeyOrDelay 15 }  # the summary (« Modèle arrêté · carte libérée ») stays readable
  }
  '^(status|etat|état)$' {
    if ($Mode -eq 'wsl') { if ($WantJson) { Invoke-Wsl 'status --json' } else { Invoke-Wsl 'status' } }
    elseif ($WantJson) {
      $up = Test-Http "$($Url)api/health"
      $state = if ($up) { 'ready' } else { 'stopped' }
      [ordered]@{ state = $state; bird = $up; url = $Url; link = $WebLink; base_url = $Base } | ConvertTo-Json -Compress
      if (-not $up) { $rc = 3 }
    }
    elseif (Test-Http "$($Url)api/health") { Ok "Bird en marche : $Url (modèle : $Base)" }
    else { Write-Host "○ Bird arrêté. Démarrer : ~\.bird\bird.cmd start"; $rc = 3 }
  }
  '^(monitor|moniteur)$' {
    if (Test-Interactive) { Show-Monitor }
    elseif ($Mode -eq 'wsl') { Start-KeepAlive; Invoke-Wsl 'status' }
    elseif (Test-Http "$($Url)api/health") { Ok "Bird en marche : $Url (modèle : $Base)" }
    else { Write-Host "○ Bird arrêté. Démarrer : ~\.bird\bird.cmd start"; $rc = 3 }
  }
  '^keepalive$' { Start-KeepAlive }
  '^(logs|journaux)$' {
    if ($Mode -eq 'wsl') { Invoke-Wsl 'logs' }
    else { Get-Content (Join-Path $Logs 'bird.log'), (Join-Path $Logs 'bird.err.log') -Tail 30 -Wait -ErrorAction SilentlyContinue }
  }
  '^(open|ouvrir)$' {
    if (Test-Http "$($Url)api/health") { Start-Process $WebLink; Ok "Bird s'ouvre : $WebLink" }
    else { Bad 'Bird est arrêté : ~\.bird\bird.cmd start'; $rc = 3 }
  }
  default {
    Write-Host 'Bird local · conçu en France' -ForegroundColor Blue
    Write-Host ''
    Write-Host '  ~\.bird\bird.cmd <commande>'
    Write-Host ''
    Write-Host '  start   démarre le modèle et Bird (réglages mémorisés, sans réinstaller)'
    Write-Host '  stop    arrête tout et libère la carte graphique (quit : pareil)'
    Write-Host '  monitor le moniteur : la fenêtre reste, [Q] quitte et arrête, [D] détache'
    Write-Host '  status  ce qui tourne (--json pour un script)'
    Write-Host '  logs    les journaux'
    Write-Host '  open    ouvre le chat, déjà relié à cette machine'
  }
}
exit $rc
'@

function Install-BirdCommand($mode, $base) {
  $cli = $BirdCli.Replace('__MODE__', $mode).Replace('__PORT__', "$Port").Replace('__WEBLINK__', $WebLink.Replace("'", "''")).Replace('__BASE__', "$base".Replace("'", "''"))
  # UTF-8 with BOM: Windows PowerShell 5.1 reads a BOM-less script in the ANSI code page (accents broken)
  [IO.File]::WriteAllText((Join-Path $BirdHome 'bird.ps1'), $cli, (New-Object System.Text.UTF8Encoding $true))
  $cmd = "@echo off`r`npowershell.exe -NoProfile -ExecutionPolicy Bypass -File `"%~dp0bird.ps1`" %*`r`n"
  [IO.File]::WriteAllText((Join-Path $BirdHome 'bird.cmd'), $cmd, (New-Object System.Text.UTF8Encoding $false))
  # l'ancienne commande reste valable
  Set-Content -Path (Join-Path $BirdHome 'stop.ps1') -Encoding UTF8 -Value '& "$PSScriptRoot\bird.ps1" stop'
}

# New-BirdShortcuts : « Démarrer Bird » et « Arrêter Bird » sur le Bureau et dans le menu Démarrer (dossier Bird), avec
# l'icône de Bird ; un échec ne bloque jamais l'installation (la commande reste là)
function New-BirdShortcuts {
  try {
    $icon = Join-Path $BirdHome 'bird.ico'
    try {
      # l'icône de Bird (PNG dans un conteneur ICO, lu par Windows depuis Vista)
      $png = (Invoke-WebRequest -Uri "$Site/static/brand/icon-192.png" -UseBasicParsing -TimeoutSec 10).Content
      $ico = New-Object System.IO.MemoryStream
      $w = New-Object System.IO.BinaryWriter $ico
      $w.Write([uint16]0); $w.Write([uint16]1); $w.Write([uint16]1)
      $w.Write([byte]192); $w.Write([byte]192); $w.Write([byte]0); $w.Write([byte]0)
      $w.Write([uint16]1); $w.Write([uint16]32); $w.Write([uint32]$png.Length); $w.Write([uint32]22)
      $w.Write([byte[]]$png); $w.Flush()
      [IO.File]::WriteAllBytes($icon, $ico.ToArray())
    } catch { $icon = "$env:SystemRoot\System32\shell32.dll,0" }
    if (Test-Path $icon) { $icon = "$icon,0" }
    $shell = New-Object -ComObject WScript.Shell
    $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Bird'
    New-Item -ItemType Directory -Force -Path $menu | Out-Null
    $places = @([Environment]::GetFolderPath('Desktop'), $menu) | Where-Object { $_ }
    $items = @(
      @{ Name = 'Démarrer Bird'; Verb = 'start'; Text = 'Démarre le modèle et Bird, sans réinstaller' },
      @{ Name = 'Arrêter Bird'; Verb = 'stop'; Text = 'Arrête le modèle et libère la carte graphique' }
    )
    foreach ($dir in $places) {
      foreach ($it in $items) {
        $lnk = $shell.CreateShortcut((Join-Path $dir "$($it.Name).lnk"))
        $lnk.TargetPath = $ps
        $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$BirdHome\bird.ps1`" $($it.Verb) -Pause"
        $lnk.WorkingDirectory = $BirdHome
        $lnk.Description = $it.Text
        $lnk.IconLocation = $icon
        $lnk.Save()
      }
    }
    Ok "Raccourcis « Démarrer Bird » et « Arrêter Bird » : Bureau et menu Démarrer"
  } catch {
    Write-Host "  Raccourcis non créés ($($_.Exception.Message)) : ~\.bird\bird.cmd start | stop" -ForegroundColor DarkGray
  }
}

# Show-BirdMonitor : la fin de l'installation. Une session WSL reste ouverte tant que Bird tourne (keepalive) ; dans
# une console interactive, le moniteur prend la fenêtre ([Q] quitte et arrête, [D] détache) ; s'il n'est pas installé
# (code 4), la petite invite d'une touche
function Show-BirdMonitor($mode) {
  $cli = Join-Path $BirdHome 'bird.cmd'
  $interactive = -not ($env:CI -or $env:BIRD_NO_PROMPT -or -not [Environment]::UserInteractive)
  if ($interactive) { try { $interactive = -not [Console]::IsInputRedirected } catch { $interactive = $false } }
  if (-not $interactive) { & $cli keepalive; return }
  & $cli monitor
  if ($LASTEXITCODE -eq 4) { Read-BirdKey $mode }
}

# Read-BirdKey : la petite invite de fin, une touche ; jamais dans une session non interactive (CI, entrée redirigée),
# et 30 s sans réponse : on sort, Bird continue
function Read-BirdKey($mode) {
  if ($env:CI -or $env:BIRD_NO_PROMPT -or -not [Environment]::UserInteractive) { return }
  try { if ([Console]::IsInputRedirected) { return } } catch { return }
  for ($round = 0; $round -lt 6; $round++) {
    Write-Host ''
    Write-Host '  [O] Ouvrir Bird  ·  [A] Arrêter  ·  [J] Journaux  ·  [Entrée] Quitter (Bird continue) ' -NoNewline
    $key = $null
    for ($t = 0; $t -lt 300 -and -not $key; $t++) {
      try { if ([Console]::KeyAvailable) { $key = [Console]::ReadKey($true) } else { Start-Sleep -Milliseconds 100 } } catch { return }
    }
    Write-Host ''
    $c = if ($key) { "$($key.KeyChar)".ToLower() } else { '' }
    if ($c -eq 'o') { Start-Process $WebLink; continue }
    if ($c -eq 'a') { & (Join-Path $BirdHome 'bird.cmd') stop; return }
    if ($c -eq 'j') {
      if ($mode -eq 'wsl') { & wsl.exe -e sh -c 'tail -n 15 ~/.bird/logs/vllm.log ~/.bird/logs/bird.log 2>/dev/null | cut -c1-200' }
      else { Get-Content (Join-Path $BirdHome 'logs\bird.log'), (Join-Path $BirdHome 'logs\bird.err.log') -Tail 15 -ErrorAction SilentlyContinue }
      continue
    }
    break
  }
  Write-Host "  Bird continue de tourner. Pour l'arrêter : ~\.bird\bird.cmd stop, ou le raccourci « Arrêter Bird »." -ForegroundColor DarkGray
}

function Install-Bird {
  New-Item -ItemType Directory -Force -Path $BirdHome | Out-Null

  # ---- 1. WSL : tout le côté Linux (vLLM ne tourne pas nativement sous Windows)
  $wsl = Get-Command wsl.exe -ErrorAction SilentlyContinue
  $hasDistro = $false
  if ($wsl -and -not $env:BIRD_NO_WSL) {
    # without a distribution, wsl -l -q prints nothing useful (and exits non-zero)
    $list = (& wsl.exe -l -q 2>$null) -join '' -replace "`0", ''
    $hasDistro = ($LASTEXITCODE -eq 0) -and ($list.Trim().Length -gt 0)
  }

  if ($hasDistro -and -not $env:BIRD_VLLM_URL) {
    # the Linux disk of WSL is a file on a Windows drive: vLLM (~10 Go) and the model (~8 Go) land there
    & wsl.exe -e sh -c 'test -x ~/.bird/vllm-venv/bin/vllm' 2>$null
    if ($LASTEXITCODE -ne 0) {
      $drive = (Get-Item $env:LOCALAPPDATA).PSDrive
      $freeGb = [math]::Floor($drive.Free / 1GB)
      if ($freeGb -lt 25) {
        Fail "Il faut environ 25 Go libres sur le disque $($drive.Name): pour vLLM et le modèle ; il en reste $freeGb. Libérez de la place (Paramètres → Système → Stockage), puis relancez la même commande."
      }
    }
    # the weights (~8.5 Go) go through WSL's memory on their way to the card: with too little, loading crawls or
    # Linux stops vLLM. Offer to give WSL more, with the user's yes (WSL restarts)
    Request-WslKeepAwake
    $wslMb = 0
    $raw = ((& wsl.exe -e awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo 2>$null) -join '').Trim()
    [void][int]::TryParse($raw, [ref]$wslMb)
    $winGb = [math]::Floor((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
    $wantGb = [math]::Min(12, $winGb - 4)
    if ($wslMb -gt 0 -and $wslMb -lt 10000 -and $wantGb -gt [math]::Floor($wslMb / 1024) + 1) {
      Write-Host ""
      Write-Host "WSL n'a que $([math]::Round($wslMb / 1024)) Go de mémoire vive (sur $winGb Go) : le chargement du modèle sera lent, voire interrompu." -ForegroundColor Yellow
      $answer = Read-Host "Donner $wantGb Go à WSL ? WSL redémarre : ses fenêtres ouvertes se ferment. [O/n]"
      if ($answer -notmatch '^\s*(n|non|no)\s*$') {
        Set-WslMemory $wantGb
        & wsl.exe --shutdown
        Ok "WSL dispose maintenant de $wantGb Go (réglage : $HOME\.wslconfig)."
      }
    } elseif ($wslMb -gt 0 -and $wslMb -lt 10000) {
      Write-Host "Cette machine a $winGb Go de mémoire vive : fermez les applications gourmandes pendant le chargement du modèle." -ForegroundColor Yellow
    }
    Say "WSL détecté : installation de Bird et du modèle dans WSL (quelques minutes la première fois)…"
    # settings reach WSL through WSLENV (never on a command line, never written to a file: HF_TOKEN stays private)
    $env:BIRD_NO_BROWSER = '1'
    $env:BIRD_PORT = "$Port"
    $share = @('BIRD_NO_BROWSER/u', 'BIRD_PORT/u', 'HF_TOKEN/u', 'BIRD_MODEL/u', 'BIRD_REPO/u', 'BIRD_REF/u', 'BIRD_SEARXNG_URL/u', 'BIRD_BRAVE_API_KEY/u')
    $env:WSLENV = (@($env:WSLENV) + $share | Where-Object { $_ }) -join ':'
    & wsl.exe -e sh -c "curl -fsSL $Site/install.sh | sh"
    if ($LASTEXITCODE -ne 0) { Fail "L'installation dans WSL a échoué : voir ~/.bird/logs dans WSL." }
    if (-not (Wait-Bird)) { Fail "Bird ne répond pas sur $Url (WSL doit partager localhost : réglage par défaut de WSL 2)." }
    Install-BirdCommand 'wsl' "http://127.0.0.1:8000/v1"
    New-BirdShortcuts
    Ok "Bird tourne sur votre machine. Le chat s'ouvre, déjà relié à elle : $WebLink"
    Start-Process $WebLink  # le chat web, déjà relié à votre machine
    Show-BirdMonitor 'wsl'
    return
  }

  # ---- 2. Sous Windows : un serveur compatible OpenAI déjà lancé
  $candidates = @()
  if ($env:BIRD_VLLM_URL) { $candidates += $env:BIRD_VLLM_URL.TrimEnd('/') }
  $candidates += 'http://127.0.0.1:8000/v1', 'http://127.0.0.1:1234/v1', 'http://127.0.0.1:11434/v1'
  $base = $null
  foreach ($c in $candidates) { if (Test-Http "$c/models") { $base = $c; break } }
  if (-not $base) {
    Write-Host ""
    Write-Host "Aucun serveur de modèle trouvé sur cette machine." -ForegroundColor Yellow
    Write-Host "  • Recommandé (carte NVIDIA) : activez WSL, puis relancez cette commande :"
    Write-Host "      wsl --install      (PowerShell administrateur, puis redémarrage)"
    Write-Host "  • Ou lancez un serveur compatible OpenAI (LM Studio, Ollama, vLLM…) et indiquez son adresse :"
    Write-Host "      `$env:BIRD_VLLM_URL = 'http://127.0.0.1:1234/v1'; irm $Site/install.ps1 | iex"
    return
  }
  Ok "Serveur du modèle trouvé : $base"

  $py = $null
  foreach ($cand in @(@('py', '-3'), @('python'), @('python3'))) {
    $cmd = Get-Command $cand[0] -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    $pyArgs = @($cand | Select-Object -Skip 1)
    & $cand[0] @pyArgs -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>$null
    if ($LASTEXITCODE -eq 0) { $py = $cand; break }
  }
  if (-not $py) { Fail "Python 3.10 ou plus est requis : https://www.python.org/downloads/windows/ (cochez « Add to PATH »)." }
  if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Fail "git est requis : https://git-scm.com/download/win" }

  $App = Join-Path $BirdHome 'app'
  $Venv = Join-Path $BirdHome 'venv'
  $Logs = Join-Path $BirdHome 'logs'
  New-Item -ItemType Directory -Force -Path $Logs | Out-Null
  if (Test-Path (Join-Path $App '.git')) {
    Say "Mise à jour de Bird…"
    git -C $App fetch -q --depth 1 origin $Ref; git -C $App checkout -q -B bird FETCH_HEAD
  } else {
    Say "Téléchargement de Bird…"
    git clone -q --depth 1 --branch $Ref $Repo $App
    if ($LASTEXITCODE -ne 0) { Fail "Impossible de récupérer Bird depuis $Repo (dépôt privé : vérifiez vos accès Git)." }
  }
  if (-not (Test-Path $Venv)) { $pyArgs = @($py | Select-Object -Skip 1); & $py[0] @pyArgs -m venv $Venv }
  $VPy = Join-Path $Venv 'Scripts\python.exe'
  & $VPy -m pip install -q --upgrade pip
  & $VPy -m pip install -q -r (Join-Path $App 'requirements.txt') 'uvicorn[standard]'
  Ok "Bird installé dans $App"

  $out = Join-Path $Logs 'bird.log'
  $err = Join-Path $Logs 'bird.err.log'
  $proc = Start-Process -FilePath $VPy -WorkingDirectory $App -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $out -RedirectStandardError $err `
    -ArgumentList @('scripts\bird_local.py', '--vllm-url', $base, '--port', "$Port", '--no-browser')
  Set-Content -Path (Join-Path $BirdHome 'bird.pid') -Value $proc.Id
  Install-BirdCommand 'windows' $base
  if (-not (Wait-Bird)) { Fail "Bird ne démarre pas. Journal : $err" }
  New-BirdShortcuts
  Ok "Bird tourne sur votre machine. Le chat s'ouvre, déjà relié à elle : $WebLink"
  Write-Host ""
  Write-Host "   Arrêter   ~\.bird\bird.cmd stop     ou le raccourci « Arrêter Bird »"
  Write-Host "   Relancer  ~\.bird\bird.cmd start    ou « Démarrer Bird »"
  Write-Host "   Suivre    ~\.bird\bird.cmd status · logs · open      Journaux : $Logs"
  Write-Host "   Moniteur  ~\.bird\bird.cmd monitor  la fenêtre reste : [Q] quitte et arrête, [D] détache"
  Start-Process $WebLink  # le chat web, déjà relié à votre machine
  Show-BirdMonitor 'windows'
}

try { Install-Bird } catch { Write-Host "✗ $($_.Exception.Message)" -ForegroundColor Red }
