"""Gets the channel's refresh token once, on a computer with a browser.

    python3 scripts/youtube_auth.py client_secret.json

client_secret.json is the OAuth client of type "Desktop app" from Google Cloud Console. Sign in as the
channel's owner; the script prints the three lines for .env. Standard library only.
"""

import base64
import hashlib
import http.server
import json
import secrets
import sys
import urllib.parse
import urllib.request
import webbrowser

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
# upload and cover; readonly to see when YouTube has processed the upload
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


def wait_for_code(server: http.server.HTTPServer, state: str) -> str:
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("content-type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Готово, вікно можна закрити.".encode())

        def log_message(self, *args):
            pass  # the request line carries the code

    server.RequestHandlerClass = Handler
    while "code" not in result and "error" not in result:
        server.handle_request()
    if "error" in result:
        sys.exit(f"Google відмовив: {result['error']}")
    if result.get("state") != state:
        sys.exit("відповідь не від цього запиту (state не збігся)")
    return result["code"]


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1]) as f:
        client = json.load(f).get("installed")
    if not client:
        sys.exit("потрібен OAuth client типу Desktop app (у файлі немає ключа installed)")

    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    print("Відкрий у браузері й увійди як власник каналу:\n" + url + "\n")
    webbrowser.open(url)
    code = wait_for_code(server, state)

    body = urllib.parse.urlencode({
        "client_id": client["client_id"], "client_secret": client["client_secret"], "code": code,
        "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect,
    }).encode()
    with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, body), timeout=30) as response:
        tokens = json.load(response)
    if "refresh_token" not in tokens:
        sys.exit("Google не дав refresh token: прибери доступ застосунку в myaccount.google.com/permissions і спробуй ще")
    print("Додай у .env на сервері:\n")
    print(f"YOUTUBE_CLIENT_ID={client['client_id']}")
    print(f"YOUTUBE_CLIENT_SECRET={client['client_secret']}")
    print(f"YOUTUBE_REFRESH_TOKEN={tokens['refresh_token']}")


if __name__ == "__main__":
    main()
