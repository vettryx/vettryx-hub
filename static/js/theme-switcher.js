/* ============================================================================
 * VETTRYX Hub — Controle de Tema Claro / Escuro
 * Caminho: static/js/theme-switcher.js
 * Lê localStorage com fallback em data-default-mode no elemento <html>.
 * ============================================================================ */

(function () {
  const STORAGE_KEY = "vettryx-theme-mode";

  function applyThemeMode(mode) {
    const isDark = mode === "dark";
    document.documentElement.classList.toggle("dark", isDark);
    document.documentElement.setAttribute("data-theme", isDark ? "dark" : "light");
    return isDark;
  }

  function resolveInitialMode() {
    const defaultMode = document.documentElement.dataset.defaultMode || "dark";
    return localStorage.getItem(STORAGE_KEY) || defaultMode;
  }

  // Aplica imediatamente ao carregar no <head> para evitar flash visual
  applyThemeMode(resolveInitialMode());

  document.addEventListener("alpine:init", () => {
    Alpine.data("vettryxShell", () => ({
      sidebarOpen: window.innerWidth >= 1024,
      mobileOpen: false,
      darkMode: document.documentElement.classList.contains("dark"),
      toggleTheme() {
        const nextMode = this.darkMode ? "light" : "dark";
        this.darkMode = applyThemeMode(nextMode);
        localStorage.setItem(STORAGE_KEY, nextMode);
      },
    }));

    Alpine.data("vettryxLogin", () => ({
      darkMode: document.documentElement.classList.contains("dark"),
      toggleTheme() {
        const nextMode = this.darkMode ? "light" : "dark";
        this.darkMode = applyThemeMode(nextMode);
        localStorage.setItem(STORAGE_KEY, nextMode);
      },
    }));
  });
})();
