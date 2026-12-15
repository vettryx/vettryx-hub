/* ============================================================================
 * VETTRYX Hub — Motor Global de Máscaras Visuais Automáticas
 * Caminho: static/js/input-masks.js
 * ============================================================================ */

(function () {
  const MAX_CPF_DIGITS = 11;
  const MAX_CNPJ_DIGITS = 14;
  const MAX_CEP_DIGITS = 8;
  const MAX_BR_LANDLINE_DIGITS = 10;
  const MAX_BR_MOBILE_DIGITS = 11;
  const MAX_INTL_PHONE_DIGITS = 15;

  function onlyDigits(value) {
    return String(value || "").replace(/\D/g, "");
  }

  function normalizeAsciiLower(value) {
    return String(value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .trim()
      .toLowerCase();
  }

  function formatCpf(value) {
    const d = onlyDigits(value).slice(0, MAX_CPF_DIGITS);
    if (d.length <= 3) return d;
    if (d.length <= 6) return `${d.slice(0, 3)}.${d.slice(3)}`;
    if (d.length <= 9) return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6)}`;
    return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9)}`;
  }

  function formatCnpj(value) {
    const d = onlyDigits(value).slice(0, MAX_CNPJ_DIGITS);
    if (d.length <= 2) return d;
    if (d.length <= 5) return `${d.slice(0, 2)}.${d.slice(2)}`;
    if (d.length <= 8) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5)}`;
    if (d.length <= 12) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8)}`;
    return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
  }

  function formatCpfCnpj(value, personType) {
    const d = onlyDigits(value);
    if (personType === "F" || personType === "PF") {
      return formatCpf(d);
    }
    if (d.length <= MAX_CPF_DIGITS) {
      return formatCpf(d);
    }
    return formatCnpj(d);
  }

  function formatCep(value) {
    if (value === null || value === undefined || value === "") return "";
    const d = onlyDigits(value).slice(0, MAX_CEP_DIGITS);
    if (!d || /^0+$/.test(d)) return "";
    if (d.length <= 5) return d;
    return `${d.slice(0, 5)}-${d.slice(5)}`;
  }

  function formatUf(value) {
    return String(value || "")
      .replace(/[^a-zA-Z]/g, "")
      .toUpperCase()
      .slice(0, 2);
  }

  function stripBrDdiIfPresent(raw) {
    const trimmed = String(raw || "").trim();
    const digits = onlyDigits(trimmed);
    if (trimmed.startsWith("+55") && digits.length >= 12 && digits.length <= 13) {
      return digits.slice(2);
    }
    return digits;
  }

  function formatPhoneBr(value, maxDigits = MAX_BR_MOBILE_DIGITS) {
    const d = stripBrDdiIfPresent(value).slice(0, maxDigits);
    if (!d) return "";
    if (d.length <= 2) return `(${d}`;
    if (d.length <= 6) return `(${d.slice(0, 2)}) ${d.slice(2)}`;
    if (d.length <= MAX_BR_LANDLINE_DIGITS) {
      return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
    }
    return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  }

  function formatPhoneIntl(value) {
    const d = onlyDigits(value).slice(0, MAX_INTL_PHONE_DIGITS);
    if (!d) return "";
    // NANP (+1 555 123-4567)
    if (d.startsWith("1") && d.length <= 11) {
      if (d.length === 1) return "+1";
      if (d.length <= 4) return `+1 ${d.slice(1)}`;
      if (d.length <= 7) return `+1 ${d.slice(1, 4)} ${d.slice(4)}`;
      return `+1 ${d.slice(1, 4)} ${d.slice(4, 7)}-${d.slice(7)}`;
    }
    if (d.length <= 2) return `+${d}`;
    if (d.length <= 4) return `+${d.slice(0, 2)} ${d.slice(2)}`;
    if (d.length <= 9) return `+${d.slice(0, 2)} ${d.slice(2, 4)} ${d.slice(4)}`;
    return `+${d.slice(0, 2)} ${d.slice(2, 4)} ${d.slice(4, 9)}-${d.slice(9)}`;
  }

  function formatPhoneAuto(value) {
    const trimmed = String(value || "").trim();
    if (!trimmed) return "";
    if (trimmed.startsWith("+") && !trimmed.startsWith("+55")) {
      const formatted = formatPhoneIntl(trimmed);
      return formatted || "+";
    }
    return formatPhoneBr(trimmed, MAX_BR_MOBILE_DIGITS);
  }

  function isFormInternational(el) {
    const form = el?.closest?.("form");
    if (!form) return false;
    const toggle = form.querySelector('input[name="is_international"]');
    return Boolean(toggle && toggle.checked);
  }

  function resolveMaskKind(input) {
    const name = (input.getAttribute("name") || "").trim().toLowerCase();
    if (isFormInternational(input)) {
      if (name === "phone" || name === "legal_rep_phone") return "phone-intl";
      if (["cpf_cnpj", "document", "legal_rep_cpf", "cep", "state"].includes(name)) {
        return "";
      }
    }

    const explicit = (input.dataset.mask || "").trim().toLowerCase();
    if (explicit) return explicit;

    if (name === "cpf_cnpj" || name === "document") return "cpf-cnpj";
    if (name === "legal_rep_cpf") return "cpf";
    if (name === "phone" || name === "legal_rep_phone") return "phone";
    if (name === "cep") return "cep";
    if (name === "state") return "uf";
    return "";
  }

  function applyMaskToInput(input) {
    if (!(input instanceof HTMLInputElement)) return;
    const kind = resolveMaskKind(input);
    if (!kind) return;

    const raw = input.value;
    if (!raw) return;

    let formatted = raw;
    if (kind === "cpf") {
      formatted = formatCpf(raw);
    } else if (kind === "cnpj") {
      formatted = formatCnpj(raw);
    } else if (kind === "cpf-cnpj") {
      const form = input.closest("form");
      const personSelect = form?.querySelector('select[name="person_type"]');
      formatted = formatCpfCnpj(raw, personSelect?.value || "");
    } else if (kind === "phone") {
      formatted = formatPhoneAuto(raw);
    } else if (kind === "phone-landline") {
      formatted = formatPhoneBr(raw, MAX_BR_LANDLINE_DIGITS);
    } else if (kind === "phone-mobile") {
      formatted = formatPhoneBr(raw, MAX_BR_MOBILE_DIGITS);
    } else if (kind === "phone-intl") {
      formatted = formatPhoneIntl(raw);
    } else if (kind === "cep") {
      formatted = formatCep(raw);
    } else if (kind === "uf") {
      formatted = formatUf(raw);
    }

    if (formatted !== raw) {
      input.value = formatted;
    }
  }

  function syncContactRowMask(row) {
    if (!row) return;
    const select = row.querySelector('select[name$="-contact_type"]');
    const valueInput = row.querySelector('input[name$="-value"]');
    if (!select || !valueInput) return;

    const selectedText =
      select.selectedIndex >= 0 ? normalizeAsciiLower(select.options[select.selectedIndex].text) : "";

    if (!selectedText || selectedText.includes("---")) {
      delete valueInput.dataset.mask;
      valueInput.removeAttribute("maxlength");
      valueInput.placeholder = "E-mail ou telefone";
      return;
    }

    if (selectedText.includes("exterior") || selectedText.includes("internacional")) {
      valueInput.dataset.mask = "phone-intl";
      valueInput.maxLength = 22;
      valueInput.placeholder = "+00 00 00000-0000";
      valueInput.inputMode = "tel";
      applyMaskToInput(valueInput);
    } else if (selectedText.includes("fixo")) {
      valueInput.dataset.mask = "phone-landline";
      valueInput.maxLength = 14;
      valueInput.placeholder = "(00) 0000-0000";
      valueInput.inputMode = "tel";
      applyMaskToInput(valueInput);
    } else if (
      selectedText.includes("celular") ||
      selectedText.includes("whatsapp") ||
      selectedText.includes("wpp") ||
      selectedText.includes("movel")
    ) {
      valueInput.dataset.mask = "phone-mobile";
      valueInput.maxLength = 15;
      valueInput.placeholder = "(00) 00000-0000";
      valueInput.inputMode = "tel";
      applyMaskToInput(valueInput);
    } else if (selectedText.includes("telefone") || selectedText.includes("fone")) {
      valueInput.dataset.mask = "phone";
      valueInput.maxLength = 22;
      valueInput.placeholder = "(00) 00000-0000";
      valueInput.inputMode = "tel";
      applyMaskToInput(valueInput);
    } else {
      delete valueInput.dataset.mask;
      valueInput.removeAttribute("maxlength");
      valueInput.inputMode = "text";
      valueInput.placeholder =
        selectedText.includes("email") || selectedText.includes("e-mail")
          ? "contato@empresa.com.br"
          : "Informe o contato";
    }
  }

  function syncPersonTypeDocumentInput(personSelect) {
    const form = personSelect.closest("form");
    if (!form) return;
    if (isFormInternational(personSelect)) return;
    const docInput = form.querySelector(
      '[data-mask="cpf-cnpj"], input[name="cpf_cnpj"], input[name="document"]'
    );
    if (!(docInput instanceof HTMLInputElement)) return;

    const isPf = personSelect.value === "F" || personSelect.value === "PF";
    docInput.maxLength = isPf ? 14 : 18;
    docInput.placeholder = isPf ? "000.000.000-00" : "00.000.000/0000-00";
    applyMaskToInput(docInput);
  }

  function syncInternationalMode(formEl, isInternational) {
    if (!formEl) return;
    const docInput = formEl.querySelector('input[name="cpf_cnpj"], input[name="document"]');
    const cepInput = formEl.querySelector('input[name="cep"]');
    const stateInput = formEl.querySelector('input[name="state"]');
    const repCpfInput = formEl.querySelector('input[name="legal_rep_cpf"]');
    const phoneInputs = formEl.querySelectorAll('input[name="phone"], input[name="legal_rep_phone"]');

    if (isInternational) {
      if (docInput instanceof HTMLInputElement) {
        delete docInput.dataset.mask;
        docInput.maxLength = 30;
        docInput.placeholder = "Ex.: US-98-7654321 / PT123456789";
        docInput.inputMode = "text";
      }
      if (cepInput instanceof HTMLInputElement) {
        delete cepInput.dataset.mask;
        cepInput.maxLength = 20;
        cepInput.placeholder = "Ex.: 33101 / SW1A 1AA";
        cepInput.inputMode = "text";
      }
      if (stateInput instanceof HTMLInputElement) {
        delete stateInput.dataset.mask;
        stateInput.maxLength = 100;
        stateInput.placeholder = "Ex.: Florida / Lisboa";
        stateInput.classList.remove("uppercase");
      }
      if (repCpfInput instanceof HTMLInputElement) {
        delete repCpfInput.dataset.mask;
        repCpfInput.maxLength = 30;
        repCpfInput.placeholder = "Ex.: Passport / ID";
        repCpfInput.inputMode = "text";
      }
      phoneInputs.forEach((el) => {
        if (el instanceof HTMLInputElement) {
          el.dataset.mask = "phone-intl";
          el.maxLength = 22;
          el.placeholder = "+1 555 123-4567";
          applyMaskToInput(el);
        }
      });
    } else {
      if (docInput instanceof HTMLInputElement) {
        docInput.dataset.mask = "cpf-cnpj";
        docInput.inputMode = "numeric";
        const personSelect = formEl.querySelector('select[name="person_type"]');
        if (personSelect) {
          syncPersonTypeDocumentInput(personSelect);
        } else {
          docInput.maxLength = 18;
          docInput.placeholder = "00.000.000/0000-00";
          applyMaskToInput(docInput);
        }
      }
      if (cepInput instanceof HTMLInputElement) {
        cepInput.dataset.mask = "cep";
        cepInput.maxLength = 9;
        cepInput.placeholder = "Ex.: 30130-000";
        cepInput.inputMode = "numeric";
        applyMaskToInput(cepInput);
      }
      if (stateInput instanceof HTMLInputElement) {
        stateInput.dataset.mask = "uf";
        stateInput.maxLength = 2;
        stateInput.placeholder = "MG";
        stateInput.classList.add("uppercase");
        applyMaskToInput(stateInput);
      }
      if (repCpfInput instanceof HTMLInputElement) {
        repCpfInput.dataset.mask = "cpf";
        repCpfInput.maxLength = 14;
        repCpfInput.placeholder = "000.000.000-00";
        repCpfInput.inputMode = "numeric";
        applyMaskToInput(repCpfInput);
      }
      phoneInputs.forEach((el) => {
        if (el instanceof HTMLInputElement) {
          el.dataset.mask = "phone";
          el.maxLength = 22;
          el.placeholder = "(31) 99999-9999";
          applyMaskToInput(el);
        }
      });
    }
  }

  function bindInput(input) {
    if (!(input instanceof HTMLInputElement)) return;
    if (!input.dataset.vettryxMaskBound) {
      input.dataset.vettryxMaskBound = "1";
      input.addEventListener("input", () => applyMaskToInput(input));
      input.addEventListener("paste", () => {
        window.setTimeout(() => applyMaskToInput(input), 0);
      });
    }
    applyMaskToInput(input);
  }

  function applyMasks(root = document) {
    if (!root || typeof root.querySelectorAll !== "function") return;

    const selector = [
      "[data-mask]",
      'input[name="cpf_cnpj"]',
      'input[name="document"]',
      'input[name="legal_rep_cpf"]',
      'input[name="phone"]',
      'input[name="legal_rep_phone"]',
      'input[name="cep"]',
      'input[name="state"]',
      'input[name$="-value"]',
    ].join(", ");

    if (root instanceof HTMLInputElement && root.matches(selector)) {
      bindInput(root);
    }

    root.querySelectorAll(selector).forEach((el) => bindInput(el));

    // Reage à troca PF/PJ no formulário de clientes
    root.querySelectorAll('select[name="person_type"]').forEach((select) => {
      if (!select.dataset.vettryxPersonMaskBound) {
        select.dataset.vettryxPersonMaskBound = "1";
        select.addEventListener("change", () => syncPersonTypeDocumentInput(select));
      }
      syncPersonTypeDocumentInput(select);
    });

    // Reage à troca de modo Internacional/Brasil
    root.querySelectorAll('input[name="is_international"]').forEach((toggle) => {
      const form = toggle.closest("form");
      if (form) {
        syncInternationalMode(form, Boolean(toggle.checked));
      }
    });

    // Sincroniza máscaras dinâmicas de Contatos Adicionais
    const rows =
      root instanceof HTMLElement && root.matches("[data-contact-row]")
        ? [root]
        : Array.from(root.querySelectorAll("[data-contact-row]"));

    rows.forEach((row) => {
      const select = row.querySelector('select[name$="-contact_type"]');
      if (select && !select.dataset.vettryxContactMaskBound) {
        select.dataset.vettryxContactMaskBound = "1";
        select.addEventListener("change", () => syncContactRowMask(row));
      }
      syncContactRowMask(row);
    });
  }

  window.VettryxMasks = {
    applyMasks,
    applyMaskToInput,
    syncContactRowMask,
    syncInternationalMode,
    formatCpf,
    formatCnpj,
    formatCpfCnpj,
    formatCep,
    formatCEP: formatCep,
    formatUf,
    formatPhoneBr,
    formatPhoneIntl,
    formatPhoneAuto,
  };

  document.addEventListener("DOMContentLoaded", () => applyMasks(document));
  document.addEventListener("htmx:afterSwap", (event) => {
    applyMasks(event.detail?.target || document);
  });
})();
