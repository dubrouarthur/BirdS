// Terminal gets the same interactive script as the manual ZIP. Check the full
// SHA-256 before opening it. The installer separately verifies the Office XML.
const macSha = "65280b92f342dceb7f695b4f5f570daa9d802533c715f809194b8dd998d1ab37";
const windowsSha = "c36ed5266121dda705a473c12ecfb6be53b9246bcc832d2fb8db708a87c4915b";

const mac = [
  `(f=$(mktemp -t Bird.XXXXXXXX) || exit 1; trap 'rm -f "$f"' EXIT;`,
  '[ "$(curl -qfsS -m 30 -o "$f" -w "%{http_code}" https://www.askbird.io/office/mac)" = 200 ] &&',
  'h=$(shasum -a 256 < "$f") && [ "${h%% *}" =',
  `${macSha} ] && /bin/bash "$f" || { echo "Bird interrompu. Vérifiez la commande." >&2; exit 1; })`,
].join(" ");

const windows = [
  '& { $f="$env:TEMP/Bird-$([guid]::NewGuid()).ps1"; try {',
  "Invoke-WebRequest https://www.askbird.io/office/windows.ps1 -UseBasicParsing -MaximumRedirection 0 -OutFile $f -TimeoutSec 30 -ErrorAction Stop;",
  `if ((Get-FileHash -LiteralPath $f).Hash -ne '${windowsSha}') { throw 'Bird non vérifié' }; & $f`,
  "} finally { [IO.File]::Delete($f) } }",
].join(" ");

export function installCommand(key) {
  return key === "mac" ? mac : key === "windows" ? windows : "";
}
