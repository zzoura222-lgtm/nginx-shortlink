FROM nginx:alpine

RUN apk add --no-cache python3

WORKDIR /app

COPY app.py /app/app.py
COPY nginx.conf /etc/nginx/nginx.conf
COPY entrypoint.sh /entrypoint.sh

RUN mkdir -p /etc/nginx/redirects \
    && chmod +x /entrypoint.sh

EXPOSE 80

CMD ["/entrypoint.sh"]
