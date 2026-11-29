# A hosted copy of French Wikipedia for Bird: the official kiwix-serve image and a start script that downloads the
# ZIM (text only, « nopic », about 12 GB) into the volume on the first start. Pinned to a release (update the tag
# after testing).
FROM ghcr.io/kiwix/kiwix-serve:3.7.0

# Railway mounts volumes owned by root: the script fixes /data once, then serves as the image's unprivileged user.
USER root
COPY start.sh /usr/local/bin/bird-kiwix-start.sh
RUN chmod 0755 /usr/local/bin/bird-kiwix-start.sh

ENTRYPOINT ["/usr/bin/dumb-init", "--", "/usr/local/bin/bird-kiwix-start.sh"]
