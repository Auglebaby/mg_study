#!/usr/bin/env bash
# Run as root on a CVM with the Debian/Ubuntu Nginx site layout.
set -euo pipefail

DIFY_LISTEN_PORT=${DIFY_LISTEN_PORT:-8080}
DIFY_TUNNEL_PORT=${DIFY_TUNNEL_PORT:-18080}
fail() { echo "$1" >&2; exit 1; }
(( EUID == 0 )) || fail "Run as root."
for port in "$DIFY_LISTEN_PORT" "$DIFY_TUNNEL_PORT"; do
    [[ $port =~ ^[1-9][0-9]{0,4}$ ]] && (( port <= 65535 && port != 80 && port != 8010 )) ||
        fail "Invalid or reserved port."
done
[[ $DIFY_LISTEN_PORT != "$DIFY_TUNNEL_PORT" ]] || fail "Use separate proxy and tunnel ports."
command -v nginx >/dev/null || fail "Install Nginx first."

site=/etc/nginx/sites-available/junqin_dify_proxy
enabled=/etc/nginx/sites-enabled/junqin_dify_proxy
[[ ! -L $site && ( ! -e $site || -f $site ) ]] || fail "Unexpected file at $site."
if [[ -e $enabled || -L $enabled ]]; then
    [[ -L $enabled && $(readlink -f "$enabled") == "$site" ]] ||
        fail "Unexpected file at $enabled."
fi

stage=$(mktemp "$site.new.XXXXXX")
trap 'rm -f -- "$stage"' EXIT
cat >"$stage" <<EOF
server {
    listen ${DIFY_LISTEN_PORT};
    server_name _;
    client_max_body_size 50m;

    location = /dify-proxy-health {
        default_type text/plain;
        return 200 "ok\n";
    }

    location / {
        proxy_http_version 1.1;
        proxy_set_header Host \$http_host;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$http_connection;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_buffering off;
        proxy_cache off;
        chunked_transfer_encoding on;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
        proxy_pass http://127.0.0.1:${DIFY_TUNNEL_PORT};
    }
}
EOF

backup=
linked=0
if [[ -f $site ]]; then
    backup=$(mktemp "$site.bak.XXXXXX")
    cp -p "$site" "$backup"
    echo "Previous Dify site saved at $backup."
fi
rollback() {
    trap - ERR
    if (( linked )); then unlink "$enabled"; fi
    if [[ -n $backup ]]; then
        mv -f "$backup" "$site"
    else
        rm -f "$site"
    fi
    fail "Dify proxy setup failed. Restored previous configuration."
}
trap rollback ERR
mv -f "$stage" "$site"
if [[ ! -L $enabled ]]; then
    ln -s "$site" "$enabled"
    linked=1
fi
nginx -t
if systemctl is-active --quiet nginx.service; then
    systemctl reload nginx.service
else
    systemctl start nginx.service
fi
trap - ERR
echo "Dify proxy ready on port $DIFY_LISTEN_PORT, tunnel on loopback port $DIFY_TUNNEL_PORT."
