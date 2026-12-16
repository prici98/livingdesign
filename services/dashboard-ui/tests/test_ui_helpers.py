"""Tests unitaires des modules UI (formatage, XSS, JWT/RBAC, erreurs conviviales, Design System)."""

import base64
import json
import sys
from pathlib import Path

import httpx

DASHBOARD_UI_ROOT = Path(__file__).resolve().parents[1]
if str(DASHBOARD_UI_ROOT) not in sys.path:
    sys.path.insert(0, str(DASHBOARD_UI_ROOT))

from app.api_client import ApiResult, GatewayClient  # noqa: E402
from app.auth_utils import (  # noqa: E402
    decode_jwt_claims_unverified,
    format_remaining_ttl,
    format_role_label,
    get_overview_permissions,
    has_any_role,
    inspect_session,
    visible_nav_tabs,
)
from app.components.tab_assistant import visible_prompt_cards  # noqa: E402
from app.components.tab_orders import _build_orders_dataframe, _parse_positive_int  # noqa: E402
from app.components.ui_kit import render_chips_html, render_progress_bar_html  # noqa: E402
from app.prometheus_client import fetch_prometheus_observability  # noqa: E402
from app.error_messages import format_user_error  # noqa: E402
from app.formatters import (  # noqa: E402
    compute_discount_pct,
    format_alert_type_label,
    format_category_label,
    format_eur,
    format_iso_datetime,
    format_order_status_label,
    format_severity_label,
    format_warehouse_status_label,
    safe_text,
    truncate_text,
)
from app.lookups import (  # noqa: E402
    build_product_options,
    build_warehouse_options,
    fetch_product_names_by_ids,
    fetch_product_options,
    fetch_stock_totals_by_ids,
    invalidate_lookup_cache,
)
from app.session_store import ServerSessionStore  # noqa: E402
from app.theme import status_pill  # noqa: E402


def _make_fake_jwt(payload: dict) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode().rstrip("=")
    return f"{header}.{body}.signature"


