from __future__ import annotations

import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
PUBLIC = FRONTEND / "public"


def _png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def test_pwa_manifest_icons_and_html_links() -> None:
    manifest_path = PUBLIC / "manifest.webmanifest"
    assert manifest_path.is_file()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["short_name"] == "Leafline"
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert manifest["orientation"] == "any"
    assert manifest["theme_color"] == "#0F5238"

    expected_png_sizes = {
        "apple-touch-icon.png": (180, 180),
        "icon-192.png": (192, 192),
        "icon-512.png": (512, 512),
        "icon-maskable-512.png": (512, 512),
    }
    assert (PUBLIC / "favicon.svg").is_file()
    for icon_name, expected_size in expected_png_sizes.items():
        icon_path = PUBLIC / icon_name
        assert icon_path.is_file(), f"Missing PWA icon {icon_name}"
        assert _png_dimensions(icon_path) == expected_size

    for icon_entry in manifest["icons"]:
        target = PUBLIC / icon_entry["src"].lstrip("/")
        assert target.is_file(), f"Manifest icon missing: {icon_entry['src']}"

    index_html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert 'rel="manifest" href="/manifest.webmanifest"' in index_html
    assert 'rel="apple-touch-icon"' in index_html
    assert 'name="apple-mobile-web-app-capable" content="yes"' in index_html


def test_service_worker_never_caches_api_or_health_and_headers_allow_camera_self() -> None:
    sw_source = (PUBLIC / "sw.js").read_text(encoding="utf-8")
    assert 'request.method !== "GET"' in sw_source
    assert 'pathname.startsWith("/api/")' in sw_source
    assert 'pathname === "/health"' in sw_source
    assert 'url.pathname === "/sw.js"' in sw_source
    assert "Response.error()" in sw_source
    assert "event.waitUntil(" in sw_source
    assert "SKIP_WAITING" in sw_source

    nginx_text = (FRONTEND / "nginx.conf").read_text(encoding="utf-8")
    assert "client_max_body_size 20m;" in nginx_text
    assert "proxy_read_timeout 180s;" in nginx_text
    sw_block_idx = nginx_text.index("location = /sw.js")
    sw_block = nginx_text[sw_block_idx : sw_block_idx + 600]
    assert "Content-Security-Policy" in sw_block

    for header_config in (
        FRONTEND / "nginx.conf",
        FRONTEND / "vercel.json",
        FRONTEND / "netlify.toml",
    ):
        text = header_config.read_text(encoding="utf-8")
        assert "camera=(self)" in text, f"{header_config.name} must allow same-origin camera"
        assert "camera=()" not in text, f"{header_config.name} must not block same-origin camera"
        assert "blob:" in text, f"{header_config.name} CSP img-src must allow blob: photo decoding"
        assert "worker-src 'self'" in text, f"{header_config.name} CSP must allow same-origin SW"
        assert "/sw.js" in text, f"{header_config.name} must set no-cache headers for /sw.js"
