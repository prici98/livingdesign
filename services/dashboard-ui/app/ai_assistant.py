"""Assistant analytique hybride (Gemini 3.1 Flash-Lite + repli deterministe) ancre sur les APIs RBAC."""

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from .api_client import GatewayClient
from .formatters import format_category_label, format_eur
from .lookups import fetch_product_names_by_ids, fetch_stock_totals_by_ids
from .summary_mapper import parse_dashboard_summary

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"

CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("CANAPES_FAUTEUILS", ("canape", "canapes", "fauteuil", "fauteuils", "sofa", "banquette")),
    ("LUMINAIRES", ("luminaire", "luminaires", "lampe", "lampes", "abat-jour", "spot", "applique")),
    ("TABLES_CHAISES", ("table", "tables", "chaise", "chaises", "bureau", "bureaux", "tabouret")),
    ("LITS_LITERIE", ("lit", "lits", "matelas", "literie", "drap", "draps", "couette", "oreiller")),
    ("RANGEMENT", ("rangement", "etagere", "etageres", "armoire", "commode", "bibliotheque", "placard")),
    ("DECORATION", ("decoration", "deco", "vase", "miroir", "cadre", "bougie", "horloge")),
    ("TEXTILES", ("textile", "textiles", "rideau", "rideaux", "tapis", "coussin", "plaid")),
    ("CUISINE_ARTS_TABLE", ("cuisine", "vaisselle", "assiette", "verre", "bol", "casserole", "poele")),
]

ASSISTANT_PRODUCTS_QUERY = """
query AssistantProducts($filter: ProductFilterInput, $limit: Int!) {
  products(filter: $filter, limit: $limit, offset: 0) {
    totalCount
    items {
      productId
      name
      productType
      category
      priceCents
      previousPriceCents
      status
    }
  }
}
"""

SYSTEM_INSTRUCTION = (
    "Tu es l'assistant analytique interne de LivingDesign (plateforme e-commerce de mobilier scandinave). "
    "Reponds toujours en francais clair, concis et structure (puces courtes, chiffres mis en gras). "
    "REGLE ABSOLUE : appuie-toi UNIQUEMENT sur le contexte JSON temps reel fourni ci-dessous issu des "
    "microservices autorises par le role RBAC de l'utilisateur. N'invente jamais de chiffres, de produits, "
    "ni d'entrepots. Si une source figure dans 'sources_restreintes_rbac', indique simplement que le profil "
    "connecte n'a pas les droits d'acces a ce domaine. Ne mentionne pas d'IDs techniques bruts."
)


@dataclass(frozen=True)
class CatalogIntent:
    """Filtres extraits d'une requete en langage naturel pour interroger le catalogue GraphQL."""

    category: str | None = None
    max_price_cents: int | None = None
    min_price_cents: int | None = None
    only_in_stock: bool = False
    search_term: str | None = None


@dataclass
class GroundedContext:
    """Donnees reelles collectees via l'API Gateway dans le perimetre RBAC du jeton actif."""

    summary: dict[str, Any] | None = None
    warehouses: list[dict[str, Any]] = field(default_factory=list)
    low_stock_count: int | None = None
    low_stock_top: list[dict[str, Any]] = field(default_factory=list)
    orders_stats: dict[str, Any] | None = None
    catalog_total: int | None = None
    catalog_products: list[dict[str, Any]] = field(default_factory=list)
    sources_used: list[str] = field(default_factory=list)
    restricted_sources: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AssistantReply:
    """Reponse finale affichee dans l'onglet Assistant IA."""

    answer: str
    mode: Literal["gemini", "local"]
    model_used: str | None
    sources_used: tuple[str, ...]
    restricted_sources: tuple[str, ...]
    matched_products: list[dict[str, Any]] = field(default_factory=list)
    fallback_reason: str | None = None
    latency_seconds: float = 0.0


def _normalize_ascii(text: str) -> str:
    """Normalise accents et casse pour une detection fiable des mots-cles francais."""
    replacements = str.maketrans("éèêëàâäîïôöùûüç", "eeeeaaaiioouuuc")
    return text.lower().translate(replacements)


