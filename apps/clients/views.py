"""
==============================================================================
Módulo: Visualizações Web de Clientes (Clients Views)
Caminho: apps/clients/views.py
==============================================================================
"""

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
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views import View

from clients.forms import ClientContactFormSet, ClientForm
from clients.models import Client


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
