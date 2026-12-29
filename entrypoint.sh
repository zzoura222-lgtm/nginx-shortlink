
#!/bin/sh
set -eu

EMAIL="zzoura222@gmail.com"
CERT_NAME="shortlink"
CERT_PATH="/etc/letsencrypt/live/shortlink"

mkdir -p /var/www/certbot

get_public_ip() {
    python3 -c 'import urllib.request; print(urllib.request.urlopen("https://api.ipify.org", timeout=15).read().decode().strip())'
}

issue_certificate() {
    certbot certonly \
        --non-interactive \
        --agree-tos \
        --email "$EMAIL" \
        --preferred-profile shortlived \
        --webroot \
        --webroot-path /var/www/certbot \
        --ip-address "$PUBLIC_IP" \
        --cert-name "$CERT_NAME"
}

PUBLIC_IP="$(get_public_ip)"
echo "Public IP: $PUBLIC_IP"

cat > /tmp/nginx-bootstrap.conf <<'EOF'
pid /tmp/nginx-bootstrap.pid;

events {
    worker_connections 1024;
}

http {
    server {
        listen 80;
        server_name _;

        location ^~ /.well-known/acme-challenge/ {
            root /var/www/certbot;
        }

        location / {
            return 404;
        }
    }
}
EOF

nginx -c /tmp/nginx-bootstrap.conf -g "daemon off;" &
BOOTSTRAP_PID=$!

sleep 2

SAVED_IP="$(cat /etc/letsencrypt/current-ip 2>/dev/null || true)"

if [ "$SAVED_IP" != "$PUBLIC_IP" ] && [ -f "$CERT_PATH/fullchain.pem" ]; then
    certbot delete --cert-name "$CERT_NAME" --non-interactive || true
fi

if [ ! -f "$CERT_PATH/fullchain.pem" ]; then
    issue_certificate
fi

echo "$PUBLIC_IP" > /etc/letsencrypt/current-ip

kill -QUIT "$BOOTSTRAP_PID" || true
wait "$BOOTSTRAP_PID" || true

rm -f /tmp/nginx-bootstrap.pid

python3 /app/app.py &

(
    while true; do
        sleep 12h

        PUBLIC_IP="$(get_public_ip)"
        SAVED_IP="$(cat /etc/letsencrypt/current-ip 2>/dev/null || true)"

        if [ "$PUBLIC_IP" != "$SAVED_IP" ]; then
            certbot delete --cert-name "$CERT_NAME" --non-interactive || true
            issue_certificate
            echo "$PUBLIC_IP" > /etc/letsencrypt/current-ip
            nginx -s reload
        else
            certbot renew --quiet --deploy-hook "nginx -s reload"
        fi
    done
) &

exec nginx -g "daemon off;"
