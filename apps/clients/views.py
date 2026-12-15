"""
==============================================================================
Módulo: Visualizações Web de Clientes (Clients Views)
Caminho: apps/clients/views.py
==============================================================================
"""

import re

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
from django.db import transaction
from django.db.models import ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views import View

from clients.forms import ClientContactFormSet, ClientForm
from clients.models import CEP_LENGTH, Client

VIACEP_TIMEOUT_SECONDS = 5
HTTP_OK = 200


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
    """Endpoint interno autenticado `GET /clients/api/cep/<cep>/` com consulta ao ViaCEP."""

    def get(self, request, cep, *args, **kwargs):
        digits = re.sub(r"[^0-9]", "", cep or "")
        if len(digits) != CEP_LENGTH:
            return JsonResponse({"detail": "CEP inválido. Informe 8 dígitos numéricos."}, status=400)

        try:
            resp = requests.get(
                f"https://viacep.com.br/ws/{digits}/json/",
                timeout=VIACEP_TIMEOUT_SECONDS,
            )
            if resp.status_code != HTTP_OK:
                return JsonResponse(
                    {"detail": "Serviço ViaCEP indisponível no momento."}, status=502
                )
            data = resp.json()
        except (requests.RequestException, ValueError):
            return JsonResponse(
                {"detail": "Não foi possível consultar o CEP no ViaCEP."}, status=502
            )

        if not isinstance(data, dict) or data.get("erro"):
            return JsonResponse({"detail": "CEP não encontrado."}, status=404)

        return JsonResponse(
            {
                "cep": digits,
                "street": (data.get("logradouro") or "").strip(),
                "neighborhood": (data.get("bairro") or "").strip(),
                "city": (data.get("localidade") or "").strip(),
                "state": (data.get("uf") or "").strip().upper()[:2],
            }
        )
