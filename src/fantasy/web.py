import html
import json
import logging
from urllib.error import HTTPError
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import URLError
from urllib.request import Request, urlopen
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fantasy import get_matchup_data

STATIC_DIR = Path(__file__).resolve().parent / "static"
logger = logging.getLogger(__name__)

EMBED_FALLBACK = '<iframe src="https://embedse.com/m/RxSyJYBU" title="NFL Redzone" allow="autoplay; fullscreen; encrypted-media; picture-in-picture" allowfullscreen referrerpolicy="origin" scrolling="no" style="position:fixed;inset:0;width:100vw;height:100vh;border:0;"></iframe>'
EMBEDSE_MATCHES_API = "https://api.embedse.com/v1/matches?status=live&sport=american-football&embeddable=1"
EMBEDSE_API_BASE = "https://api.embedse.com/v1"
_streams_cache: tuple[float, dict] | None = None
_streams_cache_lock = threading.Lock()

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


def _fetch_embedse_json(url: str) -> dict | None:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Referer": "https://embedse.com/",
        },
    )
    try:
        with urlopen(request, timeout=5) as response:
            status = response.status
            payload = json.load(response)
    except HTTPError as exc:
        try:
            body = exc.read(1000).decode("utf-8", "replace")
        except OSError:
            body = "<could not read error response body>"
        body = " ".join(body.split())
        logger.warning(
            "EmbedSE request failed for %s: HTTP %s; response body: %s",
            url, exc.code, body or "<empty>",
        )
        return None
    except Exception as exc:
        logger.warning("EmbedSE request failed for %s: %s: %s", url, type(exc).__name__, exc)
        return None
    if not isinstance(payload, dict):
        logger.warning(
            "EmbedSE returned non-object JSON for %s (HTTP %s, type=%s)",
            url, status, type(payload).__name__,
        )
        return None
    if payload.get("ok") is False:
        logger.warning("EmbedSE reported ok=false for %s: %s", url, payload.get("error") or payload.get("message") or "no error detail")
    return payload


def _get_live_streams() -> dict:
    """Return available live NFL streams and a preferred Redzone/game selection."""
    global _streams_cache
    with _streams_cache_lock:
        now = time.monotonic()
        if _streams_cache and now - _streams_cache[0] < 30:
            return _streams_cache[1]

        payload = _fetch_embedse_json(EMBEDSE_MATCHES_API)
        if payload is None:
            logger.warning("EmbedSE live-match lookup failed; returning no live streams")
            matches = []
        else:
            matches = payload.get("matches", [])
            if not isinstance(matches, list):
                logger.warning(
                    "Unexpected EmbedSE matches payload: expected list, got %s (keys=%s)",
                    type(matches).__name__, sorted(payload.keys()),
                )
                matches = []
            elif not matches:
                logger.info(
                    "EmbedSE returned no matches (ok=%r, count=%r)",
                    payload.get("ok"), payload.get("count"),
                )
        invalid_matches = sum(not isinstance(match, dict) for match in matches)
        if invalid_matches:
            logger.warning("Ignoring %d non-object entries in EmbedSE matches", invalid_matches)
        matches = [
            match for match in matches
            if isinstance(match, dict) and match.get("status") == "live"
        ]
        logger.info("EmbedSE live-match lookup found %d live matches", len(matches))

        def get_streams(match: dict) -> None:
            match_id = match.get("id")
            if not match_id:
                match["available_streams"] = []
                return
            detail = _fetch_embedse_json(f"{EMBEDSE_API_BASE}/matches/{match_id}/streams")
            if detail is None:
                logger.warning("No stream detail payload for EmbedSE match %s", match_id)
                streams = []
            else:
                streams = detail.get("streams", [])
                if not isinstance(streams, list):
                    logger.warning(
                        "Unexpected streams payload for EmbedSE match %s: expected list, got %s (keys=%s)",
                        match_id, type(streams).__name__, sorted(detail.keys()),
                    )
                    streams = []
            normalized = [
                {
                    "name": str(stream.get("name") or stream.get("source") or "Stream"),
                    "url": stream.get("embed_url"),
                }
                for stream in streams
                if isinstance(stream, dict)
                and stream.get("status") == "online"
                and isinstance(stream.get("embed_url"), str)
                and stream["embed_url"].startswith("https://")
            ]
            if not normalized and isinstance(match.get("embed_url"), str) and match["embed_url"].startswith("https://"):
                normalized.append({"name": "Default stream", "url": match["embed_url"]})
            if not normalized:
                logger.warning(
                    "No usable streams for EmbedSE match %s (title=%r, match_embed_url=%s, detail_count=%r)",
                    match_id, match.get("title"), bool(match.get("embed_url")),
                    detail.get("count") if detail else None,
                )
            else:
                logger.info("Found %d usable streams for EmbedSE match %s", len(normalized), match_id)
            match["available_streams"] = normalized

        # Fetch the slate concurrently and cache it to stay within the API's rate limit.
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(get_streams, match) for match in matches[:24]]
            for future in as_completed(futures):
                try:
                    future.result()
                except (OSError, URLError, TimeoutError, ValueError):
                    continue

        matches = [match for match in matches if match.get("available_streams")]
        def count(match: dict, field: str) -> int:
            try:
                return int(match.get(field) or 0)
            except (TypeError, ValueError):
                return 0

        redzone = next(
            (
                match for match in matches
                if "redzone" in " ".join(
                    str(match.get(field) or "") for field in ("title", "category", "category_slug")
                ).lower()
            ),
            None,
        )
        selected_match = redzone or max(
            matches,
            key=lambda match: (count(match, "online_streams"), count(match, "streams_count")),
            default=None,
        )
        selected = None
        if selected_match:
            chosen_stream = selected_match["available_streams"][0]
            selected = {
                "url": chosen_stream["url"],
                "title": str(selected_match.get("title") or "NFL Stream"),
                "source": "redzone" if redzone else "game",
                "match_id": selected_match.get("id"),
            }

        result = {"selected": selected, "matches": matches}
        logger.info(
            "EmbedSE stream lookup complete: %d selectable matches; selected=%r",
            len(matches), selected.get("title") if selected else None,
        )
        _streams_cache = (time.monotonic(), result)
        return result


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

        if path == "/api/stream":
            result = _get_live_streams()
            body = json.dumps(result.get("selected") or {}).encode("utf-8")
            self._send_bytes(200, "application/json; charset=utf-8", body)
            return

        if path == "/api/streams":
            body = json.dumps(_get_live_streams()).encode("utf-8")
            self._send_bytes(200, "application/json; charset=utf-8", body)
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
    print(f"  Other device on network:   http://{ip}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        server.server_close()
