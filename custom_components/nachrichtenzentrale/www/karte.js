// Dashboard-Karte der Nachrichtenzentrale. Wird von der Integration selbst geladen.
const DOMAIN = "nachrichtenzentrale";
const STANDARD = { titel: "Nachrichten", bark: true, schnell: true, ausstehend: true, anzahl: 5 };
const STATUS = {
  gesendet: ["gut", "Gesendet"], teilweise: ["warnung", "Teilweise"], fehler: ["schlecht", "Fehler"],
  wartet: ["warnung", "Aufgehoben"], unterdrueckt: ["", "Nicht gesendet"],
};
const AUF = { ruhe: "nach der Ruhezeit", heim: "beim Heimkommen", jemand: "sobald jemand zuhause ist" };

/** Element bauen. Text wird nie als HTML gelesen. */
function el(tag, eigenschaften = {}, ...kinder) {
  const knoten = Object.assign(document.createElement(tag), eigenschaften);
  knoten.append(...kinder.flat().filter(Boolean));
  return knoten;
}

const STIL = `
  ha-card { padding: 16px; display: grid; gap: 14px; }
  .kopf, .zeile { display: flex; gap: 12px; align-items: center; }
  .kopf { justify-content: space-between; }
  h2 { margin: 0; font-size: var(--ha-font-size-xl, 1.25rem); font-weight: 500; }
  h3 { margin: 0 0 4px; font-size: .875rem; font-weight: 500; color: var(--secondary-text-color); }
  .mitte { flex: 1; min-width: 0; }
  .titel { font-weight: 500; overflow-wrap: anywhere; }
  .text { overflow-wrap: anywhere; white-space: pre-wrap; }
  .neben { color: var(--secondary-text-color); font-size: .8125rem; overflow-wrap: anywhere; }
  .liste { display: grid; gap: 10px; }
  .marke { flex: none; font-size: .8125rem; color: var(--secondary-text-color); }
  .gut { color: var(--success-color, #43a047); } .warnung { color: var(--warning-color, #ffa600); } .schlecht { color: var(--error-color, #db4437); }
  .knoepfe { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 8px; }
  button {
    font: inherit; color: var(--primary-text-color); background: var(--secondary-background-color); cursor: pointer;
    border: 1px solid var(--divider-color); border-radius: 10px; min-height: 44px; padding: 6px 12px;
  }
  .knoepfe button { display: flex; align-items: center; gap: 8px; text-align: left; overflow-wrap: anywhere; }
  button:disabled { opacity: .5; }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  img { width: 28px; height: 28px; border-radius: 6px; object-fit: contain; flex: none; }
`;

class NachrichtenzentraleKarte extends HTMLElement {
  static getStubConfig() { return { ...STANDARD }; }

  static getConfigForm() {
    const namen = {
      titel: "Überschrift", bark: "Bark-Status anzeigen", schnell: "Schnellnachrichten anzeigen",
      ausstehend: "Ausstehende Nachrichten anzeigen", anzahl: "Einträge aus dem Verlauf (0 blendet ihn aus)",
    };
    return {
      schema: [
        { name: "titel", selector: { text: {} } },
        { name: "anzahl", selector: { number: { min: 0, max: 50, mode: "box" } } },
        { name: "bark", selector: { boolean: {} } },
        { name: "schnell", selector: { boolean: {} } },
        { name: "ausstehend", selector: { boolean: {} } },
      ],
      computeLabel: (feld) => namen[feld.name] ?? feld.name,
    };
  }

  setConfig(config) {
    this._config = { ...STANDARD, ...config };
    if (this._abo) this._lade();
  }

  getCardSize() { return 3 + Math.ceil(this._config.anzahl); }
  getGridOptions() { return { columns: 12, min_columns: 6, rows: "auto" }; }

  set hass(hass) {
    this._hass = hass;
    if (this.isConnected) this._verbinde();
  }

  connectedCallback() { if (this._hass) this._verbinde(); }

  disconnectedCallback() {
    clearTimeout(this._warten);
    this._abo?.then((ende) => ende()).catch(() => {});
    this._abo = undefined;
  }

  _verbinde() {
    if (this._abo) return;
    // Mehrere Änderungen kurz nacheinander nur einmal laden.
    const spaeter = () => { clearTimeout(this._warten); this._warten = setTimeout(() => this._lade(), 200); };
    this._abo = this._hass.connection.subscribeMessage(spaeter, { type: `${DOMAIN}/abo` });
    this._abo.catch(() => {});
    this._lade();
  }

