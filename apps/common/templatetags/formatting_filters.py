"""
==============================================================================
Módulo: Filtros de Formatação Visual (Formatting Template Filters)
Caminho: apps/common/templatetags/formatting_filters.py
==============================================================================

Formata visualmente documentos (CPF/CNPJ), telefones (nacionais e internacionais)
e CEPs em listagens e telas de detalhe sem alterar os dados brutos persistidos.
"""

from __future__ import annotations

import re

from django import template

register = template.Library()

CPF_DIGITS = 11
CNPJ_DIGITS = 14
CEP_DIGITS = 8
BR_LANDLINE_DIGITS = 10
BR_MOBILE_DIGITS = 11
BR_DDI_MIN_DIGITS = 12
BR_DDI_MAX_DIGITS = 13
NANP_DIGITS = 11
INTL_MIN_GROUP_DIGITS = 9
INTL_SHORT_GROUP_DIGITS = 4


@register.filter(name="format_document")
def format_document(value, is_international: bool = False) -> str:
    """Formata CPF (000.000.000-00) ou CNPJ (00.000.000/0000-00); preserva documentos internacionais."""
    if not value:
        return ""
    raw = str(value).strip()
    if is_international or re.search(r"[A-Za-z]", raw):
        return raw
    digits = re.sub(r"\D", "", raw)
    if len(digits) == CPF_DIGITS:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    if len(digits) == CNPJ_DIGITS:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    return raw


@register.filter(name="format_cep")
def format_cep(value, is_international: bool = False) -> str:
    """Formata CEP brasileiro no padrão 00000-000; preserva códigos postais internacionais."""
    if not value:
        return ""
    raw = str(value).strip()
    if is_international or re.search(r"[A-Za-z]", raw):
        return raw
    digits = re.sub(r"\D", "", raw)
    if len(digits) == CEP_DIGITS and digits != "00000000":
        return f"{digits[:5]}-{digits[5:]}"
    return raw


def _format_br_local_phone(digits: str) -> str:
    if len(digits) == BR_LANDLINE_DIGITS:
        return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
    if len(digits) == BR_MOBILE_DIGITS:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    return digits


def _format_intl_phone(digits: str) -> str:
    if digits.startswith("1") and len(digits) == NANP_DIGITS:
        return f"+1 {digits[1:4]} {digits[4:7]}-{digits[7:]}"
    if len(digits) > INTL_MIN_GROUP_DIGITS:
        return f"+{digits[:2]} {digits[2:4]} {digits[4:9]}-{digits[9:]}"
    if len(digits) > INTL_SHORT_GROUP_DIGITS:
        return f"+{digits[:2]} {digits[2:4]} {digits[4:]}"
    return f"+{digits}"


@register.filter(name="format_phone")
def format_phone(value) -> str:
    """
    Formata telefones brasileiros ((00) 0000-0000 / (00) 00000-0000),
    incluindo valores armazenados com +55, e telefones internacionais (+CC ...).
    """
    if not value:
        return ""
    raw = str(value).strip()
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return raw

    if raw.startswith("+55") and BR_DDI_MIN_DIGITS <= len(digits) <= BR_DDI_MAX_DIGITS:
        return _format_br_local_phone(digits[2:])
    if raw.startswith("+"):
        return _format_intl_phone(digits)
    if len(digits) in (BR_LANDLINE_DIGITS, BR_MOBILE_DIGITS):
        return _format_br_local_phone(digits)
    return raw