def parse_catalog_intent(question: str) -> CatalogIntent:
    """Extrait categorie, budget et disponibilite depuis une question en francais naturel."""
    norm = _normalize_ascii(question)

    detected_category: str | None = None
    for cat_code, keywords in CATEGORY_KEYWORDS:
        if any(re.search(rf"\b{re.escape(kw)}\b", norm) for kw in keywords):
            detected_category = cat_code
            break

    max_price_cents: int | None = None
    min_price_cents: int | None = None

    between = re.search(r"entre\s+(\d+)\s*(?:eur|euros|€)?\s*et\s+(\d+)", norm)
    if between:
        low_val, high_val = int(between.group(1)), int(between.group(2))
        min_price_cents = min(low_val, high_val) * 100
        max_price_cents = max(low_val, high_val) * 100
    else:
        max_match = re.search(r"(?:moins de|inferieur a|sous|max(?:imum)?|budget(?:\s+de)?|<)\s*(\d+)", norm)
        if max_match:
            max_price_cents = int(max_match.group(1)) * 100
        min_match = re.search(r"(?:plus de|superieur a|au[- ]dessus de|min(?:imum)?|>)\s*(\d+)", norm)
        if min_match:
            min_price_cents = int(min_match.group(1)) * 100

    only_in_stock = bool(re.search(r"\b(en stock|disponible|disponibles)\b", norm))

    # Si aucune categorie reconnue mais un nom de modele IKEA en majuscules (ex. KALLAX, BILLY), on le recherche.
    search_term: str | None = None
    quoted = re.search(r'["«]([^"»]{2,40})["»]', question)
    if quoted:
        search_term = quoted.group(1).strip()
    elif detected_category is None:
        ignored = {"EUR", "KPI", "KPIS", "RBAC"}
        upper_tokens = [tok for tok in re.findall(r"\b[A-Z]{3,}\b", question) if tok not in ignored]
        if upper_tokens:
            search_term = upper_tokens[0]

    return CatalogIntent(
        category=detected_category,
        max_price_cents=max_price_cents,
        min_price_cents=min_price_cents,
        only_in_stock=only_in_stock,
        search_term=search_term,
    )


def detect_domains(question: str, catalog_intent: CatalogIntent) -> set[str]:
    """Determine quels microservices interroger pour repondre sans appels inutiles."""
    norm = _normalize_ascii(question)
    domains: set[str] = set()

    logistics_terms = ("entrepot", "saturation", "logistique", "rupture", "stock", "critique")
    is_logistics_question = any(w in norm for w in logistics_terms)
    has_explicit_catalog_filter = (
        catalog_intent.category is not None
        or catalog_intent.max_price_cents is not None
        or catalog_intent.min_price_cents is not None
        or catalog_intent.search_term is not None
        or catalog_intent.only_in_stock
        or any(w in norm for w in ("catalogue", "meuble", "prix", "tarif", "promo"))
    )

    if has_explicit_catalog_filter or ("produit" in norm and not is_logistics_question):
        domains.add("catalog")

    if any(w in norm for w in ("commande", "paiement", "echec", "panier", "refus", "vente", "chiffre")):
        domains.add("orders")
        domains.add("overview")

    if is_logistics_question:
        domains.add("logistics")

    if any(w in norm for w in ("resume", "briefing", "urgence", "jour", "kpi", "sante", "global", "alerte", "bilan")):
        domains.update({"overview", "logistics", "orders"})

    return domains or {"overview", "logistics"}


