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
            accent: "var(--brand-accent)",
            secondary: "var(--brand-secondary)",
            surface: "var(--brand-surface)",
            muted: "var(--brand-muted)",
          },
        },
      },
    },
  };
}
