/* ============================================================================
 * VETTRYX Hub — Configuração do Tailwind CSS CDN
 * Caminho: static/js/tailwind-config.js
 * Estende as cores semânticas para apontarem para os tokens var(--brand-*).
 * ============================================================================ */

if (typeof tailwind !== "undefined") {
  tailwind.config = {
    darkMode: ["selector", '[data-theme="dark"]'],
    theme: {
      extend: {
        colors: {
          brand: {
            primary: "var(--brand-primary)",
            "primary-fg": "var(--brand-primary-fg)",
            accent: "var(--brand-accent)",
            "accent-fg": "var(--brand-accent-fg)",
            secondary: "var(--brand-secondary)",
            "secondary-fg": "var(--brand-secondary-fg)",
            surface: "var(--brand-surface)",
            muted: "var(--brand-muted)",
          },
        },
      },
    },
  };
}
