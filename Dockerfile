FROM nginx:alpine

RUN apk add --no-cache python3 py3-pip

COPY nginx.conf /etc/nginx/nginx.conf
COPY redirects/ /etc/nginx/redirects/

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