def test_safe_text_escapes_html_and_handles_empty() -> None:
    assert safe_text("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert safe_text(None) == "-"
    assert safe_text("   ", fallback="N/A") == "N/A"


def test_format_eur_and_discount_computation() -> None:
    assert format_eur(14900) == "149,00 EUR"
    assert format_eur(125050) == "1 250,50 EUR"
    assert format_eur(None) == "0,00 EUR"
    assert compute_discount_pct(8000, 10000) == 20
    assert compute_discount_pct(10000, 10000) is None
    assert compute_discount_pct(12000, 10000) is None
    assert compute_discount_pct(8000, None) is None


def test_format_iso_datetime_and_labels() -> None:
    assert format_iso_datetime("2026-12-05T14:35:00Z") == "05/12/2026 14:35"
    assert format_iso_datetime("2026-12-05T14:35:00Z", short=True) == "14:35"
    assert format_iso_datetime("not-a-date") == "not-a-date"
    assert format_iso_datetime(None) == "-"
    assert format_category_label("CANAPES_FAUTEUILS") == "Canapés & Fauteuils"
    assert format_order_status_label("PAYMENT_FAILED") == "Paiement refusé"
    assert truncate_text("A" * 20, max_length=10) == "AAAAAAAAA..."


def test_jwt_session_inspection_and_ttl() -> None:
    token = _make_fake_jwt({"sub": "42", "roles": ["Admin", "analyst"], "exp": 2000})
    session = inspect_session(token, now_ts=1700)
    assert session is not None
    assert session.subject == "42"
    assert session.roles == ("admin", "analyst")
    assert session.is_expired is False
    assert session.remaining_seconds == 300
    assert format_remaining_ttl(session.remaining_seconds) == "Expire dans 5 min 00 s"
    assert has_any_role(session, {"admin"}) is True
    assert has_any_role(session, {"logistics"}) is False

    expired = inspect_session(token, now_ts=2005)
    assert expired is not None and expired.is_expired is True
    assert format_remaining_ttl(expired.remaining_seconds) == "Session expirée"

    assert decode_jwt_claims_unverified("invalid-token") == {}


def test_error_messages_cover_all_common_http_codes() -> None:
    cases = [
        (401, "info", "Connexion requise"),
        (403, "warning", "Accès restreint"),
        (404, "warning", "Élément introuvable"),
        (409, "warning", "Action impossible"),
        (429, "warning", "Trop de demandes"),
        (503, "error", "Service temporairement indisponible"),
        (0, "error", "Service temporairement indisponible"),
        (500, "error", "Impossible de charger les données"),
    ]
    forbidden_jargon = ("jwt", "rbac", "http ", "passerelle")
    for status_code, expected_level, expected_title in cases:
        res = ApiResult(ok=False, status_code=status_code, error_title="Err", error_detail="Detail")
        msg = format_user_error(res, context="les commandes")
        assert msg.level == expected_level
        assert msg.title == expected_title
        assert "Detail" in msg.technical_detail
        combined = f"{msg.title} {msg.message}".lower()
        assert all(term not in combined for term in forbidden_jargon)

    stock_conflict = format_user_error(
        ApiResult(ok=False, status_code=409, error_title="Conflict", error_detail="Insufficient stock"),
        context="la creation de commande",
    )
    assert "stock" in stock_conflict.message.lower()


def test_human_readable_role_alert_and_warehouse_labels() -> None:
    assert format_role_label("catalog_manager") == "Gestionnaire catalogue"
    assert format_role_label("logistics") == "Logistique"
    assert format_alert_type_label("LOW_STOCK") == "Stock faible"
    assert format_alert_type_label("ORDER_SPIKE") == "Pic de commandes"
    assert format_severity_label("CRITICAL") == "Critique"
    assert format_warehouse_status_label("SATURATION_PROCHE") == "Saturation proche"


def test_dashboard_overview_permissions_and_visible_tabs_match_rbac_matrix() -> None:
    all_tabs = (
        "Vue d'ensemble",
        "Commandes",
        "Catalogue",
        "Logistique",
        "Observabilité",
        "Assistant IA",
    )

    cat_perms = get_overview_permissions(("catalog_manager",))
    assert cat_perms.show_finance is False
    assert cat_perms.show_orders_activity is False
    assert cat_perms.show_warehouses is False
    assert cat_perms.show_order_alerts is False
    assert cat_perms.show_catalog_views is True
    assert cat_perms.show_low_stock is True
    assert visible_nav_tabs(("catalog_manager",), all_tabs) == (
        "Vue d'ensemble",
        "Catalogue",
        "Assistant IA",
    )

    log_perms = get_overview_permissions(("logistics",))
    assert log_perms.show_finance is False
    assert log_perms.show_orders_activity is True
    assert log_perms.show_warehouses is True
    assert log_perms.show_order_alerts is True
    assert "Observabilité" not in visible_nav_tabs(("logistics",), all_tabs)
    assert "Commandes" in visible_nav_tabs(("logistics",), all_tabs)
    assert "Logistique" in visible_nav_tabs(("logistics",), all_tabs)

    analyst_perms = get_overview_permissions(("analyst",))
    assert analyst_perms.show_finance is True
    assert analyst_perms.show_warehouses is True
    assert "Observabilité" not in visible_nav_tabs(("analyst",), all_tabs)

    admin_perms = get_overview_permissions(("admin",))
    assert admin_perms.show_finance is True
    assert visible_nav_tabs(("admin",), all_tabs) == all_tabs

    cat_prompts = [tag for tag, _ in visible_prompt_cards(("catalog_manager",))]
    assert "Recherche catalogue" in cat_prompts
    assert "Stocks catalogue" in cat_prompts
    assert "Santé logistique" not in cat_prompts
    assert "Analyse commandes" not in cat_prompts

    log_prompts = [tag for tag, _ in visible_prompt_cards(("logistics",))]
    assert "Santé logistique" in log_prompts
    assert "Briefing direction" not in log_prompts


def test_status_pill_and_ui_kit_are_xss_safe() -> None:
    pill = status_pill("PAID", display_text="<b>Payee</b>")
    assert "ld-pill-success" in pill
    assert "&lt;b&gt;Payee&lt;/b&gt;" in pill

    chips = render_chips_html(["hauteur: <img src=x onerror=alert(1)>"])
    assert "&lt;img" in chips
    assert "<img" not in chips

    bar_ok = render_progress_bar_html(50.0)
    bar_warn = render_progress_bar_html(80.0)
    bar_danger = render_progress_bar_html(95.0)
    assert "ld-progress-success" in bar_ok
    assert "ld-progress-warn" in bar_warn
    assert "ld-progress-danger" in bar_danger


def test_lookup_options_hide_raw_ids_and_disambiguate_duplicates() -> None:
    products = build_product_options(
        [
            {"productId": 10, "name": "KALLAX", "productType": "Etagere", "priceCents": 7900, "status": "ACTIVE"},
            {"productId": 11, "name": "KALLAX", "productType": "Bureau", "priceCents": 7900, "status": "ACTIVE"},
            {"productId": 12, "name": "MALM", "productType": "Commode", "priceCents": 14900, "status": "ACTIVE"},
        ]
    )
    assert len(products) == 3
    labels = [p.label for p in products]
    assert "MALM — 149,00 EUR" in labels
    assert "KALLAX — 79,00 EUR (Etagere)" in labels
    assert "KALLAX — 79,00 EUR (Bureau)" in labels
    assert all("#10" not in lbl and "#11" not in lbl and "#12" not in lbl for lbl in labels)

    warehouses = build_warehouse_options(
        [
            {"id": 2, "name": "Entrepot Nord", "city": "Lille"},
            {"id": 1, "name": "Entrepot Sud", "city": None},
        ]
    )
    assert [w.label for w in warehouses] == ["Entrepot Nord (Lille)", "Entrepot Sud"]
    assert [w.warehouse_id for w in warehouses] == [2, 1]


def test_fetch_product_names_by_ids_resolves_in_single_graphql_call() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "data": {
                    "p0": {"productId": 1842, "name": "BILLY"},
                    "p1": {"productId": 2050, "name": "POANG"},
                }
            },
        )

    client = GatewayClient("http://gateway:8080", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    resolved = fetch_product_names_by_ids(client, [2050, 1842, 1842])
    assert calls == 1
    assert resolved == {1842: "BILLY", 2050: "POANG"}


def test_server_session_store_lifecycle_and_expiration() -> None:
    store = ServerSessionStore()
    sid = store.create(access_token="jwt-1", user_email="admin@livingdesign.example", ttl_seconds=60, now=1000.0)
    assert len(sid) >= 24

    found = store.get(sid, now=1030.0)
    assert found is not None
    assert found.access_token == "jwt-1"
    assert found.user_email == "admin@livingdesign.example"

    store.update(sid, access_token="jwt-2", refresh_token="ref-2", ttl_seconds=60, now=1040.0)
    updated = store.get(sid, now=1090.0)
    assert updated is not None
    assert updated.access_token == "jwt-2"
    assert updated.refresh_token == "ref-2"

    # Expiration apres TTL
    assert store.get(sid, now=1101.0) is None

    sid2 = store.create(access_token="jwt-3", user_email="user@livingdesign.example", ttl_seconds=60, now=2000.0)
    store.delete(sid2)
    assert store.get(sid2, now=2005.0) is None


def test_lookup_cache_avoids_redundant_calls_and_invalidates_cleanly() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "data": {
                    "products": {
                        "items": [
                            {
                                "productId": 1,
                                "name": "MALM",
                                "productType": "Commode",
                                "priceCents": 14900,
                                "status": "ACTIVE",
                            }
                        ]
                    }
                }
            },
        )

    client = GatewayClient("http://gateway:8080", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    cache: dict = {}

    first = fetch_product_options(client, limit=100, cache=cache)
    second = fetch_product_options(client, limit=100, cache=cache)
    assert calls == 1
    assert len(first) == 1 and first == second

    invalidate_lookup_cache(cache)
    fetch_product_options(client, limit=100, cache=cache)
    assert calls == 2


def test_fetch_stock_totals_by_ids_returns_available_or_none() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/stock/1":
            return httpx.Response(200, json={"product_id": 1, "total_available": 14, "warehouses": []})
        return httpx.Response(404, json={"title": "Not Found", "detail": "No stock"})

    client = GatewayClient("http://gateway:8080", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    stocks = fetch_stock_totals_by_ids(client, [1, 2])
    assert stocks == {1: 14, 2: None}


def test_orders_dataframe_exposes_reference_client_date_status_and_amount() -> None:
    df = _build_orders_dataframe(
        [
            {
                "id": 1042,
                "customer_id": 7,
                "created_at": "2026-12-05T14:35:00Z",
                "status": "PAID",
                "items": [{"product_id": 1, "quantity": 2}],
                "total_cents": 29800,
            }
        ]
    )
    assert list(df.columns) == ["Référence", "Client", "Date", "Statut", "Articles", "Montant"]
    assert df.iloc[0]["Référence"] == "#1042"
    assert df.iloc[0]["Client"] == "Client #7"
    assert df.iloc[0]["Montant"] == "298,00 EUR"


def test_orders_pagination_client_and_reference_parser() -> None:
    seen_params: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_params.append((request.url.path, str(request.url.params)))
        if request.url.path == "/api/v1/orders/1042":
            return httpx.Response(200, json={"id": 1042, "customer_id": 7, "status": "PAID", "total_cents": 29800})
        return httpx.Response(
            200,
            headers={
                "X-Total-Count": "142",
                "X-Paid-Count": "110",
                "X-Failed-Count": "12",
                "X-Paid-Revenue-Cents": "2450000",
            },
            json=[{"id": 100, "customer_id": 1, "status": "PAID", "total_cents": 9900}],
        )

    gw = GatewayClient("http://gateway:8080", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    page_res = gw.list_orders(status="PAID", customer_id=1, limit=20, offset=40)
    assert page_res.ok is True
    assert page_res.total_count == 142
    assert page_res.paid_count == 110
    assert page_res.failed_count == 12
    assert page_res.paid_revenue_cents == 2_450_000
    assert "offset=40" in seen_params[0][1] and "limit=20" in seen_params[0][1]

    single_res = gw.get_order(1042)
    assert single_res.ok is True
    assert single_res.data["id"] == 1042

    assert _parse_positive_int("") == (None, True)
    assert _parse_positive_int(" #1042 ") == (1042, True)
    assert _parse_positive_int("abc") == (None, False)
    assert _parse_positive_int("0") == (None, False)


def test_fetch_prometheus_observability_reads_red_metrics_and_streaming_health() -> None:
    def _prom_ok(metric: dict[str, str], value: str) -> httpx.Response:
        payload = {"status": "success", "data": {"result": [{"metric": metric, "value": [0, value]}]}}
        return httpx.Response(200, json=payload)

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("query", "")
        if "http_requests_total{status_code" in q:
            return _prom_ok({"service": "orders"}, "0.5")
        if "http_requests_total" in q:
            return _prom_ok({"service": "orders"}, "12.4")
        if "histogram_quantile" in q:
            return _prom_ok({"service": "orders"}, "42.3")
        if "livingdesign_streaming_query_active" in q:
            return _prom_ok({}, "4")
        if "livingdesign_streaming_kafka_lag" in q:
            return _prom_ok({}, "15")
        return _prom_ok({}, "18.5")

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    snap = fetch_prometheus_observability("http://prometheus:9090", http_client=http_client)
    assert snap.reachable is True
    assert snap.services["orders"].req_per_sec == 12.4
    assert snap.services["orders"].error_rate_pct == 0.5
    assert snap.services["orders"].p95_ms == 42.3
    assert snap.streaming.reachable is True
    assert snap.streaming.status == "HEALTHY"
    assert snap.streaming.active_queries == 4
    assert snap.streaming.kafka_lag == 15
    assert snap.streaming.rows_per_sec == 18.5


def test_fetch_prometheus_observability_handles_unreachable_prometheus() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    snap = fetch_prometheus_observability("http://prometheus:9090", http_client=http_client)
    assert snap.reachable is False
    assert snap.streaming.status == "DEGRADED"
