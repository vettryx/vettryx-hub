/* ============================================================================
 * VETTRYX Hub — Setup Wizard Interativo (/setup/)
 * Caminho: static/js/setup-wizard.js
 * ============================================================================ */

(function () {
  function getCsrfToken(container) {
    const input = container.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : "";
  }

  document.addEventListener("alpine:init", () => {
    // Passo 2 — Seleção de motor de banco + teste de conexão via fetch
    Alpine.data("vettryxSetupDatabase", () => ({
      engine: "sqlite",
      name: "db.sqlite3",
      user: "",
      password: "",
      host: "127.0.0.1",
      port: "5432",
      testUrl: "",
      testing: false,
      testOk: null,
      testMessage: "",

      init() {
        const d = this.$el.dataset;
        this.engine = d.engine || "sqlite";
        this.name = d.name || "db.sqlite3";
        this.user = d.user || "";
        this.password = d.password || "";
        this.host = d.host || "127.0.0.1";
        this.port = d.port || (this.engine === "mysql" ? "3306" : "5432");
        this.testUrl = d.testUrl || "/setup/database/test/";
      },

      onEngineChange() {
        this.testOk = null;
        this.testMessage = "";
        if (this.engine === "sqlite") {
          if (!this.name || this.name === "vettryx_hub") {
            this.name = "db.sqlite3";
          }
        } else if (this.engine === "postgresql") {
          if (!this.port || this.port === "3306") this.port = "5432";
          if (!this.host) this.host = "127.0.0.1";
          if (this.name === "db.sqlite3") this.name = "vettryx_hub";
        } else if (this.engine === "mysql") {
          if (!this.port || this.port === "5432") this.port = "3306";
          if (!this.host) this.host = "127.0.0.1";
          if (this.name === "db.sqlite3") this.name = "vettryx_hub";
        }
      },

      async testConnection() {
        this.testing = true;
        this.testOk = null;
        this.testMessage = "";

        try {
          const response = await fetch(this.testUrl, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": getCsrfToken(this.$el),
            },
            body: JSON.stringify({
              engine: this.engine,
              name: this.name,
              user: this.user,
              password: this.password,
              host: this.host,
              port: this.port,
            }),
          });
          const data = await response.json();
          this.testOk = Boolean(data.ok);
          this.testMessage = data.message || (data.ok ? "Conexão OK!" : "Falha na conexão.");
        } catch (_err) {
          this.testOk = false;
          this.testMessage = "Erro de rede ao tentar testar a conexão.";
        } finally {
          this.testing = false;
        }
      },
    }));

    // Passo 4 — Estado de carregamento durante provisionamento
    Alpine.data("vettryxSetupAdmin", () => ({
      submitting: false,
      startProvisioning() {
        this.submitting = true;
      },
    }));
  });
})();
