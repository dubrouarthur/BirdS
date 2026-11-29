# Bird en local sur Windows, en une commande (PowerShell) :
#   irm https://bird-s.vercel.app/install.ps1 | iex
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
# Arrêter : & "$HOME\.bird\stop.ps1"

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Site = 'https://bird-s.vercel.app'
$Port = if ($env:BIRD_PORT) { [int]$env:BIRD_PORT } else { 8765 }
$BirdHome = Join-Path $HOME '.bird'
$Repo = if ($env:BIRD_REPO) { $env:BIRD_REPO } else { 'https://github.com/dubrouarthur/BirdS.git' }
$Ref = if ($env:BIRD_REF) { $env:BIRD_REF } else { 'ccr-f7b26c02-9v78gg' }
$Url = "http://127.0.0.1:$Port/"
# the chat already paired with this machine: bird_local.py --link prints it with the pairing secret in its fragment
# (never sent to a server), read from the 0600 file, never from a log; on another port than 8765, the page served here
function Get-BirdLink($out) {
  $line = (@($out) | Where-Object { $_ } | Select-Object -Last 1)
  if ($line) { $line = "$line".Trim() }
  if ($line -match '^(https://[^\s#]+/#bird-local=\d+:[A-Za-z0-9]+|http://127\.0\.0\.1:\d+/#pair=[A-Za-z0-9]+)$') { return $line }
  return $Url
}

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
    $WebLink = Get-BirdLink (& wsl.exe -e sh -c 'cd ~/.bird/app && ~/.bird/venv/bin/python scripts/bird_local.py --link --port $BIRD_PORT' 2>$null)
    Set-Content -Path (Join-Path $BirdHome 'stop.ps1') -Encoding UTF8 -Value 'wsl.exe -e sh -c "sh ~/.bird/stop.sh"'
    Ok "Bird tourne sur votre machine. Le chat s'ouvre, déjà relié à elle : $WebLink"
    Write-Host "   Arrêter : & `"$BirdHome\stop.ps1`""
    Start-Process $WebLink  # le chat web, déjà relié à votre machine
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
  Set-Content -Path (Join-Path $BirdHome 'stop.ps1') -Encoding UTF8 -Value @"
`$p = Get-Content '$BirdHome\bird.pid' -ErrorAction SilentlyContinue
if (`$p) { Stop-Process -Id `$p -ErrorAction SilentlyContinue }
Remove-Item '$BirdHome\bird.pid' -ErrorAction SilentlyContinue
Write-Host 'Bird local arrêté.'
"@
  if (-not (Wait-Bird)) { Fail "Bird ne démarre pas. Journal : $err" }
  $WebLink = Get-BirdLink (& $VPy (Join-Path $App 'scripts\bird_local.py') --link --port "$Port" 2>$null)
  Ok "Bird tourne sur votre machine. Le chat s'ouvre, déjà relié à elle : $WebLink"
  Write-Host "   Journaux : $Logs   ·   Arrêter : & `"$BirdHome\stop.ps1`""
  Start-Process $WebLink  # le chat web, déjà relié à votre machine
}

try { Install-Bird } catch { Write-Host "✗ $($_.Exception.Message)" -ForegroundColor Red }
