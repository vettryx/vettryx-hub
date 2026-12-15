"""
==============================================================================
Módulo: Visualizações Web de Clientes (Clients Views)
Caminho: apps/clients/views.py
==============================================================================
"""

import re
import unicodedata
from urllib.parse import quote

import requests
from common.views import (
    CommonCreateView,
    CommonDeleteView,
    CommonDetailView,
    CommonListView,
    CommonUpdateView,
    StaffRequiredMixin,
)
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views import View

from clients.forms import ClientContactFormSet, ClientForm
from clients.models import CEP_LENGTH, Client, ClientContact

ADDRESS_API_TIMEOUT_SECONDS = 5
VIACEP_ENRICH_TIMEOUT_SECONDS = 4
ADDRESS_SEARCH_MIN_CHARS = 3
ADDRESS_SEARCH_MAX_RESULTS = 6
UF_LENGTH = 2
ISO_BR_STATE_CODE_LEN = 5
HTTP_OK = 200
HTTP_NOT_FOUND = 404
INVALID_ZERO_CEP = "00000000"
NOMINATIM_USER_AGENT = "VETTRYX-Hub/0.16.0"

BRAZIL_STATE_TO_UF = {
    "acre": "AC",
    "alagoas": "AL",
    "amapa": "AP",
    "amazonas": "AM",
    "bahia": "BA",
    "ceara": "CE",
    "distrito federal": "DF",
    "espirito santo": "ES",
    "goias": "GO",
    "maranhao": "MA",
    "mato grosso": "MT",
    "mato grosso do sul": "MS",
    "minas gerais": "MG",
    "para": "PA",
    "paraiba": "PB",
    "parana": "PR",
    "pernambuco": "PE",
    "piaui": "PI",
    "rio de janeiro": "RJ",
    "rio grande do norte": "RN",
    "rio grande do sul": "RS",
    "rondonia": "RO",
    "roraima": "RR",
    "santa catarina": "SC",
    "sao paulo": "SP",
    "sergipe": "SE",
    "tocantins": "TO",
}


