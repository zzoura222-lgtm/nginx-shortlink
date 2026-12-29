
FROM nginx:alpine

RUN apk add --no-cache \
    python3 \
    py3-pip \
    openssl

RUN python3 -m venv /opt/certbot \
    && /opt/certbot/bin/pip install --no-cache-dir --upgrade certbot \
    && ln -s /opt/certbot/bin/certbot /usr/local/bin/certbot \
    && certbot --version

WORKDIR /app

COPY app.py /app/app.py
COPY nginx.conf /etc/nginx/nginx.conf
COPY entrypoint.sh /entrypoint.sh

RUN mkdir -p \
    /etc/nginx/redirects \
    /etc/letsencrypt \
    /var/www/certbot \
    && chmod +x /entrypoint.sh

EXPOSE 80 443

CMD ["/entrypoint.sh"]
