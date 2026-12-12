// One line for Terminal (bash or zsh) or Windows PowerShell 5.1+. Both paths open
// the existing interactive menu. Review the archive AND the script before changing pins.
const base = "https://www.askbird.io/microsoft365/";
const macZip = "6bc03fbb54cdae9a2144f88daef35cc65fe6acb2ad8acdda77269999a4b666ec";
const macScript = "65280b92f342dceb7f695b4f5f570daa9d802533c715f809194b8dd998d1ab37";
const windowsZip = "978fee776ca2c2dba7858e73d87a6b41709ce3c29a808cadba3ed5c03490d5b4";
const windowsScript = "c36ed5266121dda705a473c12ecfb6be53b9246bcc832d2fb8db708a87c4915b";

const mac = [
  "/bin/bash -c 'umask 077; PATH=/usr/bin:/bin:/usr/sbin:/sbin;",
  'fail(){ echo "Bird non lancé. Vérifiez Internet et recopiez la dernière commande dans Bird." >&2; exit 1; };',
  'd=$(mktemp -d "${TMPDIR:-/tmp}/Bird.XXXXXXXX") || fail; z="$d/mac.zip"; s="$d/Bird-Mac.command";',
  'clean(){ rm -f "$z" "$s"; rmdir "$d"; }; trap clean EXIT;',
  'check(){ h=$(shasum -a 256 < "$1") && [ "${h%% *}" = "$2" ] || fail; };',
  'code=$(curl -q --proto =https --tlsv1.2 -fsS --max-redirs 0 --max-time 30 --max-filesize 32768',
  `-o "$z" -w "%{http_code}" "${base}mac.zip") && [ "$code" = 200 ] || fail;`,
  `check "$z" ${macZip}; ditto -x -k --qtn "$z" "$d" || fail; check "$s" ${macScript};`,
  '"$s" || { echo "En cas de blocage sur Mac, contactez votre administrateur." >&2; exit 1; }\'',
].join(" ");

const windows = [
  "& { $ErrorActionPreference='Stop';",
  "$d=Join-Path ([IO.Path]::GetTempPath()) ('Bird-'+[guid]::NewGuid());",
  "$z=Join-Path $d 'windows.zip'; $s=Join-Path $d 'Bird-Windows.ps1';",
  "try { $null=New-Item -ItemType Directory -Path $d;",
  // Windows PowerShell 5.1 can leave an empty file when -PassThru accompanies -OutFile.
  `try { Invoke-WebRequest -UseBasicParsing -Uri '${base}windows.zip' -MaximumRedirection 0 -TimeoutSec 30 -OutFile $z;`,
  `if ((Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash -ne '${windowsZip}') { throw 'ZIP' };`,
  "Expand-Archive -LiteralPath $z -DestinationPath $d;",
  `if ((Get-FileHash -LiteralPath $s -Algorithm SHA256).Hash -ne '${windowsScript}') { throw 'Script' };`,
  "& $s } finally { [IO.File]::Delete($s); [IO.File]::Delete((Join-Path $d 'Bird-Windows.cmd'));",
  "[IO.File]::Delete($z); [IO.Directory]::Delete($d) }",
  "} catch { Write-Warning 'Bird non lancé. Vérifiez Internet et recopiez la dernière commande dans Bird.",
  "Si PowerShell est bloqué, contactez votre administrateur.' } }",
].join(" ");

export function installCommand(key) {
  return key === "mac" ? mac : key === "windows" ? windows : "";
}
