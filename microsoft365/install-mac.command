#!/bin/bash
# Bird • Microsoft 365. Finder runs .command files in Terminal with the current user's permissions.
# https://learn.microsoft.com/office/dev/add-ins/testing/sideload-an-office-add-in-on-mac
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
umask 077

url='https://www.askbird.io/microsoft365/manifest.xml'
file='0264b839-7b44-42ac-b713-61cc3600fe69.bird-microsoft365.xml'
# Pin the complete public XML (birds.web.ms365._manifest), including ID, permissions,
# pane, icons, support URL and all overrides. Review any change before updating this hash.
expected='8a9f35c99a57ad6a875bc5e0157a0f7589ee0041e396683982b04a9cd20807bf'
download=
stage=
cleanup() {
    if [ -n "$stage" ]; then rm -f "$stage"; fi
    if [ -n "$download" ]; then rm -f "$download"; fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

locale_name=$(defaults read -g AppleLocale 2>/dev/null) || locale_name=${LC_ALL:-${LANG:-fr}}
case "$locale_name" in en*) language=en ;; *) language=fr ;; esac
say_line() {
    if [ "$language" = en ]; then printf '%s\n' "$2"; else printf '%s\n' "$1"; fi
}
finish() {
    if [ -t 0 ]; then
        say_line "Appuyez sur Entrée pour terminer." "Press Return to finish."
        read -r answer
    fi
    exit "$1"
}

verified() {
    local digest
    [ -f "$1" ] && [ ! -L "$1" ] && [ -r "$1" ] || return 1
    [ "$(wc -c < "$1")" -le 32768 ] || return 1
    digest=$(openssl dgst -sha256 < "$1" 2>/dev/null) || return 1
    [ "${digest##* }" = "$expected" ]
}

fetch() {
    local status
    download=$(mktemp "${TMPDIR:-/tmp}/BirdOffice.XXXXXXXX") || return 1
    say_line "Vérification du complément sur www.askbird.io…" "Checking the add-in from www.askbird.io…"
    # No curlrc, credentials, redirects or fallback origin.
    status=$(curl -q --proto '=https' --tlsv1.2 --fail --silent --connect-timeout 8 --max-time 25 \
        --max-filesize 32768 --output "$download" --write-out '%{http_code}' "$url") || return 1
    [ "$status" = 200 ] && verified "$download"
}

# Use existing Office containers only. Never create a profile, follow a link, inspect a
# document or enumerate other add-ins. Powerpoint is Microsoft's documented spelling.
inspect() {
    local host="$1" parent="$HOME/Library/Containers" path component
    state=blocked
    if [ "$host" = PowerPoint ] && [ -d "$parent/com.microsoft.Powerpoint" ]; then
        host=Powerpoint
    fi
    path="$parent/com.microsoft.$host"
    folder="$path/Data/Documents/wef"
    target="$folder/$file"
    for component in "$HOME/Library" "$parent" "$path" "$path/Data" "$path/Data/Documents" "$folder" "$target"; do
        [ ! -L "$component" ] || return
    done
    if [ ! -d "$path/Data/Documents" ]; then
        state=missing
    elif [ -e "$target" ]; then
        state=other
        if verified "$target"; then state=installed; fi
    elif [ -d "$folder" ] && [ -x "$folder" ] && [ -w "$folder" ]; then
        state=ready
    elif [ ! -e "$folder" ] && [ -w "$path/Data/Documents" ]; then
        state=ready
    fi
}

install_one() {
    if [ ! -d "$folder" ]; then mkdir "$folder" || return 1; fi
    [ -d "$folder" ] && [ ! -L "$folder" ] || return 1
    stage=$(mktemp "$folder/.bird.XXXXXXXX") || return 1
    # Link a fully verified file without ever replacing an existing entry.
    if ! cat "$download" > "$stage" || ! verified "$stage" || ! ln "$stage" "$target"; then
        rm -f "$stage"
        stage=
        return 1
    fi
    rm -f "$stage"
    stage=
}

running() {
    pgrep -u "$UID" -f "/Microsoft $1[.]app/Contents/MacOS/Microsoft $1([[:space:]]|$)" >/dev/null 2>&1
}

check_open_apps() {
    local app active
    while :; do
        active=
        for app in Word Excel PowerPoint; do
            if running "$app"; then active="$active $app"; fi
        done
        [ -n "$active" ] || return 0
        say_line "Applications ouvertes ·$active" "Open applications ·$active"
        say_line "Enregistrez votre travail puis quittez ces applications avec ⌘Q." \
                 "Save your work, then quit these apps with ⌘Q."
        say_line "Entrée pour vérifier à nouveau, ou 0 pour annuler." \
                 "Press Return to check again or enter 0 to cancel."
        read -r answer && [ -z "$answer" ] || return 1
    done
}

say_line "Bird pour Microsoft 365 · Mac" "Bird for Microsoft 365 · Mac"
if [ "$(uname -s)" != Darwin ] || [ "$UID" = 0 ] || [ -z "$HOME" ] || [ ! -d "$HOME" ]; then
    say_line "Utilisez votre compte personnel sur Mac." "Use your own user account on a Mac."
    finish 1
