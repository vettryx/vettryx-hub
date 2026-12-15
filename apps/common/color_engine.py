"""
==============================================================================
Módulo: Motor Matemático de Cores & Variações Estilo Office (Color Engine)
Caminho: apps/common/color_engine.py
==============================================================================

Módulo independente (sem acoplamento a models do Django) para normalização HEX,
cálculo de luminância relativa WCAG, geração de matriz tonal de 5 variações
inspirada na grade "Cores do Tema" do Microsoft Office e derivação de Design
Tokens CSS/JSON (compatível com VETTRYX Hub e VETTRYX OS).
"""

from __future__ import annotations

import colorsys
import copy
import re
from typing import Any

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

MIN_PALETTE_COLORS = 1
MAX_PALETTE_COLORS = 20

VERY_LIGHT_LUMINANCE = 0.85
VERY_DARK_LUMINANCE = 0.08
LIGHT_INK_LUMINANCE = 0.45
SRGB_LINEAR_THRESHOLD = 0.03928

SEMANTIC_ROLES = ("primary", "accent", "secondary", "surface", "muted")
DEFAULT_SURFACE_HEX = "#F0F8FF"
DEFAULT_MUTED_HEX = "#64748B"

VARIATION_LEVELS = (100, 200, 300, 500, 700)

DEFAULT_VETTRYX_PALETTE: list[dict[str, str]] = [
    {"name": "Primária", "role": "primary", "hex": "#023047"},
    {"name": "Destaque", "role": "accent", "hex": "#39E74F"},
    {"name": "Secundária", "role": "secondary", "hex": "#00C2FF"},
    {"name": "Superfície", "role": "surface", "hex": DEFAULT_SURFACE_HEX},
    {"name": "Neutra", "role": "muted", "hex": DEFAULT_MUTED_HEX},
]


def get_default_palette() -> list[dict[str, str]]:
    """Retorna uma cópia mutável segura da paleta padrão oficial VETTRYX."""
    return copy.deepcopy(DEFAULT_VETTRYX_PALETTE)


