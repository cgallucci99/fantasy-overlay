import html
import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fantasy import get_matchup_data

STATIC_DIR = Path(__file__).resolve().parent / "static"

EMBED_FALLBACK = '<iframe src="https://embedse.com/m/RxSyJYBU" title="NFL Redzone" allow="autoplay; fullscreen; encrypted-media; picture-in-picture" allowfullscreen referrerpolicy="origin" scrolling="no" style="position:fixed;inset:0;width:100vw;height:100vh;border:0;"></iframe>'

STATIC_FILES = {
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


def _load_embed_html() -> str:
    embed_path = Path(__file__).resolve().parents[2] / "embed.html"
    if embed_path.exists():
        content = embed_path.read_text(encoding="utf-8").strip()
        if content:
            return content
    return EMBED_FALLBACK


def _parse_optional_int(params: dict[str, list[str]], *keys: str) -> int | None:
    for key in keys:
        val = params.get(key, [None])[0]
        if val is not None and val != "":
            return int(val)
    return None


class OverlayHandler(BaseHTTPRequestHandler):
    def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/matchup":
            params = parse_qs(parsed.query)
            try:
                team_id = _parse_optional_int(params, "teamId", "team_id")
                league_id = _parse_optional_int(params, "leagueId", "league_id")
                year = _parse_optional_int(params, "year", "seasonId")
            except ValueError:
                self._send_bytes(400, "application/json", b'{"error":"Invalid integer parameter"}')
                return

            data = get_matchup_data(team_id=team_id, league_id=league_id, year=year)
            body = json.dumps(data).encode("utf-8")
            self._send_bytes(200 if data else 404, "application/json", body)
            return

        if path in STATIC_FILES:
            filename, content_type = STATIC_FILES[path]
            file_path = STATIC_DIR / filename
            if not file_path.exists():
                self.send_error(404)
                return
            self._send_bytes(200, content_type, file_path.read_bytes())
            return

        if path == "/":
            url_param = parse_qs(parsed.query).get("url", [None])[0]
            if url_param and url_param.startswith(("http://", "https://")):
                safe_url = html.escape(url_param, quote=True)
                embed = (
                    f'<iframe src="{safe_url}" title="Stream" '
                    'allow="autoplay; fullscreen; encrypted-media; picture-in-picture" '
                    'allowfullscreen referrerpolicy="origin" scrolling="no" '
                    'style="position:fixed;inset:0;width:100vw;height:100vh;border:0;"></iframe>'
                )
            else:
                embed = _load_embed_html()
            template = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
            page = template.replace("__EMBED_HTML__", embed).encode("utf-8")
            self._send_bytes(200, "text/html; charset=utf-8", page)
            return

        self.send_error(404)

    def log_message(self, format: str, *args) -> None:
        pass


def _get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "localhost"


def run_server(port: int = 8000) -> None:
    server = ThreadingHTTPServer(("0.0.0.0", port), OverlayHandler)
    ip = _get_local_ip()
    print(f"Fantasy overlay running!")
    print(f"  Local:  http://localhost:{port}")
    print(f"  Xbox:   http://{ip}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()
