"""Tests unitaires de l'Assistant IA (parseur FR, RBAC grounding, Gemini 3.1 Flash-Lite, repli local)."""

import sys
from pathlib import Path

import httpx

DASHBOARD_UI_ROOT = Path(__file__).resolve().parents[1]
if str(DASHBOARD_UI_ROOT) not in sys.path:
    sys.path.insert(0, str(DASHBOARD_UI_ROOT))

from app.ai_assistant import answer_question, detect_domains, parse_catalog_intent  # noqa: E402
from app.api_client import GatewayClient  # noqa: E402
from app.chat_store import ChatWorkspace, paginate_messages  # noqa: E402


def test_parse_catalog_intent_extracts_french_filters() -> None:
    i1 = parse_catalog_intent("Quels canapés à moins de 500 EUR sont en stock ?")
    assert i1.category == "CANAPES_FAUTEUILS"
    assert i1.max_price_cents == 50_000
    assert i1.only_in_stock is True

    i2 = parse_catalog_intent("Montre les luminaires entre 30 et 120 euros")
    assert i2.category == "LUMINAIRES"
    assert i2.min_price_cents == 3_000
    assert i2.max_price_cents == 12_000

    i3 = parse_catalog_intent("Est-ce que KALLAX est disponible ?")
    assert i3.search_term == "KALLAX"
    assert i3.only_in_stock is True

    # Une question sur les entrepots et produits en rupture ne doit pas declencher un dump catalogue sans filtre
    rupture_q = "Quels entrepots approchent de la saturation et quels produits sont en rupture ?"
    assert "catalog" not in detect_domains(rupture_q, parse_catalog_intent(rupture_q))
    assert "logistics" in detect_domains(rupture_q, parse_catalog_intent(rupture_q))


def test_assistant_respects_rbac_and_generates_local_answer_without_key() -> None:
    def gw_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/orders":
            return httpx.Response(403, json={"title": "Forbidden", "detail": "Role insuffisant"})
        if request.url.path == "/api/v1/warehouses/fill-rate":
            return httpx.Response(
                200,
                json=[{"name": "LD-LYON", "city": "Lyon", "fill_pct": 93.5, "status": "SATURATION_PROCHE"}],
            )
        if request.url.path == "/api/v1/stock/low-stock":
            return httpx.Response(200, json=[{"product_id": 1, "available": 0, "threshold": 5}])
        if request.url.path == "/api/v1/dashboard/summary":
            return httpx.Response(
                200,
                json={
                    "today": {"orders": 12, "paid_orders": 11, "revenue_cents": 240_000, "payment_failure_rate": 0.08},
                    "alerts": [],
                    "last_hour": [],
                    "alert_latency": [],
                    "top_categories_last_hour": [],
                },
            )
        if request.url.path == "/api/graphql":
            return httpx.Response(200, json={"data": {"p0": {"productId": 1, "name": "KALLAX"}}})
        return httpx.Response(404)

    http_client = httpx.Client(transport=httpx.MockTransport(gw_handler))
    gw = GatewayClient("http://gateway:8080", access_token="tok", http_client=http_client)
    reply = answer_question(gw, "Resume les urgences du jour", gemini_api_key="")

    assert reply.mode == "local"
    assert "LD-LYON" in reply.answer
    assert "KALLAX" in reply.answer
    assert "Commandes récentes" in reply.restricted_sources
    assert "Entrepôts (Logistique)" in reply.sources_used


def test_assistant_calls_gemini_with_header_and_falls_back_on_error() -> None:
    seen_urls: list[str] = []
    seen_headers: list[str | None] = []

    def gw_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/graphql":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "products": {
                            "totalCount": 1,
                            "items": [
                                {
                                    "productId": 2,
                                    "name": "HEKTAR",
                                    "productType": "Lampe",
                                    "category": "LUMINAIRES",
                                    "priceCents": 4990,
                                    "previousPriceCents": None,
                                    "status": "ACTIVE",
                                }
                            ],
                        }
                    }
                },
            )
        if request.url.path == "/api/v1/stock/2":
            return httpx.Response(200, json={"product_id": 2, "total_available": 12, "warehouses": []})
        return httpx.Response(404)

    def gemini_ok(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        seen_headers.append(request.headers.get("x-goog-api-key"))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "La lampe HEKTAR est disponible a 49,90 EUR."}]}}]},
        )

    http_client = httpx.Client(transport=httpx.MockTransport(gw_handler))
    gw = GatewayClient("http://gateway:8080", access_token="tok", http_client=http_client)
    reply = answer_question(
        gw,
        "Quels luminaires a moins de 80 EUR sont en stock ?",
        gemini_api_key="test-gemini-key",
        gemini_model="gemini-3.1-flash-lite",
        gemini_http_client=httpx.Client(transport=httpx.MockTransport(gemini_ok)),
    )

    assert reply.mode == "gemini"
    assert reply.model_used == "gemini-3.1-flash-lite"
    assert "HEKTAR" in reply.answer
    assert seen_headers == ["test-gemini-key"]
    assert "key=" not in seen_urls[0]

    # Verifie la bascule gracieuse en mode local si Gemini renvoie 429
    def gemini_quota(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "Rate limited"}})

    fallback = answer_question(
        gw,
        "Quels luminaires a moins de 80 EUR sont en stock ?",
        gemini_api_key="test-gemini-key",
        gemini_http_client=httpx.Client(transport=httpx.MockTransport(gemini_quota)),
    )
    assert fallback.mode == "local"
    assert fallback.fallback_reason is not None
    assert "HEKTAR" in fallback.answer


def test_chat_workspace_multi_conversations_lifecycle_and_pagination() -> None:
    ws = ChatWorkspace()
    first = ws.get_active()
    assert first.title == "Nouvelle conversation"
    assert first.is_closed is False

    # Ajout de 4 echanges (8 messages) -> auto-titre + pagination sur 2 pages (6 par page)
    for idx in range(4):
        ws.append_turn(
            first.conv_id,
            user_msg={"role": "user", "content": f"Question numero {idx + 1}"},
            assistant_msg={"role": "assistant", "content": f"Reponse {idx + 1}"},
        )
    assert first.title == "Question numero 1"
    assert len(first.messages) == 8

    latest_slice, cur_page, total_pages = paginate_messages(first.messages, page=None, page_size=6)
    assert total_pages == 2
    assert cur_page == 2
    assert len(latest_slice) == 2

    first_slice, cur_p1, _ = paginate_messages(first.messages, page=1, page_size=6)
    assert cur_p1 == 1
    assert len(first_slice) == 6

    # Fermeture -> empeche d'ajouter de nouveaux messages, reouverture -> autorise de nouveau
    ws.close_conversation(first.conv_id)
    assert first.is_closed is True
    ws.append_turn(
        first.conv_id,
        user_msg={"role": "user", "content": "Bloque"},
        assistant_msg={"role": "assistant", "content": "Bloque"},
    )
    assert len(first.messages) == 8

    ws.reopen_conversation(first.conv_id)
    assert first.is_closed is False

    # Seconde conversation puis suppression de la premiere
    second = ws.create_conversation()
    assert ws.get_active().conv_id == second.conv_id
    assert len(ws.list_conversations()) == 2

    ws.delete_conversation(first.conv_id)
    assert len(ws.list_conversations()) == 1
    assert ws.get_active().conv_id == second.conv_id

    # Supprimer la derniere conversation cree automatiquement une conversation vierge
    fresh = ws.delete_conversation(second.conv_id)
    assert len(ws.list_conversations()) == 1
    assert fresh.messages == []