def normalize_hex(value: str) -> str:
    """Valida e normaliza uma cor hexadecimal para o formato `#RRGGBB` maiúsculo."""
    if not isinstance(value, str):
        raise ValueError("A cor deve ser uma string no formato #RRGGBB.")
    cleaned = value.strip().upper()
    if not HEX_COLOR_RE.fullmatch(cleaned):
        raise ValueError(
            f"Cor hexadecimal inválida: '{value}'. Use o formato #RRGGBB (ex.: #023047)."
        )
    return cleaned


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Converte `#RRGGBB` em tupla RGB `(0..255, 0..255, 0..255)`."""
    normalized = normalize_hex(hex_color)
    return (
        int(normalized[1:3], 16),
        int(normalized[3:5], 16),
        int(normalized[5:7], 16),
    )


def rgb_to_hex(red: float, green: float, blue: float) -> str:
    """Converte canais RGB `(0..255)` em `#RRGGBB` maiúsculo."""
    r = max(0, min(255, round(red)))
    g = max(0, min(255, round(green)))
    b = max(0, min(255, round(blue)))
    return f"#{r:02X}{g:02X}{b:02X}"


def relative_luminance(hex_color: str) -> float:
    """Calcula a luminância relativa WCAG 2.1 no intervalo `[0.0, 1.0]`."""
    r, g, b = hex_to_rgb(hex_color)

    def _linearize(channel: int) -> float:
        c = channel / 255.0
        if c <= SRGB_LINEAR_THRESHOLD:
            return c / 12.92
        return ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def _mix_with_white(rgb: tuple[int, int, int], factor: float) -> str:
    return rgb_to_hex(
        rgb[0] + (255 - rgb[0]) * factor,
        rgb[1] + (255 - rgb[1]) * factor,
        rgb[2] + (255 - rgb[2]) * factor,
    )


def _mix_with_black(rgb: tuple[int, int, int], factor: float) -> str:
    scale = 1.0 - factor
    return rgb_to_hex(rgb[0] * scale, rgb[1] * scale, rgb[2] * scale)


def _derive_shifted_color(
    base_hex: str,
    *,
    hue_shift_degrees: float,
    min_lightness: float = 0.42,
    max_lightness: float = 0.62,
    min_saturation: float = 0.55,
) -> str:
    """Deriva uma cor complementar/secundária ajustando matiz e luminosidade em HLS."""
    r, g, b = hex_to_rgb(base_hex)
    hue, lightness, saturation = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    new_hue = (hue + hue_shift_degrees / 360.0) % 1.0
    new_lightness = max(min_lightness, min(max_lightness, lightness + 0.22))
    new_saturation = max(min_saturation, min(0.92, saturation or 0.7))
    nr, ng, nb = colorsys.hls_to_rgb(new_hue, new_lightness, new_saturation)
    return rgb_to_hex(nr * 255.0, ng * 255.0, nb * 255.0)


def generate_office_variations(base_hex: str) -> list[dict[str, Any]]:
    """
    Gera 5 variações tonais inspiradas na grade "Cores do Tema" do Microsoft Office,
    ordenadas do tom mais claro (`100`) ao mais escuro (`700`):
      - Cores muito claras (`L > 0.85`): `-5%`, `-15%`, `-25%`, `-35%`, `-50%`.
      - Cores muito escuras (`L < 0.08`): `+50%`, `+35%`, `+25%`, `+15%`, `+5%`.
      - Cores médias/cromáticas: `+80%`, `+60%`, `+40%`, `-25%`, `-50%`.
    """
    normalized = normalize_hex(base_hex)
    rgb = hex_to_rgb(normalized)
    lum = relative_luminance(normalized)

    if lum > VERY_LIGHT_LUMINANCE:
        specs = (
            (100, "-5%", _mix_with_black(rgb, 0.05)),
            (200, "-15%", _mix_with_black(rgb, 0.15)),
            (300, "-25%", _mix_with_black(rgb, 0.25)),
            (500, "-35%", _mix_with_black(rgb, 0.35)),
            (700, "-50%", _mix_with_black(rgb, 0.50)),
        )
    elif lum < VERY_DARK_LUMINANCE:
        specs = (
            (100, "+50%", _mix_with_white(rgb, 0.50)),
            (200, "+35%", _mix_with_white(rgb, 0.35)),
            (300, "+25%", _mix_with_white(rgb, 0.25)),
            (500, "+15%", _mix_with_white(rgb, 0.15)),
            (700, "+5%", _mix_with_white(rgb, 0.05)),
        )
    else:
        specs = (
            (100, "+80%", _mix_with_white(rgb, 0.80)),
            (200, "+60%", _mix_with_white(rgb, 0.60)),
            (300, "+40%", _mix_with_white(rgb, 0.40)),
            (500, "-25%", _mix_with_black(rgb, 0.25)),
            (700, "-50%", _mix_with_black(rgb, 0.50)),
        )

    return [
        {
            "level": level,
            "label": label,
            "hex": tone_hex,
            "is_light": relative_luminance(tone_hex) >= LIGHT_INK_LUMINANCE,
        }
        for level, label, tone_hex in specs
    ]


def validate_palette(palette: Any) -> list[dict[str, str]]:
    """
    Valida e normaliza uma lista de cores (1 a 20 itens).
    Cada item precisa ter `name` não vazio e `hex` válido (`#RRGGBB`).
    """
    if not isinstance(palette, list):
        raise ValueError("A paleta deve ser uma lista de cores.")

    if not (MIN_PALETTE_COLORS <= len(palette) <= MAX_PALETTE_COLORS):
        raise ValueError(
            f"A paleta deve conter entre {MIN_PALETTE_COLORS} e {MAX_PALETTE_COLORS} cores."
        )

    normalized_items: list[dict[str, str]] = []
    for idx, raw_item in enumerate(palette, start=1):
        if not isinstance(raw_item, dict):
            raise ValueError(f"Item #{idx} da paleta deve ser um objeto JSON.")

        name = str(raw_item.get("name") or "").strip()
        if not name:
            raise ValueError(f"A cor #{idx} da paleta precisa de um nome não vazio.")

        hex_value = normalize_hex(raw_item.get("hex", ""))
        raw_role = str(raw_item.get("role") or "").strip().lower()
        role = raw_role if raw_role in SEMANTIC_ROLES else "custom"

        normalized_items.append(
            {
                "name": name[:60],
                "role": role,
                "hex": hex_value,
            }
        )

    return normalized_items


def _resolve_semantic_tokens(normalized_palette: list[dict[str, str]]) -> dict[str, str]:
    """
    Resolve os 5 tokens semânticos globais (`primary`, `accent`, `secondary`,
    `surface`, `muted`) a partir de `role` ou posição na paleta, aplicando
    fallbacks automáticos seguros quando a paleta tiver menos de 5 cores.
    """
    by_role: dict[str, str] = {}
    used_indices: set[int] = set()

    for idx, item in enumerate(normalized_palette):
        role = item.get("role", "custom")
        if role in SEMANTIC_ROLES and role not in by_role:
            by_role[role] = item["hex"]
            used_indices.add(idx)

    remaining = [
        item["hex"] for idx, item in enumerate(normalized_palette) if idx not in used_indices
    ]

    def _pop_next() -> str | None:
        return remaining.pop(0) if remaining else None

    primary = by_role.get("primary") or _pop_next() or normalized_palette[0]["hex"]
    accent = (
        by_role.get("accent")
        or _pop_next()
        or _derive_shifted_color(primary, hue_shift_degrees=135.0, min_lightness=0.48)
    )
    secondary = (
        by_role.get("secondary")
        or _pop_next()
        or _derive_shifted_color(primary, hue_shift_degrees=35.0, min_lightness=0.45)
    )
    surface = by_role.get("surface") or _pop_next() or DEFAULT_SURFACE_HEX
    muted = by_role.get("muted") or _pop_next() or DEFAULT_MUTED_HEX

    return {
        "primary": primary,
        "accent": accent,
        "secondary": secondary,
        "surface": surface,
        "muted": muted,
    }


def build_theme_tokens(palette: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Constrói toda a árvore de tokens CSS e metadados a partir de uma paleta
    flexível de 1 a 20 cores.
    """
    normalized_palette = validate_palette(palette)
    semantic_tokens = _resolve_semantic_tokens(normalized_palette)

    css_variables: dict[str, str] = {}
    semantic_scales: dict[str, list[dict[str, Any]]] = {}

    for role in SEMANTIC_ROLES:
        role_hex = semantic_tokens[role]
        css_variables[f"--brand-{role}"] = role_hex
        scale = generate_office_variations(role_hex)
        enriched_scale = []
        for var in scale:
            var_name = f"--brand-{role}-{var['level']}"
            css_variables[var_name] = var["hex"]
            enriched_scale.append({**var, "css_var": var_name})
        semantic_scales[role] = enriched_scale

    enriched_palette: list[dict[str, Any]] = []
    utility_classes: list[tuple[str, str]] = []

    for idx, item in enumerate(normalized_palette, start=1):
        base_var = f"--brand-color-{idx}"
        base_class = f"bg-brand-c{idx}"
        css_variables[base_var] = item["hex"]
        utility_classes.append((f".{base_class}", f"var({base_var})"))

        variations = generate_office_variations(item["hex"])
        enriched_variations = []
        for v_idx, var in enumerate(variations, start=1):
            var_name = f"--brand-color-{idx}-{var['level']}"
            var_class = f"bg-brand-c{idx}-v{v_idx}"
            css_variables[var_name] = var["hex"]
            utility_classes.append((f".{var_class}", f"var({var_name})"))
            enriched_variations.append(
                {
                    **var,
                    "css_var": var_name,
                    "bg_class": var_class,
                }
            )

        enriched_palette.append(
            {
                "index": idx,
                "name": item["name"],
                "role": item["role"],
                "hex": item["hex"],
                "is_light": relative_luminance(item["hex"]) >= LIGHT_INK_LUMINANCE,
                "css_var": base_var,
                "bg_class": base_class,
                "variations": enriched_variations,
            }
        )

    return {
        "palette": enriched_palette,
        "semantic_tokens": semantic_tokens,
        "semantic_scales": semantic_scales,
        "css_variables": css_variables,
        "utility_classes": utility_classes,
    }


def render_theme_css(palette: list[dict[str, Any]]) -> str:
    """Renderiza o CSS completo para `/theme.css` (variáveis `:root` + classes utilitárias)."""
    tokens = build_theme_tokens(palette)
    lines = [":root {"]
    for var_name, hex_value in tokens["css_variables"].items():
        lines.append(f"  {var_name}: {hex_value};")
    lines.append("}")
    lines.append("")

    for selector, css_value in tokens["utility_classes"]:
        lines.append(f"{selector} {{ background-color: {css_value}; }}")

    return "\n".join(lines) + "\n"
