
import os
import re
import secrets
import subprocess
import html
import base64

from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from pathlib import Path

PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
REDIRECT_DIR = Path("/etc/nginx/redirects")
REDIRECT_DIR.mkdir(parents=True, exist_ok=True)

ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def make_config(token, url):
    return (
        f"location = /{token} "
        f"{{ return 302 '{url}'; }}\n"
        f"location ^~ /{token}/ "
        f"{{ return 302 '{url}'; }}\n"
    )


def migrate_existing_links():
    for path in REDIRECT_DIR.glob("*.conf"):
        content = path.read_text(encoding="utf-8")

        match = re.fullmatch(
            r"location = /([A-Za-z0-9]{7})/[^ ]+ "
            r"\{ return 302 '([^']+)'; \}\s*",
            content
        )

        if match:
            token, url = match.groups()
            path.write_text(
                make_config(token, url),
                encoding="utf-8"
            )


class Handler(BaseHTTPRequestHandler):

    def authorized(self):
        auth = self.headers.get("Authorization", "")

        if not auth.startswith("Basic "):
            return False

        try:
            decoded = base64.b64decode(
                auth.split(" ", 1)[1]
            ).decode()

            return decoded == "admin:" + PASSWORD and bool(PASSWORD)

        except Exception:
            return False

    def page(self, content, status=200):
        body = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NGINX Shortlink</title>
</head>
<body>
<h2>Création de liens courts</h2>
{content}
</body>
</html>"""

        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):

        if self.path not in ("/admin", "/admin/"):
            self.send_error(404)
            return

        if not self.authorized():
            self.send_response(401)
            self.send_header(
                "WWW-Authenticate",
                'Basic realm="Shortlink Admin"'
            )
            self.end_headers()
            return

        self.page("""
<form method="POST" action="/create">

<p>URL de destination :</p>
<input name="url" type="url" required
       style="width:350px">

<p>Tu pourras ajouter ton texte au lien après sa création.</p>

<button type="submit">Créer le lien</button>

</form>
""")

    def do_POST(self):

        if self.path != "/create":
            self.send_error(404)
            return

        if not self.authorized():
            self.send_error(401)
            return

        try:
            length = int(self.headers.get("Content-Length", 0))

            if length <= 0 or length > 10000:
                self.send_error(413)
                return

            data = parse_qs(
                self.rfile.read(length).decode("utf-8")
            )

            url = data.get("url", [""])[0].strip()
            parsed = urlparse(url)

            if (
                parsed.scheme not in ("http", "https")
                or not parsed.netloc
                or any(c in url for c in ("'", "\\", "\r", "\n", "$"))
            ):
                self.send_error(400, "URL invalide")
                return

            while True:
                token = ''.join(
                    secrets.choice(ALPHABET)
                    for _ in range(7)
                )

                filename = REDIRECT_DIR / (token + ".conf")

                if not filename.exists():
                    break

            filename.write_text(
                make_config(token, url),
                encoding="utf-8"
            )

            result = subprocess.run(
                ["nginx", "-s", "reload"],
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                filename.unlink(missing_ok=True)
                self.send_error(500, "Erreur de rechargement NGINX")
                return

            host = self.headers.get("Host", "localhost")
            link = f"https://{host}/{token}"

            self.page(
                "<p>Votre lien est prêt :</p>"
                f'<p><a href="{html.escape(link)}">'
                f'{html.escape(link)}</a></p>'
                '<p>Vous pouvez ajouter le texte de votre choix après cet identifiant.</p>'
                '<p><a href="/admin">Créer un autre lien</a></p>'
            )

        except Exception:
            self.send_error(500, "Erreur interne")


migrate_existing_links()

HTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
