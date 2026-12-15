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

  // Helper compartilhado para sincronizar management form de contatos dinâmicos
  function syncContactsManagementForm(formEl) {
    if (!formEl) return;
    const container = formEl.querySelector("[data-contacts-container]");
    const totalInput = formEl.querySelector('input[name$="-TOTAL_FORMS"]');
    if (!container || !totalInput) return;

    const prefix =
      formEl.dataset.formsetPrefix ||
      totalInput.getAttribute("name").replace(/-TOTAL_FORMS$/, "");
    const escapedPrefix = prefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const attrRegex = new RegExp(`${escapedPrefix}-(\\d+|__prefix__)-`, "g");

    const rows = Array.from(container.querySelectorAll("[data-contact-row]"));
    let initialCount = 0;

    rows.forEach((row, idx) => {
      row.querySelectorAll("input, select, textarea, label").forEach((el) => {
        ["name", "id", "for"].forEach((attr) => {
          const val = el.getAttribute(attr);
          if (val && attrRegex.test(val)) {
            el.setAttribute(attr, val.replace(attrRegex, `${prefix}-${idx}-`));
          }
          attrRegex.lastIndex = 0;
        });
      });
      const idInput = row.querySelector(`input[name="${prefix}-${idx}-id"]`);
      if (idInput && idInput.value) {
        initialCount += 1;
      }
    });

    totalInput.value = String(rows.length);
    const initialInput = formEl.querySelector(`input[name="${prefix}-INITIAL_FORMS"]`);
    if (initialInput) initialInput.value = String(initialCount);
  }

  // Delegação global para "+ Adicionar Contato" e "Remover" (funciona em linhas novas e salvas)
  if (!window.__vettryxContactDelegationBound) {
    window.__vettryxContactDelegationBound = true;
    document.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;

      const addBtn = target.closest("[data-add-contact]");
      if (addBtn) {
        const formEl = addBtn.closest("form");
        if (!formEl) return;
        const container = formEl.querySelector("[data-contacts-container]");
        const tpl = formEl.querySelector("template[data-contact-empty-form]");
        const totalInput = formEl.querySelector('input[name$="-TOTAL_FORMS"]');
        if (!container || !tpl || !totalInput) return;

        const currentTotal = parseInt(totalInput.value || "0", 10) || 0;
        const html = tpl.innerHTML.replace(/__prefix__/g, String(currentTotal));
        const wrapper = document.createElement("div");
        wrapper.innerHTML = html.trim();
        const newRow = wrapper.firstElementChild;
        if (!newRow) return;

        container.appendChild(newRow);
        totalInput.value = String(currentTotal + 1);
        syncContactsManagementForm(formEl);

        if (window.VettryxMasks && typeof window.VettryxMasks.applyMasks === "function") {
          window.VettryxMasks.applyMasks(newRow);
        }

        const focusTarget = newRow.querySelector("select, input:not([type='hidden'])");
        if (focusTarget) focusTarget.focus();
        return;
      }

      const removeBtn = target.closest("[data-remove-contact]");
      if (removeBtn) {
        const row = removeBtn.closest("[data-contact-row]");
        const formEl = removeBtn.closest("form");
        if (!row || !formEl) return;

        const contactId = (row.dataset.contactId || "").trim();
        if (!contactId) {
          // Linha nova ainda não persistida no banco: remove imediatamente sem chamar API
          row.classList.add("ui-row-removing");
          window.setTimeout(() => {
            row.remove();
            syncContactsManagementForm(formEl);
          }, 160);
          return;
        }

        // Contato já salvo no banco: delega abertura do modal de confirmação ao componente do form
        formEl.dispatchEvent(
          new CustomEvent("vettryx-request-delete-contact", {
            detail: { row, contactId },
          })
        );
      }
    });
  }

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
      assets: {
        logo_dark: { url: "", saved: false, pendingName: "", objectUrl: null },
        logo_light: { url: "", saved: false, pendingName: "", objectUrl: null },
        favicon: { url: "", saved: false, pendingName: "", objectUrl: null },
      },
      removeModal: { open: false, asset: "", label: "" },
      removingAsset: false,
      deleteUrlTemplate: "",
      toastMessage: "",
      toastError: false,
      toastTimer: null,
      roleOptions: [
        { value: "primary", label: "Primária" },
        { value: "accent", label: "Destaque" },
        { value: "secondary", label: "Secundária" },
        { value: "surface", label: "Superfície" },
        { value: "muted", label: "Neutra" },
        { value: "custom", label: "Personalizada" },
      ],
      init() {
        this.rootEl = this.$el;
        const d = this.rootEl.dataset;
        this.brandName = d.brandName || "VETTRYX Hub";
        this.deleteUrlTemplate = d.assetDeleteUrlTemplate || "";

        const savedUrls = {
          logo_dark: d.logoDarkUrl || "",
          logo_light: d.logoLightUrl || "",
          favicon: d.faviconUrl || "",
        };
        Object.entries(savedUrls).forEach(([key, url]) => {
          this.assets[key].url = url;
          this.assets[key].saved = Boolean(url);
        });
        this.rootEl.querySelectorAll("[data-brand-asset-input]").forEach((input) => {
          input.addEventListener("change", () => this.onAssetSelected(input));
        });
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
      showToast(message, isError = false) {
        this.toastMessage = message;
        this.toastError = isError;
        if (this.toastTimer) window.clearTimeout(this.toastTimer);
        this.toastTimer = window.setTimeout(() => {
          this.toastMessage = "";
        }, 4500);
      },
      onAssetSelected(input) {
        const key = input.dataset.brandAssetInput;
        const file = input.files?.[0];
        if (!key || !this.assets[key] || !file) return;
        if (this.assets[key].objectUrl) {
          URL.revokeObjectURL(this.assets[key].objectUrl);
        }
        const objectUrl = URL.createObjectURL(file);
        this.assets[key].objectUrl = objectUrl;
        this.assets[key].url = objectUrl;
        this.assets[key].pendingName = file.name;
      },
      askRemoveAsset(key, label) {
        if (!this.assets[key]) return;
        this.removeModal = { open: true, asset: key, label: label || key };
      },
      closeRemoveModal() {
        if (this.removingAsset) return;
        this.removeModal.open = false;
      },
      async confirmRemoveAsset() {
        const key = this.removeModal.asset;
        if (this.removingAsset || !key || !this.deleteUrlTemplate) return;
        this.removingAsset = true;
        const url = this.deleteUrlTemplate.replace("logo_dark", key);

        try {
          const response = await fetch(url, {
            method: "POST",
            credentials: "same-origin",
            headers: {
              "X-CSRFToken": getCookieValue("csrftoken"),
              "X-Requested-With": "XMLHttpRequest",
              Accept: "application/json",
            },
          });
          const data = await response.json().catch(() => ({}));
          if (!response.ok) {
            throw new Error(data.detail || "Não foi possível remover a imagem.");
          }

          if (this.assets[key].objectUrl) {
            URL.revokeObjectURL(this.assets[key].objectUrl);
            this.assets[key].objectUrl = null;
          }
          this.assets[key].url = "";
          this.assets[key].saved = false;
          this.assets[key].pendingName = "";

          const input = this.rootEl?.querySelector(`[data-brand-asset-input="${key}"]`);
          if (input) input.value = "";

          this.removeModal.open = false;
          this.showToast(data.message || "Imagem removida com sucesso.");
        } catch (err) {
          this.removeModal.open = false;
          this.showToast(err?.message || "Erro ao remover a imagem.", true);
        } finally {
          this.removingAsset = false;
        }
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

    // Gestão do Meu Perfil (/account/profile/) — Preview instantâneo e remoção de avatar com modal
    Alpine.data("vettryxProfileManager", () => ({
      previewUrl: "",
      hasSavedAvatar: false,
      deleteAvatarUrl: "",
      initials: "U",
      pendingFileName: "",
      removeModalOpen: false,
      removingAvatar: false,
      toastMessage: "",
      toastError: false,
      toastTimer: null,
      objectUrl: null,
      init() {
        const d = this.$el.dataset;
        this.previewUrl = d.avatarUrl || "";
        this.hasSavedAvatar = Boolean(this.previewUrl);
        this.deleteAvatarUrl = d.deleteAvatarUrl || "";
        this.initials = d.initials || "U";

        const fileInput = this.$el.querySelector('input[type="file"][name="avatar"]');
        if (fileInput) {
          fileInput.addEventListener("change", (event) => this.handleFileChange(event));
        }
      },
      showToast(message, isError = false) {
        this.toastMessage = message;
        this.toastError = isError;
        if (this.toastTimer) window.clearTimeout(this.toastTimer);
        this.toastTimer = window.setTimeout(() => {
          this.toastMessage = "";
        }, 4500);
      },
      handleFileChange(event) {
        const file = event.target?.files?.[0];
        if (!file) return;
        if (!file.type || !file.type.startsWith("image/")) {
          this.showToast("Selecione um arquivo de imagem válido (PNG, JPG ou WebP).", true);
          event.target.value = "";
          return;
        }
        if (this.objectUrl) {
          URL.revokeObjectURL(this.objectUrl);
        }
        this.objectUrl = URL.createObjectURL(file);
        this.previewUrl = this.objectUrl;
        this.pendingFileName = file.name;
      },
      openRemoveModal() {
        this.removeModalOpen = true;
      },
      closeRemoveModal() {
        if (this.removingAvatar) return;
        this.removeModalOpen = false;
      },
      async confirmRemoveAvatar() {
        if (this.removingAvatar || !this.deleteAvatarUrl) return;
        this.removingAvatar = true;
        try {
          const response = await fetch(this.deleteAvatarUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
              "X-CSRFToken": getCookieValue("csrftoken"),
              "X-Requested-With": "XMLHttpRequest",
              Accept: "application/json",
            },
          });
          if (!response.ok) {
            throw new Error("Não foi possível remover a foto de perfil.");
          }
          const data = await response.json().catch(() => ({}));
          if (this.objectUrl) {
            URL.revokeObjectURL(this.objectUrl);
            this.objectUrl = null;
          }
          this.previewUrl = "";
          this.hasSavedAvatar = false;
          this.pendingFileName = "";
          const fileInput = this.$root.querySelector('input[type="file"][name="avatar"]');
          if (fileInput) fileInput.value = "";

          // Atualiza também a miniatura do avatar na topbar sem reload
          document.querySelectorAll("[data-topbar-avatar-img]").forEach((img) => {
            const badge = document.createElement("span");
            badge.dataset.topbarAvatarInitials = "";
            badge.className =
              "inline-flex h-7 w-7 items-center justify-center rounded-full text-[11px] font-extrabold ui-avatar-fallback";
            badge.textContent = data.initials || this.initials;
            img.replaceWith(badge);
          });

          this.showToast("Foto de perfil removida com sucesso.");
        } catch (err) {
          this.showToast(err?.message || "Erro ao remover foto de perfil.", true);
        } finally {
          this.removingAvatar = false;
          this.removeModalOpen = false;
        }
      },
    }));

    // Formulário de Clientes (/clients/): Endereço Bidirecional, Internacional, Titular PF & Contatos
    function buildClientFormComponent() {
      const MIRRORED_FIELDS = [
        ["name", "legal_rep_name"],
        ["cpf_cnpj", "legal_rep_cpf"],
        ["email", "legal_rep_email"],
        ["phone", "legal_rep_phone"],
      ];

      return {
        formEl: null,
        isInternational: false,
        personType: "J",
        legalRepSameAsClient: false,
        loadingCep: false,
        searchingAddress: false,
        suppressStreetSearch: false,
        suppressCepAutoLookup: false,
        feedback: "",
        feedbackError: false,
        cepUrlTemplate: "",
        addressSearchUrl: "",
        contactDeleteUrlTemplate: "",
        formsetPrefix: "contacts",
        lastLookedUpCep: "",
        suggestions: [],
        suggestionsOpen: false,
        searchTimer: null,
        searchAbortController: null,
        deleteModalOpen: false,
        deletingContact: false,
        deleteTarget: {
          id: "",
          rowEl: null,
          typeLabel: "",
          valueLabel: "",
        },
        contactToast: "",
        contactToastError: false,
        contactToastTimer: null,
        get isPersonPF() {
          return this.personType === "F";
        },
        get isLegalRepSynced() {
          return this.isPersonPF && this.legalRepSameAsClient;
        },
        init() {
          this.formEl = this.$el;
          const d = this.formEl.dataset;
          this.cepUrlTemplate = d.cepUrlTemplate || "";
          this.addressSearchUrl = d.addressSearchUrl || "";
          this.contactDeleteUrlTemplate = d.contactDeleteUrlTemplate || "";
          this.formsetPrefix = d.formsetPrefix || "contacts";

          const intlToggle = this.formEl.querySelector('input[name="is_international"]');
          if (intlToggle) {
            this.isInternational = Boolean(intlToggle.checked);
            intlToggle.addEventListener("change", () => {
              this.isInternational = Boolean(intlToggle.checked);
              this.onInternationalToggle();
            });
          }

          const personSelect = this.formEl.querySelector('select[name="person_type"]');
          if (personSelect) {
            this.personType = personSelect.value || "J";
            personSelect.addEventListener("change", () => {
              this.personType = personSelect.value || "J";
              if (!this.isPersonPF) {
                this.legalRepSameAsClient = false;
                const sameBox = this.formEl.querySelector('input[name="legal_rep_same_as_client"]');
                if (sameBox) sameBox.checked = false;
              }
              this.applyLegalRepSync();
            });
          }

          const sameCheckbox = this.formEl.querySelector('input[name="legal_rep_same_as_client"]');
          if (sameCheckbox) {
            this.legalRepSameAsClient = Boolean(sameCheckbox.checked) && this.isPersonPF;
            sameCheckbox.addEventListener("change", () => {
              this.legalRepSameAsClient = Boolean(sameCheckbox.checked);
              this.applyLegalRepSync();
            });
          }

          MIRRORED_FIELDS.forEach(([srcName]) => {
            const srcInput = this.formEl.querySelector(`[name="${srcName}"]`);
            if (srcInput) {
              srcInput.addEventListener("input", () => {
                if (this.isLegalRepSynced) this.mirrorLegalRepValues();
              });
              srcInput.addEventListener("change", () => {
                if (this.isLegalRepSynced) this.mirrorLegalRepValues();
              });
            }
          });

          const cepInput = this.formEl.querySelector('[name="cep"]');
          if (cepInput) {
            cepInput.addEventListener("input", () => this.onCepInput());
            cepInput.addEventListener("blur", () => this.onCepBlur());
          }

          const streetInput = this.formEl.querySelector('[name="street"]');
          if (streetInput) {
            streetInput.addEventListener("input", () => this.onStreetInput());
          }

          this.formEl.addEventListener("vettryx-request-delete-contact", (event) => {
            const { row, contactId } = event.detail || {};
            if (row && contactId) {
              this.openDeleteContactModal(row, contactId);
            }
          });

          if (window.VettryxMasks && typeof window.VettryxMasks.syncInternationalMode === "function") {
            window.VettryxMasks.syncInternationalMode(this.formEl, this.isInternational);
          }
          this.applyLegalRepSync();
        },
        onInternationalToggle() {
          const countryInput = this.formEl.querySelector('[name="country"]');
          if (countryInput) {
            if (this.isInternational && countryInput.value.trim().toLowerCase() === "brasil") {
              countryInput.value = "";
            } else if (!this.isInternational) {
              countryInput.value = "Brasil";
            }
          }
          this.closeSuggestions();
          this.feedback = "";
          this.feedbackError = false;
          this.lastLookedUpCep = "";

          if (window.VettryxMasks && typeof window.VettryxMasks.syncInternationalMode === "function") {
            window.VettryxMasks.syncInternationalMode(this.formEl, this.isInternational);
          }
          if (this.isLegalRepSynced) {
            this.mirrorLegalRepValues();
          }
        },
        mirrorLegalRepValues() {
          MIRRORED_FIELDS.forEach(([srcName, dstName]) => {
            const src = this.formEl.querySelector(`[name="${srcName}"]`);
            const dst = this.formEl.querySelector(`[name="${dstName}"]`);
            if (src && dst) {
              dst.value = src.value;
            }
          });
          const roleInput = this.formEl.querySelector('[name="legal_rep_role"]');
          if (roleInput && !roleInput.value.trim()) {
            roleInput.value = "Titular / Contratante";
          }
        },
        applyLegalRepSync() {
          const synced = this.isLegalRepSynced;
          if (synced) {
            this.mirrorLegalRepValues();
          }
          MIRRORED_FIELDS.forEach(([, dstName]) => {
            const dst = this.formEl.querySelector(`[name="${dstName}"]`);
            if (dst instanceof HTMLInputElement) {
              dst.readOnly = synced;
              dst.classList.toggle("ui-input-synced", synced);
            }
          });
        },
        setFieldValue(fieldName, value, { allowEmpty = false } = {}) {
          const input = this.formEl.querySelector(`[name="${fieldName}"]`);
          if (!input) return;
          let clean = value == null ? "" : String(value).trim();
          if (fieldName === "cep" && (clean === "00000-000" || clean === "00000000")) {
            clean = "";
          }
          if (!clean && !allowEmpty) return;

          input.value = clean;
          if (
            clean &&
            window.VettryxMasks &&
            typeof window.VettryxMasks.applyMaskToInput === "function"
          ) {
            window.VettryxMasks.applyMaskToInput(input);
          }
          input.dispatchEvent(new Event("change", { bubbles: true }));
        },
        showContactToast(message, isError = false) {
          this.contactToast = message;
          this.contactToastError = isError;
          if (this.contactToastTimer) window.clearTimeout(this.contactToastTimer);
          this.contactToastTimer = window.setTimeout(() => {
            this.contactToast = "";
          }, 4500);
        },
        onCepInput() {
          if (this.suppressCepAutoLookup || this.isInternational) return;
          const cepInput = this.formEl.querySelector('[name="cep"]');
          if (!cepInput) return;
          const digits = (cepInput.value || "").replace(/\D/g, "").slice(0, 8);
          if (digits.length === 8 && digits !== "00000000" && digits !== this.lastLookedUpCep) {
            this.lookupCep(false);
          } else if (digits.length < 8) {
            this.lastLookedUpCep = "";
          }
        },
        onCepBlur() {
          if (this.suppressCepAutoLookup || this.isInternational) return;
          const cepInput = this.formEl.querySelector('[name="cep"]');
          if (!cepInput) return;
          const digits = (cepInput.value || "").replace(/\D/g, "");
          if (digits.length === 8 && digits !== "00000000" && digits !== this.lastLookedUpCep) {
            this.lookupCep(false);
          }
        },
        async lookupCep(force = true) {
          if (this.isInternational || this.loadingCep || !this.cepUrlTemplate) return;
          const cepInput = this.formEl.querySelector('[name="cep"]');
          if (!cepInput) return;

          const digits = (cepInput.value || "").replace(/\D/g, "");
          if (digits.length !== 8 || digits === "00000000") {
            if (force) {
              this.feedback = "Informe um CEP válido com 8 dígitos numéricos.";
              this.feedbackError = true;
            }
            return;
          }

          this.loadingCep = true;
          this.lastLookedUpCep = digits;
          this.feedback = "";
          this.feedbackError = false;
          this.closeSuggestions();

          try {
            const url = this.cepUrlTemplate.replace("00000000", digits);
            const response = await fetch(url, {
              credentials: "same-origin",
              headers: { "X-Requested-With": "XMLHttpRequest" },
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) {
              throw new Error(data.detail || "CEP não encontrado.");
            }

            this.suppressStreetSearch = true;
            this.suppressCepAutoLookup = true;
            try {
              this.setFieldValue("cep", data.cep, { allowEmpty: true });
              this.setFieldValue("street", data.street);
              this.setFieldValue("neighborhood", data.neighborhood);
              this.setFieldValue("city", data.city);
              this.setFieldValue("state", data.state);
              if (data.country) {
                this.setFieldValue("country", data.country);
              }
            } finally {
              this.suppressStreetSearch = false;
              this.suppressCepAutoLookup = false;
            }

            this.feedback = "Endereço preenchido automaticamente pelo CEP.";
            this.feedbackError = false;

            const numberInput = this.formEl.querySelector('[name="number"]');
            if (numberInput) numberInput.focus();
          } catch (err) {
            this.feedback = err?.message || "Falha ao consultar CEP.";
            this.feedbackError = true;
          } finally {
            this.loadingCep = false;
          }
        },
        lookup() {
          return this.lookupCep(true);
        },
        onStreetInput() {
          if (this.suppressStreetSearch) return;
          if (this.searchTimer) window.clearTimeout(this.searchTimer);
          const streetInput = this.formEl.querySelector('[name="street"]');
          const query = (streetInput?.value || "").trim();
          if (query.length < 3) {
            this.suggestions = [];
            this.suggestionsOpen = false;
            return;
          }
          this.searchTimer = window.setTimeout(() => {
            this.searchAddress(query);
          }, 350);
        },
        async searchAddress(query) {
          if (!this.addressSearchUrl || query.length < 3) return;

          if (this.searchAbortController) {
            this.searchAbortController.abort();
          }
          this.searchAbortController = new AbortController();
          this.searchingAddress = true;

          const cityVal = (this.formEl.querySelector('[name="city"]')?.value || "").trim();
          const stateVal = (this.formEl.querySelector('[name="state"]')?.value || "").trim();
          const params = new URLSearchParams({ q: query });
          if (cityVal) params.set("city", cityVal);
          if (stateVal) params.set("state", stateVal);
          if (this.isInternational) params.set("international", "1");

          try {
            const response = await fetch(`${this.addressSearchUrl}?${params.toString()}`, {
              credentials: "same-origin",
              headers: { "X-Requested-With": "XMLHttpRequest" },
              signal: this.searchAbortController.signal,
            });
            if (!response.ok) {
              this.suggestions = [];
              this.suggestionsOpen = false;
              return;
            }
            const data = await response.json().catch(() => ({ results: [] }));
            this.suggestions = Array.isArray(data.results) ? data.results : [];
            this.suggestionsOpen = this.suggestions.length > 0;
          } catch (err) {
            if (err?.name !== "AbortError") {
              this.suggestions = [];
              this.suggestionsOpen = false;
            }
          } finally {
            this.searchingAddress = false;
          }
        },
        selectSuggestion(item) {
          if (!item) return;
          this.suppressStreetSearch = true;
          this.suppressCepAutoLookup = true;
          try {
            const cleanCep =
              item.cep && item.cep !== "00000-000" && item.cep !== "00000000" ? item.cep : "";
            this.lastLookedUpCep = cleanCep ? cleanCep.replace(/\D/g, "") : "";
            this.setFieldValue("cep", cleanCep, { allowEmpty: true });
            this.setFieldValue("street", item.street);
            this.setFieldValue("neighborhood", item.neighborhood);
            this.setFieldValue("city", item.city);
            this.setFieldValue("state", item.state);
            if (item.country) {
              this.setFieldValue("country", item.country);
            }
          } finally {
            this.suppressStreetSearch = false;
            this.suppressCepAutoLookup = false;
          }

          this.closeSuggestions();
          this.feedback = "Endereço preenchido! Informe o número e complemento.";
          this.feedbackError = false;

          const numberInput = this.formEl.querySelector('[name="number"]');
          if (numberInput) numberInput.focus();
        },
        closeSuggestions() {
          this.suggestionsOpen = false;
        },
        openDeleteContactModal(row, contactId) {
          const typeSelect = row.querySelector('select[name$="-contact_type"]');
          const valueInput = row.querySelector('input[name$="-value"]');
          const typeLabel =
            typeSelect && typeSelect.selectedIndex >= 0
              ? typeSelect.options[typeSelect.selectedIndex].text.trim()
              : "Contato";
          const valueLabel = (valueInput?.value || "").trim() || `#${contactId}`;

          this.deleteTarget = {
            id: contactId,
            rowEl: row,
            typeLabel,
            valueLabel,
          };
          this.deleteModalOpen = true;
        },
        closeDeleteModal() {
          if (this.deletingContact) return;
          this.deleteModalOpen = false;
        },
        async confirmRemoveContact() {
          if (this.deletingContact || !this.deleteTarget.id || !this.contactDeleteUrlTemplate) {
            return;
          }
          this.deletingContact = true;
          const url = this.contactDeleteUrlTemplate.replace("999999", this.deleteTarget.id);

          try {
            const response = await fetch(url, {
              method: "POST",
              credentials: "same-origin",
              headers: {
                "X-CSRFToken": getCookieValue("csrftoken"),
                "X-Requested-With": "XMLHttpRequest",
                Accept: "application/json",
              },
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) {
              throw new Error(data.detail || "Não foi possível remover o contato.");
            }

            const rowEl = this.deleteTarget.rowEl;
            const removedLabel = `${this.deleteTarget.typeLabel}: ${this.deleteTarget.valueLabel}`;
            const formEl = this.formEl;
            this.deleteModalOpen = false;

            if (rowEl) {
              rowEl.classList.add("ui-row-removing");
              window.setTimeout(() => {
                rowEl.remove();
                syncContactsManagementForm(formEl);
              }, 200);
            }
            this.showContactToast(`Contato removido com sucesso (${removedLabel}).`);
          } catch (err) {
            this.deleteModalOpen = false;
            this.showContactToast(err?.message || "Erro ao remover contato.", true);
          } finally {
            this.deletingContact = false;
          }
        },
      };
    }

    Alpine.data("vettryxClientForm", buildClientFormComponent);
    Alpine.data("vettryxCepLookup", buildClientFormComponent);

    // Dashboard Analítico (/) — Gráficos Chart.js compatíveis com Light/Dark e BrandTheme
    Alpine.data("vettryxDashboardCharts", () => ({
      rootEl: null,
      metricsUrl: "",
      metrics: null,
      charts: [],
      themeObserver: null,
      init() {
        this.rootEl = this.$el;
        this.metricsUrl = this.rootEl.dataset.metricsUrl || "";
        if (!this.metricsUrl || typeof window.Chart === "undefined") return;

        this.loadMetrics();
        this.themeObserver = new MutationObserver(() => {
          if (this.metrics) this.renderAll();
        });
        this.themeObserver.observe(document.documentElement, {
          attributes: true,
          attributeFilter: ["data-theme", "class"],
        });
      },
      destroy() {
        this.destroyCharts();
        if (this.themeObserver) this.themeObserver.disconnect();
      },
      destroyCharts() {
        this.charts.forEach((chart) => {
          try {
            chart.destroy();
          } catch {
            // Ignora instâncias já destruídas
          }
        });
        this.charts = [];
      },
      readTokens() {
        const css = getComputedStyle(document.documentElement);
        const pick = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
        return {
          accent: pick("--brand-accent", "#39E74F"),
          secondary: pick("--brand-secondary", "#00C2FF"),
          primary: pick("--brand-primary", "#023047"),
          muted: pick("--brand-muted", "#64748B"),
          warning: "#F59E0B",
          text: pick("--ui-text", "#E2E8F0"),
          grid: pick("--ui-border", "rgba(148, 163, 184, 0.2)"),
        };
      },
      async loadMetrics() {
        try {
          const response = await fetch(this.metricsUrl, {
            credentials: "same-origin",
            headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
          });
          if (!response.ok) return;
          this.metrics = await response.json();
          this.renderAll();
        } catch {
          // Mantém dashboard utilizável mesmo se métricas falharem
        }
      },
      renderAll() {
        if (!this.metrics || typeof window.Chart === "undefined") return;
        this.destroyCharts();
        const t = this.readTokens();

        const baseScales = {
          x: { ticks: { color: t.text, precision: 0 }, grid: { color: t.grid } },
          y: { ticks: { color: t.text, precision: 0 }, grid: { color: t.grid } },
        };

        // 1. Adoção por Módulo (Barra horizontal)
        const adoptionCanvas = this.rootEl.querySelector('[data-chart-canvas="module_adoption"]');
        if (adoptionCanvas) {
          const items = this.metrics.module_adoption || [];
          this.charts.push(
            new window.Chart(adoptionCanvas, {
              type: "bar",
              data: {
                labels: items.length ? items.map((i) => i.label) : ["Sem dados"],
                datasets: [
                  {
                    label: "Licenças ativas",
                    data: items.length ? items.map((i) => i.count) : [0],
                    backgroundColor: t.secondary,
                    borderRadius: 6,
                  },
                ],
              },
              options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: baseScales,
              },
            })
          );
        }

        // 2. Saúde de Versões da Frota (Doughnut)
        const fleetCanvas = this.rootEl.querySelector('[data-chart-canvas="fleet_health"]');
        if (fleetCanvas) {
          const fh = this.metrics.fleet_health || {};
          this.charts.push(
            new window.Chart(fleetCanvas, {
              type: "doughnut",
              data: {
                labels: ["Atualizadas", "Desatualizadas", "Sem Heartbeat"],
                datasets: [
                  {
                    data: [fh.up_to_date || 0, fh.outdated || 0, fh.no_heartbeat || 0],
                    backgroundColor: [t.accent, t.warning, t.muted],
                    borderWidth: 0,
                  },
                ],
              },
              options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "62%",
                plugins: {
                  legend: { position: "bottom", labels: { color: t.text, boxWidth: 12 } },
                },
              },
            })
          );
        }

        // 3. Módulos por Plataforma & Core (Barras agrupadas)
        const platformCanvas = this.rootEl.querySelector(
          '[data-chart-canvas="platform_distribution"]'
        );
        if (platformCanvas) {
          const plats = this.metrics.platform_distribution || [];
          this.charts.push(
            new window.Chart(platformCanvas, {
              type: "bar",
              data: {
                labels: plats.length ? plats.map((p) => p.label) : ["Sem plataformas"],
                datasets: [
                  {
                    label: "Core",
                    data: plats.length ? plats.map((p) => p.cores) : [0],
                    backgroundColor: t.accent,
                    borderRadius: 6,
                  },
                  {
                    label: "Addons",
                    data: plats.length ? plats.map((p) => p.addons) : [0],
                    backgroundColor: t.secondary,
                    borderRadius: 6,
                  },
                ],
              },
              options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                  legend: { position: "bottom", labels: { color: t.text, boxWidth: 12 } },
                },
                scales: baseScales,
              },
            })
          );
        }

        // 4. Downloads de Releases (Últimos 30 dias — Linha)
        const downloadsCanvas = this.rootEl.querySelector('[data-chart-canvas="downloads_30d"]');
        if (downloadsCanvas) {
          const series = this.metrics.downloads_30d || { labels: [], counts: [] };
          this.charts.push(
            new window.Chart(downloadsCanvas, {
              type: "line",
              data: {
                labels: series.labels || [],
                datasets: [
                  {
                    label: "Downloads",
                    data: series.counts || [],
                    borderColor: t.accent,
                    backgroundColor: t.secondary,
                    tension: 0.3,
                    pointRadius: 2,
                    fill: false,
                  },
                ],
              },
              options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: baseScales,
              },
            })
          );
        }
      },
    }));
  });
})();