def gather_grounded_context(client: GatewayClient, question: str) -> GroundedContext:
    """Interroge les APIs autorisees par le JWT courant pour ancrer la reponse sur des faits reels."""
    intent = parse_catalog_intent(question)
    domains = detect_domains(question, intent)
    ctx = GroundedContext()

    if "overview" in domains:
        res = client.get_dashboard_summary()
        if res.ok:
            m = parse_dashboard_summary(res.data)
            ctx.summary = {
                "commandes_du_jour": m.orders_today,
                "commandes_payees": m.paid_orders_today,
                "chiffre_affaires": format_eur(m.revenue_cents_today),
                "panier_moyen": format_eur(m.avg_basket_cents),
                "taux_echec_paiement_pct": m.payment_failure_rate_pct,
                "alertes_actives": len(m.alerts),
                "top_categories": m.top_categories_last_hour[:5],
            }
            ctx.sources_used.append("Vue d'ensemble temps réel")
        elif res.status_code == 403:
            ctx.restricted_sources.append("Vue d'ensemble temps réel")

    if "logistics" in domains:
        wh_res = client.get_warehouses_fill_rate()
        if wh_res.ok and isinstance(wh_res.data, list):
            ctx.warehouses = [
                {
                    "nom": wh.get("name"),
                    "ville": wh.get("city"),
                    "occupation_pct": round(float(wh.get("fill_pct", 0.0) or 0.0), 1),
                    "statut": wh.get("status"),
                }
                for wh in wh_res.data
            ]
            ctx.sources_used.append("Entrepôts (Logistique)")
        elif wh_res.status_code == 403:
            ctx.restricted_sources.append("Entrepôts (Logistique)")

        low_res = client.get_low_stock()
        if low_res.ok and isinstance(low_res.data, list):
            ctx.low_stock_count = len(low_res.data)
            top_raw = low_res.data[:8]
            pids = [int(r.get("product_id", 0) or 0) for r in top_raw]
            names = fetch_product_names_by_ids(client, pids)
            ctx.low_stock_top = [
                {
                    "produit": names.get(int(r.get("product_id", 0) or 0), "Article du catalogue"),
                    "stock_disponible": int(r.get("available", 0) or 0),
                    "seuil": int(r.get("threshold", 0) or 0),
                }
                for r in top_raw
            ]
            ctx.sources_used.append("Ruptures de stock")
        elif low_res.status_code == 403:
            ctx.restricted_sources.append("Ruptures de stock")

    if "orders" in domains:
        ord_res = client.list_orders(limit=50)
        if ord_res.ok and isinstance(ord_res.data, list):
            orders = ord_res.data
            paid = [o for o in orders if o.get("status") == "PAID"]
            failed = [o for o in orders if o.get("status") == "PAYMENT_FAILED"]
            cancelled = [o for o in orders if o.get("status") == "CANCELLED"]
            rev = sum(int(o.get("total_cents", 0) or 0) for o in paid)
            ctx.orders_stats = {
                "echantillon_commandes": len(orders),
                "payees": len(paid),
                "paiements_refuses": len(failed),
                "annulees": len(cancelled),
                "montant_encaisse": format_eur(rev),
            }
            ctx.sources_used.append("Commandes récentes")
        elif ord_res.status_code == 403:
            ctx.restricted_sources.append("Commandes récentes")

    if "catalog" in domains:
        gql_filter: dict[str, Any] = {"status": "ACTIVE"}
        if intent.category:
            gql_filter["category"] = intent.category
        if intent.max_price_cents is not None:
            gql_filter["maxPriceCents"] = intent.max_price_cents
        if intent.min_price_cents is not None:
            gql_filter["minPriceCents"] = intent.min_price_cents
        if intent.search_term:
            gql_filter["search"] = intent.search_term

        cat_res = client.query_catalog(
            ASSISTANT_PRODUCTS_QUERY,
            variables={"filter": gql_filter, "limit": 8},
        )
        if cat_res.ok:
            page = ((cat_res.data or {}).get("data") or {}).get("products") or {}
            items = page.get("items") or []
            ctx.catalog_total = int(page.get("totalCount", 0) or 0)
            pids = [int(it["productId"]) for it in items if it.get("productId") is not None]
            stocks = fetch_stock_totals_by_ids(client, pids) if pids else {}
            enriched = []
            for it in items:
                pid = int(it.get("productId", 0) or 0)
                stock_qty = stocks.get(pid)
                if intent.only_in_stock and (stock_qty is None or stock_qty <= 0):
                    continue
                enriched.append(
                    {
                        "nom": it.get("name"),
                        "type": it.get("productType"),
                        "categorie": format_category_label(it.get("category")),
                        "prix": format_eur(int(it.get("priceCents", 0) or 0)),
                        "stock_disponible": stock_qty,
                    }
                )
            ctx.catalog_products = enriched
            ctx.sources_used.append("Catalogue & Stock")
        elif cat_res.status_code == 403:
            ctx.restricted_sources.append("Catalogue")

    return ctx


