/* ============================================================================
 * VETTRYX Hub — Comportamentos de Interface (Alpine.js & Helpers)
 * Caminho: static/js/hub-ui.js
 * ============================================================================ */

(function () {
  const HEX_PATTERN = /^#[0-9A-Fa-f]{6}$/;

  // Confirmação declarativa para formulários com data-confirm="..."
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (form instanceof HTMLFormElement && form.dataset.confirm) {
      if (!window.confirm(form.dataset.confirm)) {
        event.preventDefault();
      }
    }
  });

  document.addEventListener("alpine:init", () => {
    // Toasts com auto-dismiss
    Alpine.data("vettryxToast", () => ({
      show: true,
      init() {
        window.setTimeout(() => {
          this.show = false;
        }, 5000);
      },
    }));

    // Editor de Personalização White-Label (/settings/theme/)
    Alpine.data("vettryxThemeEditor", () => ({
      brandName: "",
      primary: "",
      accent: "",
      secondary: "",
      surface: "",
      muted: "",
      init() {
        const d = this.$el.dataset;
        this.brandName = d.brandName || "VETTRYX Hub";
        this.primary = d.primary || "#023047";
        this.accent = d.accent || "#39E74F";
        this.secondary = d.secondary || "#00C2FF";
        this.surface = d.surface || "#F0F8FF";
        this.muted = d.muted || "#64748B";
      },
      applyLivePreview() {
        const root = document.documentElement.style;
        if (HEX_PATTERN.test(this.primary)) root.setProperty("--brand-primary", this.primary);
        if (HEX_PATTERN.test(this.accent)) root.setProperty("--brand-accent", this.accent);
        if (HEX_PATTERN.test(this.secondary)) root.setProperty("--brand-secondary", this.secondary);
        if (HEX_PATTERN.test(this.surface)) root.setProperty("--brand-surface", this.surface);
        if (HEX_PATTERN.test(this.muted)) root.setProperty("--brand-muted", this.muted);
      },
    }));

    // Detalhe de Licença (/licenses/<uuid>/) — Copiar API Key + Modal de Rotação
    Alpine.data("vettryxLicenseDetail", () => ({
      apiKey: "",
      copied: false,
      showRotateModal: false,
      init() {
        this.apiKey = this.$el.dataset.apiKey || "";
      },
      copyApiKey() {
        if (!this.apiKey || !navigator.clipboard) return;
        navigator.clipboard.writeText(this.apiKey).then(() => {
          this.copied = true;
          window.setTimeout(() => {
            this.copied = false;
          }, 2200);
        });
      },
    }));

    // Campo de segredo mascarado com revelar/ocultar e cópia (ex.: API Key no Portal)
    Alpine.data("vettryxSecretBox", () => ({
      secret: "",
      revealed: false,
      copied: false,
      init() {
        this.secret = this.$el.dataset.secret || "";
      },
      get displayValue() {
        if (this.revealed) return this.secret;
        return "••••••••-••••-••••-••••-••••••••••••";
      },
      toggleReveal() {
        this.revealed = !this.revealed;
      },
      copy() {
        if (!this.secret || !navigator.clipboard) return;
        navigator.clipboard.writeText(this.secret).then(() => {
          this.copied = true;
          window.setTimeout(() => {
            this.copied = false;
          }, 2200);
        });
      },
    }));

    // Abas genéricas (ex.: Card "Conectar Aplicação" no detalhe de licença)
    Alpine.data("vettryxTabs", () => ({
      activeTab: "",
      init() {
        this.activeTab = this.$el.dataset.defaultTab || "";
      },
      select(tabName) {
        this.activeTab = tabName;
      },
      isActive(tabName) {
        return this.activeTab === tabName;
      },
    }));

    // Cópia genérica para área de transferência (ex.: SHA-256 em Releases)
    Alpine.data("vettryxCopyBox", () => ({
      copyText: "",
      copied: false,
      init() {
        this.copyText = this.$el.dataset.copyText || "";
      },
      copy() {
        if (!this.copyText || !navigator.clipboard) return;
        navigator.clipboard.writeText(this.copyText).then(() => {
          this.copied = true;
          window.setTimeout(() => {
            this.copied = false;
          }, 2200);
        });
      },
    }));

    // Drawer de Payload JSON de Telemetria (/telemetry/)
    Alpine.data("vettryxTelemetryViewer", () => ({
      drawerOpen: false,
      selectedLog: {
        level: "",
        site: "",
        module: "",
        date: "",
        message: "",
        payload: "{}",
      },
      openPayload(el) {
        this.selectedLog = {
          level: el.dataset.level || "",
          site: el.dataset.site || "",
          module: el.dataset.module || "",
          date: el.dataset.date || "",
          message: el.dataset.message || "",
          payload: el.dataset.payload || "{}",
        };
        this.drawerOpen = true;
      },
    }));
  });
})();
