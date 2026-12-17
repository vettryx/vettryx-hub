"""Catálogo e consultas compartilhadas pelos gráficos e pelo detalhamento do painel."""

from collections import Counter
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from licenses.models import License, LicenseModulePermission
from modules.models import Module
from releases.models import ReleaseDownloadLog, parse_semver
from telemetry.models import TelemetryLog

CATALOG = {
    "module_adoption": ("Adoção por módulo", "horizontalBar"),
    "modules_by_platform": ("Módulos por plataforma", "doughnut"),
    "fleet_version_health": ("Versões da frota", "pie"),
    "release_downloads": ("Downloads de releases", "line"),
    "heartbeats_activity": ("Instâncias por último sinal", "line"),
    "telemetry_errors": ("Erros de telemetria", "bar"),
}
PERIODS = (7, 30, 90, 365)
CHARTS = ("bar", "horizontalBar", "line", "doughnut", "pie")


def validate_widgets(items):
    if not isinstance(items, list) or len(items) != len(CATALOG):
        return False
    remaining = set(CATALOG)
    for item in items:
        if not (
            isinstance(item, dict)
            and item.keys() == {"id", "enabled", "type", "days", "width"}
            and isinstance(item["id"], str)
            and item["id"] in remaining
            and isinstance(item["enabled"], bool)
            and item["type"] in CHARTS
            and type(item["days"]) is int
            and item["days"] in PERIODS
            and item["width"] in ("half", "full")
        ):
            return False
        remaining.remove(item["id"])
    return True


def widgets_for(config):
    items = config.get("widgets") if isinstance(config, dict) else None
    if not validate_widgets(items):
        items = [
            {"id": key, "enabled": True, "type": chart, "days": 30, "width": "half"}
            for key, (_, chart) in CATALOG.items()
        ]
    return [{**item, "title": CATALOG[item["id"]][0]} for item in items]


def fleet_status(instance, start):
    installed = (instance.installed_version or "").strip().lstrip("vV")
    if not instance.last_seen_at or instance.last_seen_at < start:
        return "Sem sinal no período"
    latest = instance.core_module.latest_release if instance.core_module_id else None
    if not installed or not latest:
        return "Sem referência"
    try:
        return (
            "Atualizada"
            if parse_semver(installed) >= parse_semver(latest.version)
            else "Desatualizada"
        )
    except ValueError:
        return "Versão inválida"


def inventory(metric, now, start):
    active = License.objects.filter(idle=False, client__idle=False).filter(
        Q(expiration_date__isnull=True) | Q(expiration_date__gte=now)
    )
    if metric == "modules_by_platform":
        modules = Module.objects.filter(idle=False, platform__idle=False)
        return ("Plataforma", "Módulo", "Slug"), modules.values_list(
            "platform__name", "name", "slug"
        )
    if metric == "module_adoption":
        permissions = LicenseModulePermission.objects.filter(
            license__in=active, module__idle=False, idle=False, is_enabled=True
        )
        return ("Módulo", "Cliente", "Instância"), permissions.values_list(
            "module__name", "license__client__name", "license__site_url"
        )
    instances = active.select_related("client", "core_module").prefetch_related(
        "core_module__releases"
    )
    return ("Situação", "Cliente", "Instância", "Versão"), (
        (fleet_status(obj, start), obj.client.name, obj.site_url, obj.installed_version)
        for obj in instances
    )


def events(metric, start, now):
    if metric == "release_downloads":
        downloads = ReleaseDownloadLog.objects.filter(downloaded_at__range=(start, now))
        return (
            "downloaded_at",
            ("Dia", "Hora", "Módulo", "Versão", "Cliente"),
            downloads.values_list(
                "downloaded_at",
                "release__module__name",
                "release__version",
                "license__client__name",
            ),
        )
    if metric == "heartbeats_activity":
        instances = License.objects.filter(
            idle=False, client__idle=False, last_seen_at__range=(start, now)
        )
        return (
            "last_seen_at",
            ("Dia", "Hora", "Cliente", "Instância"),
            instances.values_list("last_seen_at", "client__name", "site_url"),
        )
    errors = TelemetryLog.objects.filter(level="ERR", created_at__range=(start, now))
    return (
        "created_at",
        ("Dia", "Hora", "Evento", "Módulo", "Cliente"),
        errors.values_list("created_at", "pk", "module_slug", "license__client__name"),
    )


def dashboard_data(metric, days, now, label=None):
    """A primeira coluna identifica o segmento. Rótulo vazio seleciona todos os registros."""
    first = timezone.localdate(now) - timedelta(days=days - 1)
    start = timezone.make_aware(datetime.combine(first, time.min))
    daily = metric in ("release_downloads", "heartbeats_activity", "telemetry_errors")
    if daily:
        timestamp, titles, records = events(metric, start, now)
        if label is None:
            counts = Counter(
                timezone.localdate(ts)
                for ts in records.values_list(timestamp, flat=True).iterator()
            )
            dates = [first + timedelta(days=i) for i in range(days)]
            return {"labels": [d.isoformat() for d in dates], "values": [counts[d] for d in dates]}
        rows = (
            (timezone.localdate(ts).isoformat(), timezone.localtime(ts).strftime("%H:%M:%S"), *rest)
            for ts, *rest in records.iterator()
        )
    else:
        titles, rows = inventory(metric, now, start)
        if label is None:
            counts = Counter(row[0] for row in rows)
            labels = sorted(counts, key=lambda key: (-counts[key], key))
            return {"labels": labels, "values": [counts[key] for key in labels]}
    keys = [f"c{i}" for i in range(len(titles))]
    return {
        "columns": [{"key": key, "label": title} for key, title in zip(keys, titles, strict=True)],
        "rows": [dict(zip(keys, row, strict=True)) for row in rows if not label or row[0] == label],
    }