fi

while :; do
    printf '\n'
    say_line "1  Installer Bird dans Word, Excel et PowerPoint" "1  Install Bird in Word, Excel and PowerPoint"
    say_line "2  Diagnostic de l’installation sur ce Mac" "2  Check installation on this Mac"
    say_line "3  Désinstaller Bird" "3  Uninstall Bird"
    say_line "0  Quitter     E  English" "0  Quit        F  Français"
    say_line "Tapez votre choix puis appuyez sur Entrée." "Type your choice and press Return."
    read -r action || finish 0
    case "$action" in
        1|2|3) break ;;
        E|e) language=en ;;
        F|f) language=fr ;;
        0|'') finish 0 ;;
        *) say_line "Saisissez le numéro de votre choix." "Enter an option number." ;;
    esac
done

if [ "$action" != 2 ]; then
    if [ "$action" = 1 ]; then
        say_line "Bird demandera à Office de lire et modifier le document ouvert." \
                 "Bird will ask Office for permission to read and edit the open document."
        say_line "Seul le fichier de configuration de www.askbird.io sera téléchargé pour votre compte Mac." \
                 "Only the add-in configuration from www.askbird.io will be downloaded for your Mac account."
    else
        say_line "Seul le complément Bird sera retiré. Vos documents et les autres compléments resteront en place." \
                 "Only the Bird add-in will be removed. Your documents and other add-ins will stay in place."
    fi
    say_line "Continuer ? Tapez O puis Entrée pour accepter." "Continue? Type Y and press Return to accept."
    read -r answer || finish 0
    case "$language:$answer" in
        fr:O|fr:o|fr:oui|fr:Oui|en:Y|en:y|en:yes|en:Yes) ;;
        *) say_line "Annulé." "Cancelled."; finish 0 ;;
    esac
    check_open_apps || { say_line "Annulé." "Cancelled."; finish 0; }
fi

failed=0
available=0
installed=0
for app in Word Excel PowerPoint; do
    inspect "$app"
    printf '\n%s · ' "$app"
    case "$state" in
        missing)
            say_line "Si cette application est installée, ouvrez-la une fois puis relancez Bird-Mac." \
                     "If installed, open this app once, then run Bird-Mac again."
            continue ;;
        blocked)
            say_line "Accès impossible. Vérifiez les autorisations avec votre administrateur." \
                     "Cannot access the add-in folder. Check permissions with your administrator."
            failed=1; continue ;;
        other)
            say_line "Fichier différent. Bird l’a laissé intact." "Different file found. Bird left it untouched."
            failed=1; continue ;;
    esac
    available=1
    if [ "$action" = 1 ] && [ "$state" = ready ]; then
        if [ -z "$download" ]; then
            if ! fetch; then
                say_line "Installation impossible. Vérifiez Internet puis téléchargez le dernier installateur Mac sur Bird." \
                         "Unable to install. Check your connection and download the latest Mac installer from Bird."
                finish 1
            fi
            printf '%s · ' "$app"
        fi
        if install_one 2>/dev/null; then
            installed=1
            say_line "Bird installé." "Bird installed."
        else
            say_line "Installation impossible. Vérifiez les autorisations." "Installation failed. Check permissions."
            failed=1
        fi
    elif [ "$action" = 3 ] && [ "$state" = installed ]; then
        if verified "$target" && rm "$target" 2>/dev/null; then
            say_line "Bird retiré." "Bird removed."
        else
            say_line "Retrait impossible. Vérifiez les autorisations." "Removal failed. Check permissions."
            failed=1
        fi
    elif [ "$state" = installed ]; then
        installed=1
        say_line "Bird est déjà installé." "Bird is already installed."
    else
        say_line "Bird absent." "Bird is not installed."
    fi
    if [ "$action" = 2 ] && [ "$state" = installed ] && running "$app"; then
        say_line "Application ouverte. Quittez-la avec ⌘Q puis rouvrez-la." "App is open. Quit with ⌘Q and reopen it."
    fi
done

printf '\n'
if [ "$available" = 0 ]; then
    say_line "Aucune application accessible. Vérifiez votre installation de Microsoft 365." \
             "No accessible apps. Check your Microsoft 365 installation."
    failed=1
elif [ "$action" = 3 ]; then
    say_line "Si Bird reste visible après redémarrage d’Office, demandez de l’aide. Le cache Office est intact." \
             "If Bird is still visible after restarting Office, ask for support. The Office cache is unchanged."
elif [ "$installed" = 0 ]; then
    say_line "Pour installer Bird, rouvrez Bird-Mac.command et choisissez 1." \
             "To install Bird, reopen Bird-Mac.command and choose 1."
else
    say_line "Ouvrez un document puis choisissez Accueil → Ouvrir Bird." \
             "Open a document and choose Home → Open Bird."
    say_line "Bouton absent ? Choisissez Accueil → Compléments → Bird pour Microsoft 365." \
             "No button? Choose Home → Add-ins → Bird for Microsoft 365."
    say_line "Compléments bloqués ? Contactez votre administrateur Microsoft 365." \
             "Add-ins blocked? Contact your Microsoft 365 administrator."
fi
finish "$failed"
