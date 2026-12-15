/* ============================================================================
 * VETTRYX Hub — Passkeys / WebAuthn Browser Integration (FIDO2)
 * Caminho: static/js/webauthn.js
 * ============================================================================ */

(function () {
  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (const raw of cookies) {
      const trimmed = raw.trim();
      if (trimmed.startsWith(`${name}=`)) {
        return decodeURIComponent(trimmed.slice(name.length + 1));
      }
    }
    return "";
  }

  function base64urlToBuffer(base64url) {
    const padding = "=".repeat((4 - (base64url.length % 4)) % 4);
    const base64 = (base64url + padding).replace(/-/g, "+").replace(/_/g, "/");
    const binary = window.atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes.buffer;
  }

  function bufferToBase64url(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let i = 0; i < bytes.byteLength; i += 1) {
      binary += String.fromCharCode(bytes[i]);
    }
    return window.btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
  }

  function prepareCreationOptions(publicKey) {
    const opts = { ...publicKey };
    opts.challenge = base64urlToBuffer(publicKey.challenge);
    opts.user = {
      ...publicKey.user,
      id: base64urlToBuffer(publicKey.user.id),
    };
    if (Array.isArray(publicKey.excludeCredentials)) {
      opts.excludeCredentials = publicKey.excludeCredentials.map((cred) => ({
        ...cred,
        id: base64urlToBuffer(cred.id),
      }));
    }
    return opts;
  }

  function prepareRequestOptions(publicKey) {
    const opts = { ...publicKey };
    opts.challenge = base64urlToBuffer(publicKey.challenge);
    if (Array.isArray(publicKey.allowCredentials)) {
      opts.allowCredentials = publicKey.allowCredentials.map((cred) => ({
        ...cred,
        id: base64urlToBuffer(cred.id),
      }));
    }
    return opts;
  }

  function serializeRegistrationCredential(cred) {
    const response = {
      clientDataJSON: bufferToBase64url(cred.response.clientDataJSON),
      attestationObject: bufferToBase64url(cred.response.attestationObject),
    };
    if (typeof cred.response.getTransports === "function") {
      response.transports = cred.response.getTransports();
    }
    return {
      id: cred.id,
      rawId: bufferToBase64url(cred.rawId),
      type: cred.type,
      response,
      clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
    };
  }

  function serializeAuthenticationCredential(cred) {
    return {
      id: cred.id,
      rawId: bufferToBase64url(cred.rawId),
      type: cred.type,
      response: {
        clientDataJSON: bufferToBase64url(cred.response.clientDataJSON),
        authenticatorData: bufferToBase64url(cred.response.authenticatorData),
        signature: bufferToBase64url(cred.response.signature),
        userHandle: cred.response.userHandle
          ? bufferToBase64url(cred.response.userHandle)
          : null,
      },
      clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
    };
  }

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken"),
        "X-Requested-With": "XMLHttpRequest",
      },
      body: JSON.stringify(payload || {}),
    });
    const data = await response.json().catch(() => ({}));
    return { ok: response.ok, status: response.status, data };
  }

  document.addEventListener("alpine:init", () => {
    // Cadastro de nova Chave de Acesso (/account/two_factor/)
    Alpine.data("vettryxPasskeyRegister", () => ({
      supported: Boolean(window.PublicKeyCredential && navigator.credentials),
      keyName: "",
      loading: false,
      errorMessage: "",
      successMessage: "",
      optionsUrl: "",
      verifyUrl: "",
      init() {
        this.optionsUrl = this.$el.dataset.optionsUrl || "";
        this.verifyUrl = this.$el.dataset.verifyUrl || "";
      },
      async register() {
        if (!this.supported || this.loading) return;
        this.errorMessage = "";
        this.successMessage = "";
        this.loading = true;

        try {
          const optRes = await postJson(this.optionsUrl, {});
          if (!optRes.ok) {
            throw new Error(optRes.data.detail || "Não foi possível iniciar o cadastro da Passkey.");
          }

          const credential = await navigator.credentials.create({
            publicKey: prepareCreationOptions(optRes.data),
          });
          if (!credential) {
            throw new Error("Cadastro cancelado pelo navegador.");
          }

          const verifyRes = await postJson(this.verifyUrl, {
            name: this.keyName.trim() || "Chave de Acesso",
            credential: serializeRegistrationCredential(credential),
          });
          if (!verifyRes.ok) {
            throw new Error(verifyRes.data.detail || "Falha ao validar a Chave de Acesso.");
          }

          this.successMessage = "Chave de acesso cadastrada com sucesso! Recarregando...";
          window.setTimeout(() => window.location.reload(), 650);
        } catch (err) {
          this.errorMessage = err?.message || "Erro ao registrar a Chave de Acesso.";
        } finally {
          this.loading = false;
        }
      },
    }));

    // Login com Chave de Acesso (/account/login/)
    Alpine.data("vettryxPasskeyLogin", () => ({
      supported: Boolean(window.PublicKeyCredential && navigator.credentials),
      loading: false,
      errorMessage: "",
      optionsUrl: "",
      verifyUrl: "",
      init() {
        this.optionsUrl = this.$el.dataset.optionsUrl || "";
        this.verifyUrl = this.$el.dataset.verifyUrl || "";
      },
      async loginWithPasskey() {
        if (!this.supported || this.loading) return;
        this.errorMessage = "";
        this.loading = true;

        try {
          const usernameInput = document.querySelector('input[name="auth-username"]');
          const username = usernameInput ? usernameInput.value.trim() : "";

          const optRes = await postJson(this.optionsUrl, { username });
          if (!optRes.ok) {
            throw new Error(optRes.data.detail || "Não foi possível iniciar login com Passkey.");
          }

          const assertion = await navigator.credentials.get({
            publicKey: prepareRequestOptions(optRes.data),
          });
          if (!assertion) {
            throw new Error("Autenticação cancelada pelo navegador.");
          }

          const verifyRes = await postJson(this.verifyUrl, {
            credential: serializeAuthenticationCredential(assertion),
          });
          if (!verifyRes.ok) {
            throw new Error(verifyRes.data.detail || "Chave de acesso não autorizada.");
          }

          window.location.assign(verifyRes.data.redirect_url || "/");
        } catch (err) {
          this.errorMessage = err?.message || "Erro ao autenticar com Chave de Acesso.";
        } finally {
          this.loading = false;
        }
      },
    }));
  });
})();
