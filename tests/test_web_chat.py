"""Feature 07 Task 1: Next.js login and authentication contract checks."""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = REPO_ROOT / "web"
APP_ROOT = WEB_ROOT / "app"
API_SOURCE = REPO_ROOT / "copilot" / "api.py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _app_source() -> str:
    return _read(APP_ROOT / "login-form.tsx")


def _frontend_source_files() -> list[Path]:
    files: list[Path] = []
    for path in WEB_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(
            part in {".next", "node_modules"}
            for part in path.relative_to(WEB_ROOT).parts
        ):
            continue
        if path.suffix.lower() in {
            ".ts",
            ".tsx",
            ".js",
            ".mjs",
            ".css",
            ".json",
        }:
            files.append(path)
    return files


def test_next_app_uses_typescript_tailwind_and_app_router() -> None:
    package = json.loads(_read(WEB_ROOT / "package.json"))
    dependencies = package.get("dependencies", {})
    dev_dependencies = package.get("devDependencies", {})

    assert "next" in dependencies
    assert "react" in dependencies
    assert "react-dom" in dependencies
    assert "typescript" in dev_dependencies
    assert "tailwindcss" in dev_dependencies
    assert (WEB_ROOT / "tsconfig.json").is_file()
    assert (WEB_ROOT / "next.config.ts").is_file()
    assert (APP_ROOT / "layout.tsx").is_file()
    assert (APP_ROOT / "page.tsx").is_file()
    assert (APP_ROOT / "globals.css").is_file()


def test_tailwind_is_loaded_by_root_layout() -> None:
    layout = _read(APP_ROOT / "layout.tsx")
    globals_css = _read(APP_ROOT / "globals.css")

    assert 'import "./globals.css"' in layout
    assert '@import "tailwindcss"' in globals_css


def test_next_config_proxies_api_requests_to_fastapi_backend() -> None:
    config = _read(WEB_ROOT / "next.config.ts")

    assert "rewrites" in config
    assert "/api/:path*" in config
    assert "BACKEND_URL" in config
    assert "http://localhost:8000" in config
    assert "${backendUrl}/api/:path*" in config


def test_app_router_page_renders_login_form_component() -> None:
    page = _read(APP_ROOT / "page.tsx")

    assert "LoginForm" in page
    assert 'from "./login-form"' in page or "from './login-form'" in page


def test_login_form_is_a_client_component() -> None:
    source = _app_source().lstrip()

    assert source.startswith('"use client"') or source.startswith("'use client'")


def test_login_form_has_required_fields_and_clear_error_area() -> None:
    source = _app_source()

    assert 'htmlFor="customer-id"' in source
    assert 'id="customer-id"' in source
    assert 'htmlFor="last4"' in source
    assert 'id="last4"' in source
    assert 'type="submit"' in source
    assert 'role="alert"' in source


def test_login_posts_credentials_to_existing_login_endpoint() -> None:
    source = _app_source()

    assert 'fetch("/api/login"' in source
    assert 'method: "POST"' in source
    assert '"Content-Type": "application/json"' in source
    assert "customer_id" in source
    assert "last4" in source
    assert "JSON.stringify" in source


def test_login_401_uses_identical_backend_failure_message() -> None:
    source = _app_source()

    assert "Wrong customer ID or digits." in source
    assert "response.status === 401" in source
    assert ".detail" in source


def test_login_rejects_empty_fields_before_requesting_backend() -> None:
    source = _app_source()

    assert "trim()" in source
    assert "isSubmitting" in source
    assert "disabled={isSubmitting}" in source


def test_session_token_is_held_only_in_react_memory() -> None:
    source = _app_source()
    forbidden_storage = (
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "indexedDB",
        "URLSearchParams",
        "useSearchParams",
        "window.location",
        "console.",
        "dangerouslySetInnerHTML",
    )

    assert "useState" in source
    assert "setSession" in source
    for forbidden in forbidden_storage:
        assert forbidden not in source


def test_logout_calls_backend_and_clears_browser_session_state() -> None:
    source = _app_source()

    assert 'fetch("/api/logout"' in source
    assert "Authorization" in source
    assert "Bearer" in source
    assert "setSession(null)" in source


def test_frontend_source_contains_no_backend_secrets_or_external_model_urls() -> None:
    secret_pattern = re.compile(
        r"GOOGLE_API_KEY|PINECONE_API_KEY|AIza[0-9A-Za-z_-]{20,}"
        r"|generativelanguage\.googleapis\.com|pinecone\.io"
    )

    for path in _frontend_source_files():
        source = _read(path)
        assert secret_pattern.search(source) is None, path
        assert "http://localhost:8000" not in source or path.name == "next.config.ts"


def test_obsolete_static_frontend_mount_and_plain_assets_are_removed() -> None:
    api_source = _read(API_SOURCE)

    assert "StaticFiles" not in api_source
    assert 'app.mount("/web"' not in api_source
    assert not (WEB_ROOT / "chat.html").exists()
    assert not (WEB_ROOT / "chat.js").exists()
    assert not (WEB_ROOT / "chat.css").exists()
