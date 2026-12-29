
FROM nginx:alpine

RUN apk add --no-cache \
    python3 \
    certbot \
    openssl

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
