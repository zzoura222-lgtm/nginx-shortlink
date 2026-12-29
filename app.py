
import os
import re
import secrets
import subprocess
import html
import base64

from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from pathlib import Path
from email.parser import BytesParser
from email.policy import default

PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
REDIRECT_DIR = Path("/etc/nginx/redirects")
IMAGE_DIR = REDIRECT_DIR / "images"

REDIRECT_DIR.mkdir(parents=True, exist_ok=True)
IMAGE_DIR.mkdir(parents=True, exist_ok=True)

ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

IMAGE_TYPES = {
    "image/png": (".png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/jpeg": (".jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
    "image/gif": (".gif", lambda b: b.startswith((b"GIF87a", b"GIF89a"))),
    "image/webp": (".webp", lambda b: b.startswith(b"RIFF") and b[8:12] == b"WEBP"),
}

IMAGE_MIMES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def make_config(token, url):
    return (
        f"location = /{token} "
        f"{{ return 302 '{url}'; }}\n"
        f"location ^~ /{token}/ "
        f"{{ return 302 '{url}'; }}\n"
    )


def create_token():
    while True:
        token = ''.join(
            secrets.choice(ALPHABET)
            for _ in range(7)
        )

        if not (REDIRECT_DIR / (token + ".conf")).exists():
            if not any(IMAGE_DIR.glob(token + ".*")):
                return token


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


def migrate_existing_images():
    changed = False

    for image_path in IMAGE_DIR.iterdir():
        if not image_path.is_file():
            continue

        token = image_path.stem

        if not re.fullmatch(r"[A-Za-z0-9]{7}", token):
            continue

        mime = IMAGE_MIMES.get(image_path.suffix.lower())

        if not mime:
            continue

        config_path = REDIRECT_DIR / f"{token}.conf"

        config_path.write_text(
            f"location = /{token} {{\n"
            f"    alias {image_path};\n"
            f"    default_type {mime};\n"
            f"    add_header X-Content-Type-Options nosniff;\n"
            f"}}\n"
            f"location ^~ /{token}/ {{\n"
            f"    rewrite ^/{token}/.*$ /{token} last;\n"
            f"}}\n",
            encoding="utf-8"
        )

        changed = True

    if changed:
        result = subprocess.run(
            ["nginx", "-s", "reload"],
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            print("NGINX reload error:", result.stderr)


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
<h2>Administration NGINX Shortlink</h2>
{content}
</body>
</html>"""

        self.send_response(status)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
        )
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
<h3>Créer un lien de redirection</h3>

<form method="POST" action="/create">
<p>URL de destination :</p>
<input name="url" type="url" required style="width:350px">
<p><button type="submit">Créer le lien</button></p>
</form>

<hr>

<h3>Uploader une image</h3>

<form method="POST" action="/upload" enctype="multipart/form-data">
<p>Sélectionner une image :</p>
<input type="file" name="image"
accept="image/png,image/jpeg,image/gif,image/webp" required>
<p>Maximum : 5 Mo</p>
<button type="submit">Uploader l'image</button>
</form>
""")

    def do_POST(self):

        if self.path not in ("/create", "/upload"):
            self.send_error(404)
            return

        if not self.authorized():
            self.send_error(401)
            return

        try:
            length = int(self.headers.get("Content-Length", 0))

            if length <= 0 or length > 5 * 1024 * 1024 + 20000:
                self.send_error(413, "Fichier trop volumineux")
                return

            body = self.rfile.read(length)

            if self.path == "/create":

                data = parse_qs(body.decode("utf-8"))
                url = data.get("url", [""])[0].strip()
                parsed = urlparse(url)

                if (
                    parsed.scheme not in ("http", "https")
                    or not parsed.netloc
                    or any(c in url for c in ("'", "\\", "\r", "\n", "$"))
                ):
                    self.send_error(400, "URL invalide")
                    return

                token = create_token()

                filename = REDIRECT_DIR / (token + ".conf")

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
                    '<p><a href="/admin">Retour à l’administration</a></p>'
                )
                return

            content_type = self.headers.get("Content-Type", "")

            if "multipart/form-data" not in content_type:
                self.send_error(400, "Format invalide")
                return

            message = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + content_type.encode() +
                b"\r\nMIME-Version: 1.0\r\n\r\n" + body
            )

            uploaded = None

            for part in message.iter_parts():
                if part.get_param(
                    "name",
                    header="content-disposition"
                ) == "image":
                    uploaded = part
                    break

            if uploaded is None:
                self.send_error(400, "Image manquante")
                return

            image_data = uploaded.get_payload(decode=True) or b""
            mime = uploaded.get_content_type()

            if not image_data or len(image_data) > 5 * 1024 * 1024:
                self.send_error(413, "Image invalide ou trop volumineuse")
                return

            if mime not in IMAGE_TYPES:
                self.send_error(400, "Format non autorisé")
                return

            extension, validator = IMAGE_TYPES[mime]

            if not validator(image_data):
                self.send_error(400, "Image invalide")
                return

            token = create_token()

            image_path = IMAGE_DIR / f"{token}{extension}"
            config_path = REDIRECT_DIR / f"{token}.conf"

            image_path.write_bytes(image_data)

            config_path.write_text(
                f"location = /{token} {{\n"
                f"    alias {image_path};\n"
                f"    default_type {mime};\n"
                f"    add_header X-Content-Type-Options nosniff;\n"
                f"}}\n"
                f"location ^~ /{token}/ {{\n"
                f"    rewrite ^/{token}/.*$ /{token} last;\n"
                f"}}\n",
                encoding="utf-8"
            )

            result = subprocess.run(
                ["nginx", "-s", "reload"],
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                image_path.unlink(missing_ok=True)
                config_path.unlink(missing_ok=True)
                self.send_error(500, "Erreur de rechargement NGINX")
                return

            host = self.headers.get("Host", "localhost")
            link = f"https://{host}/{token}"

            self.page(
                "<h3>Image uploadée avec succès !</h3>"
                "<p>Votre URL publique :</p>"
                f'<p><a href="{html.escape(link)}">'
                f'{html.escape(link)}</a></p>'
                f'<p><img src="{html.escape(link)}" style="max-width:350px"></p>'
                '<p><a href="/admin">Uploader une autre image</a></p>'
            )

        except Exception:
            self.send_error(500, "Erreur interne")


migrate_existing_links()
migrate_existing_images()

HTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