  async _lade() {
    try {
      this._daten = await this._hass.callWS({ type: `${DOMAIN}/karte`, anzahl: Number(this._config.anzahl) || 0 });
      this._zeige();
    } catch {
      this._zeige("Die Nachrichtenzentrale antwortet gerade nicht.");
      clearTimeout(this._warten);
      if (this.isConnected) this._warten = setTimeout(() => this._lade(), 15000);
    }
  }

  _hinweis(text) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message: text }, bubbles: true, composed: true }));
  }

  async _mache(knopf, aktion) {
    knopf.disabled = true;
    try { await aktion(); } catch (err) { this._hinweis(err.message ?? "Das hat nicht geklappt."); }
    knopf.disabled = false;
  }

  _knopf(text, beschreibung, aktion, ...davor) {
    const knopf = el("button", { type: "button", ariaLabel: beschreibung }, ...davor, el("span", {}, text));
    knopf.addEventListener("click", () => this._mache(knopf, aktion));
    return knopf;
  }

  _zeige(fehler) {
    const c = this._config;
    const d = this._daten;
    const zeit = (z) => new Date(z).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" });
    const ws = (befehl, daten) => this._hass.callWS({ type: `${DOMAIN}/${befehl}`, ...daten });
    const teile = [];
    if (fehler) teile.push(el("div", { className: "neben" }, fehler));
    else {
      if (c.schnell && d.schnell.length) {
        teile.push(el("div", { className: "knoepfe" }, d.schnell.map((s) => this._knopf(s.name, `${s.name} senden`, async () => {
          const r = await ws("schnell_senden", { schnell: s.id });
          this._hinweis(r.empfaenger.length ? `Gesendet an ${r.empfaenger.join(", ")}.` : "Kein Empfänger gewählt.");
        }, s.icon && el("img", { src: `${d.icon_url}/${s.icon}`, alt: "" })))));
      }
      const offen = [
        ...d.wartend.map((w) => [w, `Kommt ${AUF[w.auf]} an ${w.geraete.join(", ")}`]),
        ...d.erinnerungen.map((e) => [e, `Erinnerung ${zeit(e.zeit)}`]),
      ];
      if (c.ausstehend && offen.length) {
        teile.push(el("div", {}, el("h3", {}, "Steht noch aus"), el("div", { className: "liste" }, offen.map(([w, text]) =>
          el("div", { className: "zeile" },
            el("div", { className: "mitte" }, el("div", { className: "titel" }, w.titel), el("div", { className: "neben" }, text)),
            this._hass.user?.is_admin && this._knopf("Verwerfen", `${w.titel} verwerfen`, () => ws("verwerfen", { eintrag: w.id })))))));
      }
      if (Number(c.anzahl) > 0) {
        teile.push(el("div", {}, el("h3", {}, "Verlauf"), el("div", { className: "liste" }, d.verlauf.length ? d.verlauf.map((v) => {
          const [farbe, text] = STATUS[v.status] ?? ["", v.status];
          return el("div", { className: "zeile" }, el("div", { className: "mitte" },
            el("div", { className: "titel" }, v.titel),
            v.nachricht !== v.titel && el("div", { className: "text" }, v.nachricht),
            el("div", { className: "neben" }, [zeit(v.zeit), v.empfaenger.join(", ")].filter(Boolean).join(" · "))),
            el("span", { className: `marke ${farbe}` }, text));
        }) : el("div", { className: "neben" }, "Noch keine Nachrichten."))));
      }
    }
    const bark = !fehler && c.bark && d.bark && d.bark.erreichbar !== null
      && el("span", { className: `marke ${d.bark.erreichbar ? "gut" : "schlecht"}`, title: d.bark.fehler ?? "" },
        d.bark.erreichbar ? "Bark erreichbar" : "Bark nicht erreichbar");
    this._wurzel ??= this.attachShadow({ mode: "open" });
    this._wurzel.replaceChildren(el("style", { textContent: STIL }), el("ha-card", {},
      (c.titel || bark) && el("div", { className: "kopf" }, el("h2", {}, c.titel ?? ""), bark), ...teile));
  }
}

if (!customElements.get(`${DOMAIN}-karte`)) {
  customElements.define(`${DOMAIN}-karte`, NachrichtenzentraleKarte);
  (window.customCards ??= []).push({
    type: `${DOMAIN}-karte`, name: "Nachrichtenzentrale", preview: true,
    description: "Schnellnachrichten, ausstehende Nachrichten, Verlauf und Bark-Status",
  });
}
