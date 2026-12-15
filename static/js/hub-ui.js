/* ============================================================================
 * VETTRYX Hub — Comportamentos de Interface (Alpine.js & Helpers)
 * Caminho: static/js/hub-ui.js
 * ============================================================================ */

(function () {
  const HEX_PATTERN = /^#[0-9A-Fa-f]{6}$/;
  const MAX_PALETTE_COLORS = 20;
  const DEFAULT_SURFACE_HEX = "#F0F8FF";
  const DEFAULT_MUTED_HEX = "#64748B";
  const SEMANTIC_ROLES = ["primary", "accent", "secondary", "surface", "muted"];
  const DEFAULT_PALETTE = [
    { name: "Primária", role: "primary", hex: "#023047" },
    { name: "Destaque", role: "accent", hex: "#39E74F" },
    { name: "Secundária", role: "secondary", hex: "#00C2FF" },
    { name: "Superfície", role: "surface", hex: DEFAULT_SURFACE_HEX },
    { name: "Neutra", role: "muted", hex: DEFAULT_MUTED_HEX },
  ];

  // --- Motor Matemático de Cores (espelha apps/common/color_engine.py) ---
  function safeHex(raw, fallback = "#023047") {
    const cleaned = String(raw || "").trim().toUpperCase();
    return HEX_PATTERN.test(cleaned) ? cleaned : fallback;
  }

  function hexToRgb(hex) {
    const clean = safeHex(hex);
    return [
      parseInt(clean.slice(1, 3), 16),
      parseInt(clean.slice(3, 5), 16),
      parseInt(clean.slice(5, 7), 16),
    ];
  }

  function rgbToHex(r, g, b) {
    const clamp = (v) => Math.max(0, Math.min(255, Math.round(v)));
    return (
      "#" +
      [clamp(r), clamp(g), clamp(b)]
        .map((c) => c.toString(16).padStart(2, "0"))
        .join("")
        .toUpperCase()
    );
  }

  function relativeLuminance(hex) {
    const [r, g, b] = hexToRgb(hex).map((ch) => {
      const c = ch / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function mixWithWhite([r, g, b], factor) {
    return rgbToHex(r + (255 - r) * factor, g + (255 - g) * factor, b + (255 - b) * factor);
  }

  function mixWithBlack([r, g, b], factor) {
    const scale = 1 - factor;
    return rgbToHex(r * scale, g * scale, b * scale);
  }

  function rgbToHsl(r, g, b) {
    r /= 255;
    g /= 255;
    b /= 255;
    const max = Math.max(r, g, b);
    const min = Math.min(r, g, b);
    let h = 0;
    let s = 0;
    const l = (max + min) / 2;
    if (max !== min) {
      const d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
      else if (max === g) h = (b - r) / d + 2;
      else h = (r - g) / d + 4;
      h /= 6;
    }
    return [h, l, s];
  }

  function hslToRgb(h, l, s) {
    if (s === 0) {
      const v = Math.round(l * 255);
      return [v, v, v];
    }
    const hue2rgb = (p, q, t) => {
      let tt = t;
      if (tt < 0) tt += 1;
      if (tt > 1) tt -= 1;
      if (tt < 1 / 6) return p + (q - p) * 6 * tt;
      if (tt < 1 / 2) return q;
      if (tt < 2 / 3) return p + (q - p) * (2 / 3 - tt) * 6;
      return p;
    };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;
    return [
      hue2rgb(p, q, h + 1 / 3) * 255,
      hue2rgb(p, q, h) * 255,
      hue2rgb(p, q, h - 1 / 3) * 255,
    ];
  }

  function deriveShiftedColor(baseHex, hueShiftDeg, minL = 0.45) {
    const [r, g, b] = hexToRgb(baseHex);
    const [h, l, s] = rgbToHsl(r, g, b);
    const nh = (h + hueShiftDeg / 360) % 1;
    const nl = Math.max(minL, Math.min(0.62, l + 0.22));
    const ns = Math.max(0.55, Math.min(0.92, s || 0.7));
    const [nr, ng, nb] = hslToRgb(nh, nl, ns);
    return rgbToHex(nr, ng, nb);
  }

  function generateOfficeVariations(baseHex) {
    const clean = safeHex(baseHex);
    const rgb = hexToRgb(clean);
    const lum = relativeLuminance(clean);
    let specs;

    if (lum > 0.85) {
      specs = [
        [100, "-5%", mixWithBlack(rgb, 0.05)],
        [200, "-15%", mixWithBlack(rgb, 0.15)],
        [300, "-25%", mixWithBlack(rgb, 0.25)],
        [500, "-35%", mixWithBlack(rgb, 0.35)],
        [700, "-50%", mixWithBlack(rgb, 0.5)],
      ];
    } else if (lum < 0.08) {
      specs = [
        [100, "+50%", mixWithWhite(rgb, 0.5)],
        [200, "+35%", mixWithWhite(rgb, 0.35)],
        [300, "+25%", mixWithWhite(rgb, 0.25)],
        [500, "+15%", mixWithWhite(rgb, 0.15)],
        [700, "+5%", mixWithWhite(rgb, 0.05)],
      ];
    } else {
      specs = [
        [100, "+80%", mixWithWhite(rgb, 0.8)],
        [200, "+60%", mixWithWhite(rgb, 0.6)],
        [300, "+40%", mixWithWhite(rgb, 0.4)],
        [500, "-25%", mixWithBlack(rgb, 0.25)],
        [700, "-50%", mixWithBlack(rgb, 0.5)],
      ];
    }

    return specs.map(([level, label, hex]) => ({
      level,
      label,
      hex,
      isLight: relativeLuminance(hex) >= 0.45,
    }));
  }

  function resolveSemanticTokens(palette) {
    const valid = palette.length ? palette : DEFAULT_PALETTE;
    const byRole = {};
    const used = new Set();

    valid.forEach((item, idx) => {
      if (SEMANTIC_ROLES.includes(item.role) && !byRole[item.role]) {
        byRole[item.role] = safeHex(item.hex);
        used.add(idx);
      }
    });

    const remaining = valid
      .filter((_, idx) => !used.has(idx))
      .map((item) => safeHex(item.hex));
    const popNext = () => (remaining.length ? remaining.shift() : null);

    const primary = byRole.primary || popNext() || safeHex(valid[0].hex);
    const accent = byRole.accent || popNext() || deriveShiftedColor(primary, 135, 0.48);
    const secondary = byRole.secondary || popNext() || deriveShiftedColor(primary, 35, 0.45);
    const surface = byRole.surface || popNext() || DEFAULT_SURFACE_HEX;
    const muted = byRole.muted || popNext() || DEFAULT_MUTED_HEX;

    return { primary, accent, secondary, surface, muted };
  }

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

    // Editor de Personalização White-Label Estilo Office (/settings/theme/)
    Alpine.data("vettryxThemeEditor", () => ({
      brandName: "",
      palette: [],
      copiedMessage: "",
      copiedTimer: null,
      maxColors: MAX_PALETTE_COLORS,
      roleOptions: [
        { value: "primary", label: "Primária" },
        { value: "accent", label: "Destaque" },
        { value: "secondary", label: "Secundária" },
        { value: "surface", label: "Superfície" },
        { value: "muted", label: "Neutra" },
        { value: "custom", label: "Personalizada" },
      ],
      init() {
        const d = this.$el.dataset;
        this.brandName = d.brandName || "VETTRYX Hub";
        try {
          const parsed = JSON.parse(d.initialPalette || "[]");
          this.palette =
            Array.isArray(parsed) && parsed.length
              ? parsed.map((item, idx) => ({
                  name: item.name || `Cor ${idx + 1}`,
                  role: item.role || "custom",
                  hex: safeHex(item.hex),
                }))
              : DEFAULT_PALETTE.map((item) => ({ ...item }));
        } catch {
          this.palette = DEFAULT_PALETTE.map((item) => ({ ...item }));
        }
        this.applyLivePreview();
      },
      get paletteJson() {
        return JSON.stringify(
          this.palette.map((item) => ({
            name: String(item.name || "").trim(),
            role: item.role || "custom",
            hex: String(item.hex || "").trim().toUpperCase(),
          }))
        );
      },
      get semanticTokens() {
        return resolveSemanticTokens(this.palette);
      },
      get matrixColumns() {
        return this.palette.map((item, idx) => {
          const cleanHex = safeHex(item.hex);
          const slot = idx + 1;
          return {
            name: item.name || `Cor ${slot}`,
            role: item.role || "custom",
            hex: cleanHex,
            isLight: relativeLuminance(cleanHex) >= 0.45,
            baseClass: `bg-brand-c${slot}`,
            variations: generateOfficeVariations(cleanHex).map((v, vIdx) => ({
              ...v,
              bgClass: `bg-brand-c${slot}-v${vIdx + 1}`,
            })),
          };
        });
      },
      addColor() {
        if (this.palette.length >= this.maxColors) return;
        const nextNum = this.palette.length + 1;
        this.palette.push({
          name: `Cor ${nextNum}`,
          role: "custom",
          hex: "#2563EB",
        });
        this.applyLivePreview();
      },
      removeColor(idx) {
        if (this.palette.length <= 1) return;
        this.palette.splice(idx, 1);
        this.applyLivePreview();
      },
      moveColor(idx, delta) {
        const target = idx + delta;
        if (target < 0 || target >= this.palette.length) return;
        const [moved] = this.palette.splice(idx, 1);
        this.palette.splice(target, 0, moved);
        this.applyLivePreview();
      },
      applyLivePreview() {
        const root = document.documentElement.style;
        const semantic = this.semanticTokens;

        SEMANTIC_ROLES.forEach((role) => {
          const hex = semantic[role];
          root.setProperty(`--brand-${role}`, hex);
          generateOfficeVariations(hex).forEach((v) => {
            root.setProperty(`--brand-${role}-${v.level}`, v.hex);
          });
        });

        this.palette.forEach((item, idx) => {
          const slot = idx + 1;
          const cleanHex = safeHex(item.hex);
          root.setProperty(`--brand-color-${slot}`, cleanHex);
          generateOfficeVariations(cleanHex).forEach((v) => {
            root.setProperty(`--brand-color-${slot}-${v.level}`, v.hex);
          });
        });
      },
      copySwatch(hex, label) {
        if (!hex) return;
        if (navigator.clipboard) {
          navigator.clipboard.writeText(hex).catch(() => {});
        }
        this.copiedMessage = `HEX ${hex} (${label}) copiado para a área de transferência!`;
        if (this.copiedTimer) window.clearTimeout(this.copiedTimer);
        this.copiedTimer = window.setTimeout(() => {
          this.copiedMessage = "";
        }, 2500);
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

    // Formulário de Módulo (/modules/new/ e /modules/<id>/edit/) — Hierarquia Core/Addon
    Alpine.data("vettryxModuleForm", () => ({
      coreTypeIds: [],
      coreModules: [],
      init() {
        try {
          this.coreTypeIds = JSON.parse(this.$el.dataset.coreTypeIds || "[]");
        } catch {
          this.coreTypeIds = [];
        }
        try {
          this.coreModules = JSON.parse(this.$el.dataset.coreModules || "[]");
        } catch {
          this.coreModules = [];
        }

        const typeSelect = this.$el.querySelector('[name="module_type"]');
        const platformSelect = this.$el.querySelector('[name="platform"]');
        if (typeSelect) typeSelect.addEventListener("change", () => this.sync());
        if (platformSelect) platformSelect.addEventListener("change", () => this.sync());
        this.sync();
      },
      sync() {
        const typeSelect = this.$el.querySelector('[name="module_type"]');
        const platformSelect = this.$el.querySelector('[name="platform"]');
        const parentSelect = this.$el.querySelector('[name="parent_core"]');
        const wrapper = this.$el.querySelector('[data-field-wrapper="parent_core"]');
        if (!parentSelect || !wrapper) return;

        const selectedType = String(typeSelect?.value || "");
        const selectedPlatform = String(platformSelect?.value || "");
        const isCore = Boolean(selectedType) && this.coreTypeIds.includes(selectedType);

        if (isCore) {
          parentSelect.value = "";
          parentSelect.disabled = true;
          wrapper.classList.add("hidden");
          return;
        }

        parentSelect.disabled = false;
        wrapper.classList.remove("hidden");

        const currentValue = String(parentSelect.value || "");
        const filtered = this.coreModules.filter(
          (item) => !selectedPlatform || item.platform_id === selectedPlatform
        );

        parentSelect.innerHTML = "";
        const emptyOpt = document.createElement("option");
        emptyOpt.value = "";
        emptyOpt.textContent = filtered.length
          ? "Selecione o Core Pai..."
          : "Nenhum Core disponível para esta plataforma";
        parentSelect.appendChild(emptyOpt);

        let stillValid = false;
        filtered.forEach((item) => {
          const opt = document.createElement("option");
          opt.value = item.id;
          opt.textContent = item.label;
          if (item.id === currentValue) {
            opt.selected = true;
            stillValid = true;
          }
          parentSelect.appendChild(opt);
        });

        if (!stillValid) {
          parentSelect.value = "";
        }
      },
    }));

    // Formulário de Licença (/licenses/new/ e /licenses/<uuid>/edit/) — Addons por Core Base
    Alpine.data("vettryxLicenseForm", () => ({
      init() {
        const coreSelect = this.$el.querySelector('[name="core_module"]');
        if (coreSelect) {
          coreSelect.addEventListener("change", () => this.sync());
        }
        this.sync();
      },
      sync() {
        const coreSelect = this.$el.querySelector('[name="core_module"]');
        const items = this.$el.querySelectorAll("[data-addon-item]");
        const emptyState = this.$el.querySelector("[data-addons-empty]");
        const selectedCoreId = String(coreSelect?.value || "");
        let visibleCount = 0;

        items.forEach((item) => {
          const matches = Boolean(selectedCoreId) && item.dataset.parentCoreId === selectedCoreId;
          if (matches) {
            item.classList.remove("hidden");
            visibleCount += 1;
          } else {
            item.classList.add("hidden");
            const checkbox = item.querySelector('input[type="checkbox"]');
            if (checkbox) checkbox.checked = false;
          }
        });

        if (emptyState) {
          if (visibleCount === 0) {
            emptyState.classList.remove("hidden");
          } else {
            emptyState.classList.add("hidden");
          }
        }
      },
    }));

    // Modal "Novidades da Atualização" (What's New) + Ack via POST /changelog/ack/
    function getCookieValue(name) {
      const cookies = document.cookie ? document.cookie.split(";") : [];
      for (const raw of cookies) {
        const trimmed = raw.trim();
        if (trimmed.startsWith(`${name}=`)) {
          return decodeURIComponent(trimmed.slice(name.length + 1));
        }
      }
      return "";
    }

    Alpine.data("vettryxWhatsNewModal", () => ({
      open: false,
      submitting: false,
      acknowledged: false,
      ackUrl: "",
      init() {
        const d = this.$el.dataset;
        this.ackUrl = d.ackUrl || "";
        this.open = d.autoOpen === "true";
      },
      openManual() {
        this.open = true;
      },
      closeWithoutAck() {
        this.open = false;
      },
      async acknowledge() {
        if (this.submitting) return;
        if (!this.ackUrl || this.acknowledged) {
          this.open = false;
          return;
        }
        this.submitting = true;
        try {
          await fetch(this.ackUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
              "X-CSRFToken": getCookieValue("csrftoken"),
              "X-Requested-With": "XMLHttpRequest",
            },
          });
          this.acknowledged = true;
          document.querySelectorAll("[data-unseen-dot]").forEach((dot) => {
            dot.classList.add("hidden");
          });
        } catch {
          // Fecha suavemente mesmo se houver falha transitória de rede
        } finally {
          this.submitting = false;
          this.open = false;
        }
      },
    }));

    // Gatilho na página /changelog/ para reabrir o pop-up da versão atual
    Alpine.data("vettryxWhatsNewTrigger", () => ({
      openModal() {
        window.dispatchEvent(new CustomEvent("vettryx-open-whats-new"));
      },
    }));

    // Busca automática de endereço por CEP no formulário de Clientes (/clients/)
    Alpine.data("vettryxCepLookup", () => ({
      loading: false,
      feedback: "",
      feedbackError: false,
      urlTemplate: "",
      init() {
        this.urlTemplate = this.$el.dataset.cepUrlTemplate || "";
      },
      async lookup() {
        if (this.loading || !this.urlTemplate) return;
        const cepInput = this.$el.querySelector('[name="cep"]');
        if (!cepInput) return;

        const digits = (cepInput.value || "").replace(/\D/g, "");
        if (digits.length !== 8) {
          this.feedback = "Informe um CEP com 8 dígitos numéricos.";
          this.feedbackError = true;
          return;
        }

        this.loading = true;
        this.feedback = "";
        this.feedbackError = false;

        try {
          const url = this.urlTemplate.replace("00000000", digits);
          const response = await fetch(url, {
            credentials: "same-origin",
            headers: { "X-Requested-With": "XMLHttpRequest" },
          });
          const data = await response.json().catch(() => ({}));
          if (!response.ok) {
            throw new Error(data.detail || "CEP não encontrado.");
          }

          const fieldMap = {
            street: data.street,
            neighborhood: data.neighborhood,
            city: data.city,
            state: data.state,
          };
          Object.entries(fieldMap).forEach(([fieldName, value]) => {
            const input = this.$el.querySelector(`[name="${fieldName}"]`);
            if (input && value) input.value = value;
          });
          this.feedback = "Endereço preenchido automaticamente via ViaCEP.";
          this.feedbackError = false;
        } catch (err) {
          this.feedback = err?.message || "Falha ao consultar CEP.";
          this.feedbackError = true;
        } finally {
          this.loading = false;
        }
      },
    }));
  });
})();