def _format_cep(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    # Extrai o primeiro CEP brasileiro válido mesmo quando Nominatim retorna intervalos (ex.: 30620-000:30620-999)
    match = re.search(r"\b(\d{5})-?(\d{3})\b", text)
    if match:
        digits = f"{match.group(1)}{match.group(2)}"
    else:
        digits = re.sub(r"\D", "", text)
    if len(digits) == CEP_LENGTH and digits != INVALID_ZERO_CEP:
        return f"{digits[:5]}-{digits[5:]}"
    return ""


def _normalize_ascii_lower(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.strip().lower()


def _resolve_uf_from_nominatim(address: dict) -> str:
    iso_code = (address.get("ISO3166-2-lvl4") or "").strip().upper()
    if iso_code.startswith("BR-") and len(iso_code) == ISO_BR_STATE_CODE_LEN:
        return iso_code[-2:]
    state_code = (address.get("state_code") or "").strip().upper()
    if len(state_code) == UF_LENGTH and state_code.isalpha():
        return state_code
    state_name = _normalize_ascii_lower(address.get("state") or "")
    if state_name in BRAZIL_STATE_TO_UF:
        return BRAZIL_STATE_TO_UF[state_name]
    if len(state_name) == UF_LENGTH and state_name.isalpha():
        return state_name.upper()
    return ""


def _build_address_label(item: dict, *, include_country: bool = False) -> str:
    street = item.get("street", "")
    neighborhood = item.get("neighborhood", "")
    city = item.get("city", "")
    state = item.get("state", "")
    cep = item.get("cep", "")
    country = item.get("country", "") if include_country else ""

    city_uf = f"{city}/{state}" if city and state else (city or state)
    location_parts = [part for part in (neighborhood, city_uf, country) if part]
    location_text = ", ".join(location_parts)
    if street and location_text:
        base = f"{street} — {location_text}"
    else:
        base = street or location_text
    if cep:
        prefix = "CEP " if not country or country.lower() == "brasil" else ""
        return f"{base} ({prefix}{cep})" if base else f"{prefix}{cep}"
    return base


def _lookup_cep_viacep(digits: str) -> tuple[str, dict | None]:
    try:
        resp = requests.get(
            f"https://viacep.com.br/ws/{digits}/json/",
            timeout=ADDRESS_API_TIMEOUT_SECONDS,
        )
        if resp.status_code != HTTP_OK:
            return "unavailable", None
        data = resp.json()
    except (requests.RequestException, ValueError):
        return "unavailable", None

    if not isinstance(data, dict):
        return "unavailable", None
    if data.get("erro"):
        return "not_found", None

    return "ok", {
        "cep": _format_cep(digits),
        "street": (data.get("logradouro") or "").strip(),
        "neighborhood": (data.get("bairro") or "").strip(),
        "city": (data.get("localidade") or "").strip(),
        "state": (data.get("uf") or "").strip().upper()[:2],
        "country": "Brasil",
    }


def _lookup_cep_brasilapi(digits: str) -> tuple[str, dict | None]:
    try:
        resp = requests.get(
            f"https://brasilapi.com.br/api/cep/v2/{digits}",
            timeout=ADDRESS_API_TIMEOUT_SECONDS,
        )
        if resp.status_code == HTTP_NOT_FOUND:
            return "not_found", None
        if resp.status_code != HTTP_OK:
            return "unavailable", None
        data = resp.json()
    except (requests.RequestException, ValueError):
        return "unavailable", None

    if not isinstance(data, dict):
        return "unavailable", None

    return "ok", {
        "cep": _format_cep(data.get("cep") or digits),
        "street": (data.get("street") or "").strip(),
        "neighborhood": (data.get("neighborhood") or "").strip(),
        "city": (data.get("city") or "").strip(),
        "state": (data.get("state") or "").strip().upper()[:2],
        "country": "Brasil",
    }


def _search_viacep_street(
    state: str,
    city: str,
    query: str,
    *,
    timeout: int = ADDRESS_API_TIMEOUT_SECONDS,
) -> list[dict]:
    results: list[dict] = []
    if len(state) != UF_LENGTH or len(city.strip()) < ADDRESS_SEARCH_MIN_CHARS or len(query.strip()) < ADDRESS_SEARCH_MIN_CHARS:
        return []
    try:
        url = (
            f"https://viacep.com.br/ws/{quote(state)}/{quote(city)}/"
            f"{quote(query)}/json/"
        )
        resp = requests.get(url, timeout=timeout)
        if resp.status_code != HTTP_OK:
            return []
        data = resp.json()
    except (requests.RequestException, ValueError):
        return []

    if not isinstance(data, list):
        return []

    for item in data:
        if not isinstance(item, dict):
            continue
        street = (item.get("logradouro") or "").strip()
        neighborhood = (item.get("bairro") or "").strip()
        city_val = (item.get("localidade") or "").strip()
        state_val = (item.get("uf") or "").strip().upper()[:2]
        cep_val = _format_cep(item.get("cep") or "")
        if not street and not cep_val:
            continue
        entry = {
            "cep": cep_val,
            "street": street,
            "neighborhood": neighborhood,
            "city": city_val,
            "state": state_val,
            "country": "Brasil",
        }
        entry["label"] = _build_address_label(entry)
        results.append(entry)
    return results


def _lookup_cep_with_fallback(digits: str) -> tuple[str, dict | None]:
    """Consulta CEP no ViaCEP com fallback automático para BrasilAPI v2."""
    status_code, payload = _lookup_cep_viacep(digits)
    if status_code in ("ok", "not_found"):
        return status_code, payload
    return _lookup_cep_brasilapi(digits)


def _enrich_address_by_cep(
    cep_val: str,
    street: str,
    neighborhood: str,
    city: str,
    state: str,
) -> tuple[str, str, str, str, str]:
    """
    Quando Nominatim devolve CEP de 8 dígitos mas omite bairro/cidade/logradouro/UF,
    complementa os campos faltantes automaticamente via ViaCEP/BrasilAPI.
    """
    digits = re.sub(r"\D", "", cep_val or "")
    if len(digits) != CEP_LENGTH or digits == INVALID_ZERO_CEP or (street and neighborhood and city and state):
        return cep_val, street, neighborhood, city, state

    status_code, enriched = _lookup_cep_with_fallback(digits)
    if status_code != "ok" or not enriched:
        return cep_val, street, neighborhood, city, state

    return (
        enriched.get("cep") or cep_val,
        street or enriched.get("street", ""),
        neighborhood or enriched.get("neighborhood", ""),
        city or enriched.get("city", ""),
        state or enriched.get("state", ""),
    )


def _enrich_brazil_address_via_viacep_street(
    state: str,
    city: str,
    street: str,
    *,
    cep_val: str,
    neighborhood: str,
) -> tuple[str, str, str]:
    """
    Quando um resultado do Nominatim no Brasil vem sem CEP ou sem bairro, consulta
    o ViaCEP por logradouro ({state}/{city}/{street}) para obter CEP oficial e bairro.
    """
    if (cep_val and neighborhood) or not (state and city and street):
        return cep_val, street, neighborhood

    matches = _search_viacep_street(
        state,
        city,
        street,
        timeout=VIACEP_ENRICH_TIMEOUT_SECONDS,
    )
    if not matches:
        return cep_val, street, neighborhood

    chosen = None
    norm_neigh = _normalize_ascii_lower(neighborhood)
    if norm_neigh:
        for cand in matches:
            if _normalize_ascii_lower(cand.get("neighborhood") or "") == norm_neigh and cand.get("cep"):
                chosen = cand
                break
    if chosen is None:
        chosen = next((cand for cand in matches if cand.get("cep")), matches[0])

    return (
        cep_val or chosen.get("cep", ""),
        street or chosen.get("street", ""),
        neighborhood or chosen.get("neighborhood", ""),
    )


def _parse_nominatim_item(item: dict, *, international: bool) -> dict | None:
    if not isinstance(item, dict):
        return None
    address = item.get("address") if isinstance(item.get("address"), dict) else {}
    street = (
        address.get("road")
        or address.get("street")
        or address.get("pedestrian")
        or address.get("footway")
        or address.get("square")
        or (item.get("display_name") or "").split(",")[0].strip()
        or ""
    ).strip()
    neighborhood = (
        address.get("suburb")
        or address.get("neighbourhood")
        or address.get("quarter")
        or address.get("residential")
        or address.get("city_district")
        or ""
    ).strip()
    city_val = (
        address.get("city")
        or address.get("town")
        or address.get("village")
        or address.get("municipality")
        or address.get("county")
        or ""
    ).strip()

    if international:
        state_val = (
            address.get("state") or address.get("region") or address.get("county") or ""
        ).strip()
        cep_val = (address.get("postcode") or "").strip()
        if cep_val in {"00000-000", INVALID_ZERO_CEP}:
            cep_val = ""
        country_val = (address.get("country") or "").strip()
    else:
        state_val = _resolve_uf_from_nominatim(address)
        cep_val = _format_cep(address.get("postcode") or "")
        country_val = "Brasil"
        cep_val, street, neighborhood, city_val, state_val = _enrich_address_by_cep(
            cep_val, street, neighborhood, city_val, state_val
        )
        if (not cep_val or not neighborhood) and len(state_val) == UF_LENGTH and city_val and street:
            cep_val, street, neighborhood = _enrich_brazil_address_via_viacep_street(
                state_val,
                city_val,
                street,
                cep_val=cep_val,
                neighborhood=neighborhood,
            )

    if not street and not city_val:
        return None

    entry = {
        "cep": cep_val,
        "street": street,
        "neighborhood": neighborhood,
        "city": city_val,
        "state": state_val,
        "country": country_val,
    }
    entry["label"] = _build_address_label(entry, include_country=international)
    return entry


def _search_nominatim_address(
    query: str,
    *,
    city: str = "",
    state: str = "",
    international: bool = False,
) -> list[dict]:
    search_parts = [part for part in (query, city, state) if part]
    params = {
        "format": "json",
        "addressdetails": "1",
        "limit": str(ADDRESS_SEARCH_MAX_RESULTS),
        "q": ", ".join(search_parts),
    }
    if not international:
        params["countrycodes"] = "br"

    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params=params,
            headers={"User-Agent": NOMINATIM_USER_AGENT},
            timeout=ADDRESS_API_TIMEOUT_SECONDS,
        )
        if resp.status_code != HTTP_OK:
            return []
        data = resp.json()
    except (requests.RequestException, ValueError):
        return []

    if not isinstance(data, list):
        return []

    results: list[dict] = []
    for item in data:
        parsed = _parse_nominatim_item(item, international=international)
        if parsed is not None:
            results.append(parsed)
    return results


class ClientListView(CommonListView):
    model = Client
    template_name = "clients/list.html"
    partial_template_name = "clients/partials/table.html"
    title = "Clientes"
    active_menu = "clients"
    allowed_ordering = ("uid", "name", "person_type", "idle")
    default_ordering = "name"
    search_config = [
        {
            "name": "q",
            "type": "text",
            "label": "Buscar",
            "fields": ["name", "fantasy_name", "cpf_cnpj", "uid"],
        },
        {"name": "person_type", "type": "select", "label": "Tipo"},
        {"name": "idle", "type": "boolean", "label": "Status"},
    ]

    def get_queryset(self):
        return super().get_queryset().prefetch_related("licenses")


class ClientDetailView(CommonDetailView):
    model = Client
    template_name = "clients/detail.html"
    active_menu = "clients"
    return_url = reverse_lazy("clients:list")

    def get_queryset(self):
        return Client.objects.prefetch_related(
            "contacts__contact_type",
            "licenses",
            "portal_users__user",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["onboarding_flash"] = self.request.session.pop(
            "portal_onboarding_flash", None
        )
        return context


class ClientCreateView(CommonCreateView):
    model = Client
    form_class = ClientForm
    template_name = "clients/form.html"
    title = "Novo Cliente"
    active_menu = "clients"
    return_url = reverse_lazy("clients:list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.POST:
            context["contact_formset"] = ClientContactFormSet(self.request.POST)
        else:
            context["contact_formset"] = ClientContactFormSet()
        return context

    def form_valid(self, form):
        context = self.get_context_data()
        contact_formset = context["contact_formset"]
        if not contact_formset.is_valid():
            return self.form_invalid(form)

        with transaction.atomic():
            self.object = form.save()
            contact_formset.instance = self.object
            contact_formset.save()

        messages.success(self.request, "Cliente cadastrado com sucesso!")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse("clients:detail", kwargs={"pk": self.object.pk})


class ClientUpdateView(CommonUpdateView):
    model = Client
    form_class = ClientForm
    template_name = "clients/form.html"
    title = "Editar Cliente"
    active_menu = "clients"
    return_url = reverse_lazy("clients:list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.POST:
            context["contact_formset"] = ClientContactFormSet(
                self.request.POST, instance=self.object
            )
        else:
            context["contact_formset"] = ClientContactFormSet(instance=self.object)
        return context

    def form_valid(self, form):
        context = self.get_context_data()
        contact_formset = context["contact_formset"]
        if not contact_formset.is_valid():
            return self.form_invalid(form)

        with transaction.atomic():
            self.object = form.save()
            contact_formset.instance = self.object
            contact_formset.save()

        messages.success(self.request, "Cliente atualizado com sucesso!")
        return redirect(self.get_success_url())

    def get_success_url(self):
        return reverse("clients:detail", kwargs={"pk": self.object.pk})


class ClientToggleIdleView(StaffRequiredMixin, View):
    """Alterna o estado lógico (Ativo/Inativo) de um cliente."""

    def post(self, request, pk, *args, **kwargs):
        client = get_object_or_404(Client, pk=pk)
        client.idle = not client.idle
        client.save(update_fields=["idle"])
        state_label = "inativado" if client.idle else "reativado"
        messages.success(request, f"Cliente {client.name} {state_label} com sucesso.")
        return redirect("clients:detail", pk=client.pk)


class ClientDeleteView(CommonDeleteView):
    model = Client
    title = "Excluir Cliente"
    active_menu = "clients"
    success_url = reverse_lazy("clients:list")
    return_url = reverse_lazy("clients:list")

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except ProtectedError:
            messages.error(
                self.request,
                "Não é possível excluir este cliente pois existem licenças vinculadas. "
                "Utilize a inativação lógica em vez de excluir.",
            )
            return redirect("clients:detail", pk=self.object.pk)


class ClientCepLookupView(StaffRequiredMixin, View):
    """
    Endpoint interno autenticado `GET /clients/api/cep/<cep>/` com consulta ao ViaCEP
    e fallback automático para BrasilAPI v2.
    """

    def get(self, request, cep, *args, **kwargs):
        digits = re.sub(r"\D", "", cep or "")
        if len(digits) != CEP_LENGTH or digits == INVALID_ZERO_CEP:
            return JsonResponse({"detail": "CEP inválido. Informe 8 dígitos numéricos."}, status=400)

        status_code, payload = _lookup_cep_with_fallback(digits)
        if status_code == "ok" and payload is not None:
            return JsonResponse(payload)
        if status_code == "not_found":
            return JsonResponse({"detail": "CEP não encontrado."}, status=404)

        return JsonResponse(
            {"detail": "Serviços de consulta de CEP indisponíveis no momento."}, status=502
        )


class ClientAddressSearchView(StaffRequiredMixin, View):
    """
    Endpoint interno autenticado `GET /clients/api/address-search/` para autocomplete
    bidirecional de endereço (ViaCEP + Nominatim/OpenStreetMap, Brasil e Internacional).
    """

    def get(self, request, *args, **kwargs):
        query = (request.GET.get("q") or "").strip()
        city = (request.GET.get("city") or "").strip()
        raw_state = (request.GET.get("state") or "").strip()
        international = (request.GET.get("international") or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        state = raw_state if international else raw_state.upper()[:2]

        if len(query) < ADDRESS_SEARCH_MIN_CHARS:
            return JsonResponse({"results": []})

        combined: list[dict] = []
        seen_keys: set[tuple[str, str, str, str, str]] = set()

        def _append_unique(items: list[dict]) -> None:
            for item in items:
                if len(combined) >= ADDRESS_SEARCH_MAX_RESULTS:
                    break
                dedupe_key = (
                    item.get("cep", ""),
                    (item.get("street") or "").lower(),
                    (item.get("neighborhood") or "").lower(),
                    (item.get("city") or "").lower(),
                    (item.get("state") or "").upper(),
                )
                if dedupe_key in seen_keys:
                    continue
                seen_keys.add(dedupe_key)
                combined.append(item)

        if (
            not international
            and len(state) == UF_LENGTH
            and state.isalpha()
            and len(city) >= ADDRESS_SEARCH_MIN_CHARS
        ):
            _append_unique(_search_viacep_street(state, city, query))

        if len(combined) < ADDRESS_SEARCH_MAX_RESULTS:
            _append_unique(
                _search_nominatim_address(
                    query,
                    city=city,
                    state=state,
                    international=international,
                )
            )

        return JsonResponse({"results": combined})


class ClientContactDeleteAPIView(LoginRequiredMixin, View):
    """
    Endpoint autenticado `POST /clients/<client_pk>/contacts/<contact_pk>/delete/`
    para remoção instantânea de contato adicional na ficha do cliente.
    """

    def post(self, request, client_pk, contact_pk, *args, **kwargs):
        if not request.user.is_staff:
            return JsonResponse({"detail": "Acesso restrito à equipe interna."}, status=403)

        contact = get_object_or_404(ClientContact, pk=contact_pk, client_id=client_pk)
        contact.delete()
        return JsonResponse({"status": "ok", "id": contact_pk})