def _serialize_context(ctx: GroundedContext) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "sources_consultees": ctx.sources_used,
        "sources_restreintes_rbac": ctx.restricted_sources,
    }
    if ctx.summary is not None:
        payload["vue_ensemble_jour"] = ctx.summary
    if ctx.warehouses:
        payload["entrepots"] = ctx.warehouses
    if ctx.low_stock_count is not None:
        payload["ruptures_stock"] = {"total": ctx.low_stock_count, "prioritaires": ctx.low_stock_top}
    if ctx.orders_stats is not None:
        payload["commandes_recentes"] = ctx.orders_stats
    if ctx.catalog_total is not None:
        payload["catalogue_resultats"] = {"total_correspondants": ctx.catalog_total, "apercu": ctx.catalog_products}
    return payload


def call_gemini(
    *,
    question: str,
    context_payload: dict[str, Any],
    api_key: str,
    model: str = DEFAULT_GEMINI_MODEL,
    history: list[dict[str, str]] | None = None,
    timeout_seconds: float = 15.0,
    http_client: httpx.Client | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Appelle l'API REST Gemini (x-goog-api-key) avec historique court et retourne (texte, modele, erreur)."""
    candidate_models = [model]
    if not model.endswith("-preview"):
        candidate_models.append(f"{model}-preview")

    contents: list[dict[str, Any]] = []
    for past in (history or [])[-4:]:
        role = "model" if past.get("role") == "assistant" else "user"
        text_val = str(past.get("content", "")).strip()
        if text_val:
            contents.append({"role": role, "parts": [{"text": text_val[:800]}]})

    prompt = (
        f"Question utilisateur : {question}\n\n"
        f"Contexte JSON temps reel (sources autorisees par RBAC) :\n"
        f"{json.dumps(context_payload, ensure_ascii=False, indent=2)}"
    )
    contents.append({"role": "user", "parts": [{"text": prompt}]})
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 750},
    }
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

    last_error = "Réponse vide de Gemini."
    for candidate in candidate_models:
        url = f"{GEMINI_API_BASE}/{candidate}:generateContent"
        # Intercepte pannes reseau ou timeouts pour basculer proprement vers le mode local.
        try:
            if http_client is not None:
                resp = http_client.post(url, json=body, headers=headers, timeout=timeout_seconds)
            else:
                resp = httpx.post(url, json=body, headers=headers, timeout=timeout_seconds)
        except httpx.RequestError as exc:
            logger.warning("Gemini request error on model %s: %s", candidate, exc)
            return None, None, "Service IA externe indisponible (synthèse directe utilisée)."

        if resp.status_code == 404 and candidate != candidate_models[-1]:
            logger.info("Gemini model %s returned 404, trying fallback %s", candidate, candidate_models[-1])
            continue

        if resp.status_code == 200:
            # Extrait le texte de la premiere reponse candidate sans planter sur schema inattendu.
            try:
                data = resp.json()
                parts = data["candidates"][0]["content"]["parts"]
                text = "\n".join(str(p.get("text", "")) for p in parts if p.get("text")).strip()
                if text:
                    return text, candidate, None
            except (KeyError, IndexError, ValueError, TypeError):
                last_error = "Réponse IA externe inattendue."
                break
        elif resp.status_code in (401, 403):
            return None, None, "Service IA externe non autorisé (synthèse directe utilisée)."
        elif resp.status_code == 429:
            return None, None, "Service IA externe temporairement saturé (synthèse directe utilisée)."
        else:
            last_error = "Service IA externe momentanément indisponible (synthèse directe utilisée)."
            break

    return None, None, last_error


