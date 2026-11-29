#!/bin/sh
# Start kiwix-serve on the ZIM held in /data, downloading it first when the volume is empty.
#   KIWIX_ZIM_URL   the ZIM to fetch (default: the latest French Wikipedia, text only, via Kiwix's permalink)
#   KIWIX_ZIM_NAME  its file name in /data, which is also the book name kiwix-serve gives it (BIRD_KIWIX_BOOK)
#   PORT            the port to serve on (Railway sets it; 8080 otherwise)
set -eu

DATA=/data
ZIM_URL="${KIWIX_ZIM_URL:-https://download.kiwix.org/zim/wikipedia_fr_all_nopic.zim}"
ZIM_NAME="${KIWIX_ZIM_NAME:-wikipedia_fr_all_nopic}"
ZIM="$DATA/$ZIM_NAME.zim"
PORT="${PORT:-8080}"

case "$ZIM_URL" in https://*) ;; *) echo "KIWIX_ZIM_URL must be https" >&2; exit 1 ;; esac
case "$ZIM_NAME" in *[!A-Za-z0-9_.-]*|'') echo "KIWIX_ZIM_NAME: letters, digits, . _ - only" >&2; exit 1 ;; esac

if [ "$(id -u)" = "0" ] && id user >/dev/null 2>&1; then
    mkdir -p "$DATA"
    chown "$(id -u user):$(id -g user)" "$DATA"
    exec su user -s /bin/sh -c "PORT='$PORT' KIWIX_ZIM_URL='$ZIM_URL' KIWIX_ZIM_NAME='$ZIM_NAME' $0"
fi

if [ ! -s "$ZIM" ]; then
    echo "No ZIM in $DATA: downloading $ZIM_URL (about 12 GB, once; resumed after a restart)"
    # -c resumes a partial file; the final name appears only once the download is complete
    wget -c -O "$ZIM.part" "$ZIM_URL"
    mv "$ZIM.part" "$ZIM"
fi

echo "Serving $ZIM on port $PORT"
exec /usr/local/bin/kiwix-serve --port="$PORT" "$ZIM"
