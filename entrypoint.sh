
#!/bin/sh
set -e

python3 /app/app.py &

exec nginx -g "daemon off;"