def build_local_answer(question: str, ctx: GroundedContext) -> str:
    """Genere une synthese analytique deterministe en francais a partir du contexte reel."""
    sections: list[str] = []

    if ctx.summary is not None:
        s = ctx.summary
        sections.append(
            f"**Activité du jour** : **{s['commandes_du_jour']}** commandes "
            f"(**{s['commandes_payees']}** payées), chiffre d'affaires de **{s['chiffre_affaires']}**, "
            f"panier moyen de **{s['panier_moyen']}**, taux d'échec paiement de **{s['taux_echec_paiement_pct']} %** "
            f"et **{s['alertes_actives']}** alerte(s) temps réel."
        )

    if ctx.orders_stats is not None:
        o = ctx.orders_stats
        sections.append(
            f"**Commandes récentes (échantillon de {o['echantillon_commandes']})** : "
            f"**{o['payees']}** payées ({o['montant_encaisse']}), "
            f"**{o['paiements_refuses']}** paiements refusés et **{o['annulees']}** annulées."
        )

    if ctx.warehouses:
        saturated = [w for w in ctx.warehouses if w["occupation_pct"] >= 90.0]
        top_wh = max(ctx.warehouses, key=lambda w: w["occupation_pct"])
        if saturated:
            sat_names = ", ".join(f"{w['nom']} ({w['occupation_pct']} %)" for w in saturated)
            sections.append(f"**Logistique — Alerte saturation (>= 90 %)** : {sat_names}.")
        else:
            sections.append(
                f"**Logistique** : aucun entrepôt en saturation critique. "
                f"Le plus chargé est **{top_wh['nom']}** ({top_wh['occupation_pct']} %)."
            )

    if ctx.low_stock_count is not None:
        if ctx.low_stock_count == 0:
            sections.append("**Stocks** : aucun produit en situation de rupture critique.")
        else:
            top_names = ", ".join(
                f"**{p['produit']}** (dispo : {p['stock_disponible']})" for p in ctx.low_stock_top[:5]
            )
            sections.append(
                f"**Ruptures de stock** : **{ctx.low_stock_count}** produit(s) sous le seuil d'alerte, "
                f"dont {top_names}."
            )

    if ctx.catalog_total is not None:
        if ctx.catalog_products:
            bullets = "\n".join(
                f"- **{p['nom']}** ({p['categorie']}) — **{p['prix']}** "
                f"({'stock : ' + str(p['stock_disponible']) if p['stock_disponible'] is not None else 'stock N/A'})"
                for p in ctx.catalog_products[:6]
            )
            sections.append(
                f"**Catalogue ({ctx.catalog_total} résultat(s) trouvé(s))** :\n{bullets}"
            )
        else:
            sections.append("**Catalogue** : aucun produit actif ne correspond exactement à vos critères.")

    if ctx.restricted_sources:
        restricted = ", ".join(ctx.restricted_sources)
        sections.append(
            f"*Information : votre profil actuel ne dispose pas d'accès en lecture sur : {restricted}.*"
        )

    if not sections:
        return (
            "Aucune donnée exploitable n'a pu être récupérée pour cette question. "
            "Vérifiez votre connexion ou reformulez (ex. *« Résume les urgences du jour »*)."
        )
    return "\n\n".join(sections)


def answer_question(
    client: GatewayClient,
    question: str,
    *,
    gemini_api_key: str | None = None,
    gemini_model: str = DEFAULT_GEMINI_MODEL,
    history: list[dict[str, str]] | None = None,
    gemini_http_client: httpx.Client | None = None,
) -> AssistantReply:
    """Orchestre la collecte RBAC des donnees puis la generation Gemini (ou repli local)."""
    started = time.perf_counter()
    ctx = gather_grounded_context(client, question)
    payload = _serialize_context(ctx)

    cleaned_key = (gemini_api_key or "").strip()
    if cleaned_key:
        text, used_model, err = call_gemini(
            question=question,
            context_payload=payload,
            api_key=cleaned_key,
            model=gemini_model,
            history=history,
            http_client=gemini_http_client,
        )
        elapsed = round(time.perf_counter() - started, 2)
        if text:
            return AssistantReply(
                answer=text,
                mode="gemini",
                model_used=used_model,
                sources_used=tuple(ctx.sources_used),
                restricted_sources=tuple(ctx.restricted_sources),
                matched_products=ctx.catalog_products,
                latency_seconds=elapsed,
            )
        return AssistantReply(
            answer=build_local_answer(question, ctx),
            mode="local",
            model_used=None,
            sources_used=tuple(ctx.sources_used),
            restricted_sources=tuple(ctx.restricted_sources),
            matched_products=ctx.catalog_products,
            fallback_reason=err,
            latency_seconds=elapsed,
        )

    elapsed = round(time.perf_counter() - started, 2)
    return AssistantReply(
        answer=build_local_answer(question, ctx),
        mode="local",
        model_used=None,
        sources_used=tuple(ctx.sources_used),
        restricted_sources=tuple(ctx.restricted_sources),
        matched_products=ctx.catalog_products,
        latency_seconds=elapsed,
    )
