const VERSION = "3.2.1";
const REITER = {
  nachrichten: "Nachrichten",
  schreiben: "Schreiben",
  empfaenger: "User",
  icons: "Icons",
  verlauf: "Verlauf",
  einstellungen: "Einstellungen",
};
const PRIO = {
  passive: "Leise",
  active: "Normal",
  time_sensitive: "Wichtig",
  critical: "Notfall",
};
const PRIO_ERKLAERUNG = {
  passive: "Kommt ohne Ton an.",
  active: "Kommt mit Ton an.",
  time_sensitive: "Kommt auch im Fokus-Modus durch.",
  critical: "Laut, auch bei Stummschaltung und in der Ruhezeit.",
};
const FEHLER = {
  verbindung: "Home Assistant antwortet nicht. Versuch es gleich noch einmal.",
  anmeldung: "Home Assistant hat die App nicht angemeldet. Starte die App neu.",
  integration_fehlt: "Installiere zuerst die Integration Nachrichtenzentrale im Marketplace und starte Home Assistant neu.",
  single_instance_allowed: "Die Nachrichtenzentrale ist schon eingerichtet, aber nicht geladen. Sieh unter Geräte & Dienste nach.",
  nicht_eingerichtet: "Die Nachrichtenzentrale ist nicht geladen. Sieh unter Geräte & Dienste nach.",
  ungueltige_adresse: "Die Adresse muss mit http:// oder https:// beginnen.",
  kein_bark: "Unter dieser Adresse antwortet kein Bark-Server.",
  nicht_erreichbar: "Der Bark-Server ist nicht erreichbar.",
  kein_bark_server: "Trag zuerst unter Einstellungen deinen Bark-Server ein.",
  name_leer: "Bitte einen Namen eingeben.",
  name_vorhanden: "Diesen Namen gibt es schon.",
  ungueltiger_key: "Bitte nur den Key eintragen, nicht die ganze Adresse.",
  dienst_unbekannt: "Dieses Gerät ist in Home Assistant nicht vorhanden.",
  unbekannt: "Das gibt es nicht mehr. Lade die Seite neu.",
  kein_bild: "Diese Datei ist kein Bild.",
  zu_gross: "Das Bild ist zu groß.",
  invalid_format: "Eine Eingabe ist ungültig.",
  wert_keine_zahl: "Bitte eine Zahl eintragen, zum Beispiel 21,5.",
  wert_leer: "Bitte einen Zustand eintragen.",
  entity_fehlt: "Bitte eine Entität auswählen.",
  lautsprecher_fehlt: "Diesen Lautsprecher gibt es in Home Assistant nicht mehr.",
  text_leer: "Bitte einen Titel oder Text eingeben.",
};
const GRUND = {
  ruhezeit: "Ruhezeit",
  niemand_zuhause: "Niemand zuhause",
  niemand_unterwegs: "Niemand unterwegs",
  doppelt: "Doppelt",
  kein_empfaenger: "Kein Empfänger gewählt",
};

const ANWESENHEIT = {
  egal: ["Immer", "An alle gewählten Empfänger."],
  jemand: ["Jemand zuhause", "An alle gewählten Empfänger, sobald irgendwer zuhause ist."],
  zuhause: ["Nur wer zuhause ist", "Nur an die User, die gerade zuhause sind."],
  unterwegs: ["Nur wer unterwegs ist", "Nur an die User, die gerade nicht zuhause sind."],
};

const BEDINGUNG = {
  ist: "wird zu", nicht: "ist nicht mehr", ueber: "steigt über", unter: "fällt unter", aendert: "ändert sich",
};

/** Enthält der Text alle gesuchten Wörter? */
const passt = (suche, ...texte) => {
  const alles = texte.flat(3).filter(Boolean).join(" ").toLocaleLowerCase("de");
  return suche.toLocaleLowerCase("de").split(/\s+/).every((wort) => alles.includes(wort));
};

/** Merkt sich pro Browser, was ausgeklappt ist. */
const merker = {
  lies() { try { return JSON.parse(localStorage.getItem("nz-offen")) ?? []; } catch { return []; } },
  setze(ids) { try { localStorage.setItem("nz-offen", JSON.stringify(ids)); } catch { /* dann eben nicht */ } },
};

const $ = (id) => document.getElementById(id);
const dialog = $("dialog");
let stand = null;
let reiter = "nachrichten";
let dashboards = null;

/** Element bauen. Text wird nie als HTML gelesen. */
function el(tag, eigenschaften = {}, ...kinder) {
  const knoten = document.createElement(tag);
  for (const [name, wert] of Object.entries(eigenschaften)) {
    if (wert === undefined || wert === null || wert === false) continue;
    if (name.startsWith("on")) knoten.addEventListener(name.slice(2), wert);
    else if (name in knoten && name !== "list" && name !== "type") knoten[name] = wert;
    else knoten.setAttribute(name, wert === true ? "" : wert);
  }
  knoten.append(...kinder.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return knoten;
}

async function rufe(type, daten = {}) {
  const pfad = type === "einrichten" || type.startsWith("lovelace/") ? type : `nachrichtenzentrale/${type}`;
  let antwort;
  try {
    const r = await fetch("befehl", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type: pfad, ...daten }),
    });
    if (!r.ok) throw new Error();
    antwort = await r.json();
  } catch {
    antwort = { fehler: "verbindung" };
  }
  if (antwort.fehler) throw Object.assign(new Error(FEHLER[antwort.fehler] ?? antwort.fehler), { code: antwort.fehler });
  return antwort.ergebnis;
}

let hinweisZeit;
function hinweis(text) {
  $("hinweis").textContent = text;
  // Neu öffnen legt den Hinweis auch über einen offenen Dialog.
  $("hinweis").hidePopover();
  $("hinweis").showPopover();
  clearTimeout(hinweisZeit);
  hinweisZeit = setTimeout(() => $("hinweis").hidePopover(), 4000);
}

/** Aktion mit gesperrtem Knopf ausführen, Fehler als Hinweis zeigen. */
async function mache(knopf, aktion) {
  knopf.disabled = true;
  try {
    await aktion();
  } catch (err) {
    hinweis(err.message);
  } finally {
    knopf.disabled = false;
  }
}

async function lade() {
  try {
    stand = await rufe("stand");
  } catch (err) {
    stand = null;
    if (["unknown_command", "nicht_eingerichtet"].includes(err.code)) zeigeEinrichtung();
    else zeigeFehler(err.message);
    return;
  }
  if (stand.version !== VERSION) {
    zeigeFehler(`Die App hat Version ${VERSION}, die Integration ${stand.version}. Aktualisiere beide und starte Home Assistant neu. Hilft das nicht, lade diese Seite neu.`);
    return;
  }
  zeige();
}

/** Bark-Status oben rechts, auf jeder Seite. */
function zeigeBark() {
  const b = stand?.bark;
  const feld = $("bark");
  feld.hidden = !stand?.bark_url;
  if (feld.hidden) return;
  const [farbe, text] = b.erreichbar === null ? ["", "Bark wird geprüft"]
    : b.erreichbar ? ["gut", "Bark erreichbar"] : ["schlecht", "Bark nicht erreichbar"];
  feld.className = `status ${farbe}`;
  feld.textContent = text;
  feld.title = b.fehler ?? "";
}

function zeigeFehler(text) {
  $("bark").hidden = true;
  $("reiter").replaceChildren();
  $("inhalt").replaceChildren(
    el("section", { className: "karte" }, el("div", { className: "innen allein" },
      el("p", {}, text), el("button", { onclick: lade }, "Erneut versuchen"))));
}

function zeigeEinrichtung() {
  $("bark").hidden = true;
  $("reiter").replaceChildren();
  const adresse = el("input", { id: "adresse", type: "url", placeholder: "https://bark.example.com" });
  const fehler = el("p", { className: "fehler", role: "alert", hidden: true });
  const knopf = el("button", { className: "wichtig" }, "Einrichten");
  const formular = el("form", {
    className: "innen allein",
    noValidate: true,
    onsubmit: async (e) => {
      e.preventDefault();
      knopf.disabled = true;
      fehler.hidden = true;
      try {
        await rufe("einrichten", { bark_url: adresse.value });
        reiter = "empfaenger";
        await lade();
      } catch (err) {
        fehler.textContent = err.message;
        fehler.hidden = false;
      }
      knopf.disabled = false;
    },
  },
    el("h2", {}, "Bark-Server eintragen"),
    el("p", { className: "leise" }, "Danach legst du deine Geräte an."),
    fehler,
    el("div", { className: "feld" },
      el("label", { htmlFor: "adresse" }, "Adresse deines Bark-Servers"),
      adresse,
      el("span", { className: "leise klein" }, "Leer lassen, wenn du nur die Home-Assistant-App nutzt.")),
    knopf);
  $("inhalt").replaceChildren(el("section", { className: "karte" }, formular));
}

function zeige() {
  $("reiter").replaceChildren(...Object.entries(REITER).map(([id, name]) =>
    el("button", {
      role: "tab",
      "aria-selected": String(id === reiter),
      onclick: () => { reiter = id; zeige(); lade(); },
    }, name)));
  $("reiter").querySelector("[aria-selected=true]").scrollIntoView({ block: "nearest", inline: "nearest" });
  zeigeBark();
  const seiten = { nachrichten, schreiben, empfaenger, icons, verlauf, einstellungen };
  $("inhalt").replaceChildren(...seiten[reiter]().filter(Boolean));
}

const iconUrl = (datei) => `${stand.icon_url}/${datei}`;
const iconName = (datei) => datei.replace(/-[0-9a-f]{16}\.\w+$/, "").replace(/\.\w+$/, "").replaceAll("_", " ")
  .replace(/^./, (z) => z.toLocaleUpperCase("de"));
const bild = (datei, ersatz) => datei
  ? el("img", { className: "bild", src: iconUrl(datei), alt: "" })
  : el("span", { className: "bild", "aria-hidden": "true" }, ersatz.trim().charAt(0).toUpperCase());
const karte = (titel, extra, ...inhalt) => el("section", { className: "karte" },
  el("div", { className: "kopf" }, el("h2", {}, titel), extra), ...inhalt);
const istVorlage = (text) => /\{\{|\{%/.test(text);

const istLautsprecher = (g) => g.art === "lautsprecher";
const lautsprecher = () => stand.empfaenger.filter(istLautsprecher);
const geraeteVon = (user) => stand.empfaenger.filter((g) => g.user === user && !istLautsprecher(g));
const hatEmpfaenger = (auswahl) => auswahl === null ? stand.empfaenger.some((g) => !istLautsprecher(g))
  : stand.empfaenger.some((g) => auswahl.includes(g.kuerzel) || auswahl.includes(`user:${g.user}`));

/** Auswahl in Worten: User mit Namen, einzelne Geräte mit Gerätenamen. */
function empfaengerText(auswahl) {
  const wirksam = auswahl ?? stand.optionen.standard_empfaenger;
  if (wirksam === null) return "Alle";
  return [
    ...stand.user.filter((u) => wirksam.includes(`user:${u.kuerzel}`)).map((u) => u.name),
    ...stand.empfaenger.filter((g) => wirksam.includes(g.kuerzel) && !wirksam.includes(`user:${g.user}`)).map((g) => g.anzeige),
  ].join(", ");
}

/** User ganz oder einzelne Geräte auswählen. */
function empfaengerWahl(start) {
  const gewaehlt = new Set(start ?? []);
  const knoten = el("div", { className: "userwahl" });
  const schalter = (wert, text) => el("label", {},
    el("input", {
      type: "checkbox", value: wert, checked: gewaehlt.has(wert),
      onchange: (ev) => {
        ev.target.checked ? gewaehlt.add(wert) : gewaehlt.delete(wert);
        if (wert.startsWith("user:")) {
          geraeteVon(wert.slice(5)).forEach((g) => gewaehlt.delete(g.kuerzel));
          zeichne();
          knoten.querySelector(`input[value="${wert}"]`).focus();
        }
      },
    }), text);
  const zeile = (name, chips) => el("div", { className: "userzeile", role: "group", "aria-label": name },
    el("span", { className: "name" }, name), el("div", { className: "wahl" }, chips));
  function zeichne() {
    const ohne = geraeteVon(null);
    knoten.replaceChildren(
      ...stand.user.map((u) => zeile(u.name, [
        schalter(`user:${u.kuerzel}`, "Alle Geräte"),
        ...(gewaehlt.has(`user:${u.kuerzel}`) ? [] : geraeteVon(u.kuerzel).map((g) => schalter(g.kuerzel, g.name))),
      ])),
      ...(ohne.length ? [zeile(stand.user.length ? "Ohne User" : "Geräte", ohne.map((g) => schalter(g.kuerzel, g.name)))] : []),
      ...(lautsprecher().length ? [zeile("Lautsprecher", lautsprecher().map((g) => schalter(g.kuerzel, g.name)))] : []));
    if (!knoten.children.length) knoten.append(el("span", { className: "leise" }, "Noch keine Geräte angelegt."));
  }
  zeichne();
  return { knoten, wert: () => [...gewaehlt] };
}

/* ---- Nachrichten ---- */

let suche = "";

function nachrichten() {
  const gruppen = new Map();
  for (const m of stand.meldungen) {
    const id = m.art === "regel" ? "regel" : m.gefunden ? m.quelle : m.quelle === "allgemein" ? "allgemein" : "weg";
    if (!gruppen.has(id)) gruppen.set(id, []);
    gruppen.get(id).push(m);
  }
  const besondere = {
    regel: ["Eigene Regeln", "Senden ohne Automation, sobald sich ein Zustand ändert."],
    allgemein: ["Ohne feste Automation", "Gilt für Aufrufe mit diesem Namen, egal woher sie kommen."],
    weg: ["Nicht mehr gefunden", "Die Automation wurde gelöscht oder sendet diese Nachricht nicht mehr."],
  };
  const rang = (id) => ["regel", null, "allgemein", "weg"].indexOf(id in besondere ? id : null);
  const sortiert = [...gruppen].sort((a, b) => rang(a[0]) - rang(b[0]));
  const offen = new Set(merker.lies());
  const liste = el("div", { className: "stapel" });
  const alle = el("button", {
    onclick: () => {
      const zu = sortiert.every(([id]) => offen.has(id));
      sortiert.forEach(([id]) => zu ? offen.delete(id) : offen.add(id));
      merker.setze([...offen]);
      zeichne();
    },
  });
  const beschrifte = () => {
    alle.textContent = sortiert.every(([id]) => offen.has(id)) ? "Alle einklappen" : "Alle ausklappen";
    alle.hidden = !sortiert.length || Boolean(suche.trim());
  };
  function gruppe([id, eintraege]) {
    const [name, text] = besondere[id] ?? [eintraege[0].name, eintraege[0].art === "script" ? "Skript" : null];
    const treffer = suche.trim() ? eintraege.filter((m) => passt(suche, name, suchtext(m))) : eintraege;
    if (!treffer.length) return null;
    const aus = id !== "regel" && eintraege[0].gefunden && !eintraege[0].aktiv;
    const knoten = el("details", { className: "karte gruppe", open: Boolean(suche.trim()) || offen.has(id) },
      el("summary", { className: "kopf" },
        el("h2", {}, name),
        el("span", { className: "reihe" },
          aus && el("span", { className: "marke warnung" }, "Ausgeschaltet"),
          el("span", { className: "leise klein" }, treffer.length === 1 ? "1 Nachricht" : `${treffer.length} Nachrichten`))),
      text && el("p", { className: "innen leise klein" }, text),
      ...treffer.map(nachrichtZeile));
    knoten.addEventListener("toggle", () => {
      if (suche.trim() || knoten.open === offen.has(id)) return;
      knoten.open ? offen.add(id) : offen.delete(id);
      merker.setze([...offen]);
      beschrifte();
    });
    return knoten;
  }
  function zeichne() {
    const karten = sortiert.map(gruppe).filter(Boolean);
    liste.replaceChildren(...karten);
    if (suche.trim() && !karten.length) liste.append(el("p", { className: "leise" }, "Keine passenden Nachrichten."));
    beschrifte();
  }
  zeichne();
  return [
    !stand.empfaenger.length && leereGeraete(),
    el("div", { className: "leiste" },
      el("input", { type: "search", "aria-label": "Nachrichten durchsuchen", placeholder: "Nachrichten durchsuchen", value: suche, oninput: (ev) => { suche = ev.target.value; zeichne(); } }),
      alle,
      el("button", { className: "wichtig", onclick: () => nachrichtDialog(neueRegel()) }, "Neue Regel")),
    liste,
    !stand.meldungen.some((m) => m.gefunden) && anleitung(),
  ];
}

/** Alles, was die Volltextsuche bei einer Nachricht findet. */
function suchtext(m) {
  const e = m.einstellungen;
  const r = m.regel;
  return [
    m.meldung, m.entity_id, e.titel, e.nachricht, e.url, e.kennung, e.erledigt_entity, e.icon && iconName(e.icon),
    empfaengerText(e.empfaenger), PRIO[e.wichtigkeit], ANWESENHEIT[e.anwesenheit][0], r && regelText(r),
    m.aufrufe.map((a) => [a.titel, a.nachricht, a.url, a.werte]),
  ];
}

const regelText = (r) => [r.entity_name ?? r.entity, BEDINGUNG[r.bedingung], r.bedingung !== "aendert" && r.wert, r.dauer > 0 && `seit ${r.dauer} Min.`].filter(Boolean).join(" ");

/** Leere Regel für den Dialog, gespeichert wird sie erst dort. */
function neueRegel() {
  return {
    schluessel: null, art: "regel", name: "", meldung: "", gefunden: true, eingestellt: false, aktiv: true,
    regel: { name: "", entity: "", bedingung: "ist", wert: "", dauer: 0, aktiv: true },
    einstellungen: {
      empfaenger: null, wichtigkeit: "active", titel: "", nachricht: "", url: "", icon: "", ton: "", ansage: "", ruhezeit: "leise",
      anwesenheit: "egal", nachholen: false, sperre: 0, sperre_art: "inhalt", ersetzen: "nein", kennung: "",
      erinnern: 0, erinnern_max: 3, erledigt_entity: "", erledigt_zustand: "", erledigt_ist: true,
    },
    aufrufe: [{ meldung: "", titel: "", nachricht: "", url: "", wichtigkeit: "", werte: ["name", "zustand", "vorher", "uhrzeit"] }],
  };
}

function leereGeraete() {
  return karte("Noch keine Geräte", null, el("div", { className: "innen" },
    el("p", {}, "Leg zuerst einen User an und füge seine Geräte hinzu."),
    el("button", { className: "wichtig", onclick: () => { reiter = "empfaenger"; zeige(); userDialog(); } }, "User anlegen")));
}

function anleitung() {
  return karte("Noch keine Automation gefunden", null, el("div", { className: "innen" },
    el("p", {}, "Leg oben eine Regel an oder benutz eine Automation. Hier erscheint jede, die die Aktion „Nachrichtenzentrale: Nachricht senden“ benutzt:"),
    el("pre", {}, "action: nachrichtenzentrale.senden\ndata:\n  meldung: akku_schwach\n  werte:\n    geraet: \"{{ geraet }}\""),
    el("p", { className: "leise klein" }, "„meldung“ brauchst du nur, wenn eine Automation verschiedene Nachrichten sendet. „werte“ kannst du hier als Platzhalter im Text verwenden."),
    el("button", { onclick: lade }, "Neu laden")));
}

function nachrichtZeile(m) {
  const e = m.einstellungen;
  const aus = m.aufrufe[0] ?? {};
  const r = m.regel;
  const an = hatEmpfaenger(e.empfaenger ?? stand.optionen.standard_empfaenger) && empfaengerText(e.empfaenger);
  const prio = e.wichtigkeit || (aus.wichtigkeit in PRIO ? aus.wichtigkeit : "active");
  const link = e.url || aus.url;
  return el("button", { className: "zeile", onclick: () => nachrichtDialog(m) },
    bild(e.icon, m.meldung || m.name),
    el("span", { className: "mitte" },
      el("span", { className: "titel" }, r ? m.name : m.meldung || e.titel || (m.gefunden ? "Nachricht" : m.name)),
      r && el("span", { className: "leise klein umbruch" }, regelText(r)),
      el("span", { className: "marken" },
        el("span", { className: `marke ${an ? "" : "warnung"}` }, an || "Kein Gerät"),
        el("span", { className: "marke" }, PRIO[prio]),
        link && el("span", { className: "marke" }, link.startsWith("/") ? "Dashboard" : "Link"),
        e.anwesenheit !== "egal" && el("span", { className: "marke" }, ANWESENHEIT[e.anwesenheit][0]),
        e.erinnern > 0 && el("span", { className: "marke" }, "Erinnert"),
        r && !r.aktiv && el("span", { className: "marke warnung" }, "Ausgeschaltet"),
        !m.eingestellt && el("span", { className: "marke" }, "Noch nicht angepasst"))));
}

function auswahl(name, optionen, gewaehlt, beiAenderung, mehrfach = false) {
  return el("div", { className: "wahl", role: mehrfach ? "group" : "radiogroup" },
    optionen.map(([wert, text]) => el("label", {},
      el("input", {
        type: mehrfach ? "checkbox" : "radio", name, value: wert,
        checked: mehrfach ? gewaehlt.includes(wert) : gewaehlt === wert,
        onchange: beiAenderung,
      }), text)));
}

const auswahlFeld = (id, optionen, gewaehlt) => el("select", { id },
  Object.entries(optionen).map(([wert, text]) => el("option", { value: wert, selected: wert === gewaehlt }, text)));
const zahl = (id, wert, min, max) => el("input", { id, type: "number", inputMode: "numeric", min, max, value: wert });

/** Knöpfe, die Platzhalter in ein Textfeld einfügen. */
function platzhalter(werte, ziel, danach = () => {}) {
  if (!werte.length) return null;
  return el("div", { className: "feld" },
    el("span", { className: "leise klein" }, "Platzhalter einfügen:"),
    el("div", { className: "reihe" }, [...new Set(werte)].map((wort) => el("button", {
      type: "button",
      onclick: () => {
        const f = ziel();
        f.setRangeText(`{${wort}}`, f.selectionStart, f.selectionEnd, "end");
        f.focus();
        danach();
      },
    }, `{${wort}}`))));
}

/** Entität suchen, dazu ein Feld für ihren Zustand. */
function entitaetFeld(id, start, zustand, ohne) {
  const jetzt = el("span", { className: "leise klein" });
  const treffer = el("datalist", { id: `l-${id}` });
  const zustaende = el("datalist", { id: `l-${id}-zustand` });
  let bekannt = [];
  let warten;
  const zeige = () => {
    const t = bekannt.find((x) => x.entity_id === eingabe.value.trim());
    jetzt.textContent = t ? `${t.name}, zurzeit: ${t.zustand}` : ohne;
    zustaende.replaceChildren(...(t ? [...new Set([t.zustand, ...t.zustaende])] : []).map((z) => el("option", { value: z })));
  };
  const finde = async () => {
    const text = eingabe.value.trim();
    try { bekannt = text ? await rufe("entitaeten", { suche: text }) : []; } catch { bekannt = []; }
    if (eingabe.value.trim() !== text) return;
    treffer.replaceChildren(...bekannt.map((x) => el("option", { value: x.entity_id }, x.name)));
    zeige();
  };
  const eingabe = el("input", {
    id: `f-${id}`, value: start, list: `l-${id}`, autocomplete: "off", spellcheck: false, placeholder: "Name oder Entität suchen",
    oninput: () => { zeige(); clearTimeout(warten); warten = setTimeout(finde, 250); },
  });
  const zustandEingabe = el("input", { id: `f-${id}-zustand`, "aria-label": "Zustand", value: zustand, list: `l-${id}-zustand`, autocomplete: "off", placeholder: "Zustand, z. B. on" });
  if (start) finde(); else zeige();
  return { eingabe, zustand: zustandEingabe, extra: [treffer, zustaende, jetzt], wert: () => eingabe.value.trim() };
}

/** „Erledigt, wenn“ für Erinnerungen. */
function zustandFeld(e) {
  const f = entitaetFeld("entity", e.erledigt_entity, e.erledigt_zustand, "Ohne Entität wird bis zur Höchstzahl erinnert.");
  const ist = auswahl("erledigtist", [["ja", "ist"], ["nein", "ist nicht mehr"]], e.erledigt_ist ? "ja" : "nein", null);
  return {
    knoten: el("div", {}, feld("Erledigt, wenn", "f-entity", f.eingabe, ...f.extra), feld("Zustand", "f-entity-zustand", ist, f.zustand)),
    wert: () => ({
      erledigt_entity: f.wert(), erledigt_zustand: f.zustand.value.trim(), erledigt_ist: ist.querySelector(":checked").value === "ja",
    }),
  };
}

/** „Wann“ für eigene Regeln. */
function regelFeld(r) {
  const name = el("input", { id: "f-regelname", value: r.name, placeholder: "z. B. Fenster offen", autocomplete: "off" });
  const f = entitaetFeld("regel", r.entity, r.wert, "Such nach einem Gerät, Sensor oder Schalter.");
  const bedingung = auswahlFeld("f-bedingung", BEDINGUNG, r.bedingung);
  bedingung.setAttribute("aria-label", "Bedingung");
  const dauer = zahl("f-dauer", r.dauer, 0, 1440);
  const aktiv = el("input", { type: "checkbox", checked: r.aktiv });
  const zeichne = () => {
    f.zustand.hidden = bedingung.value === "aendert";
    f.zustand.placeholder = ["ueber", "unter"].includes(bedingung.value) ? "Zahl, z. B. 21,5" : "Zustand, z. B. on";
  };
  bedingung.addEventListener("change", zeichne);
  zeichne();
  return {
    name,
    entity: f.wert,
    knoten: el("div", {},
      feld("Name", "f-regelname", name),
      feld("Wenn", "f-regel", f.eingabe, ...f.extra, bedingung, f.zustand),
      feld("Erst nach … Minuten", "f-dauer", dauer, el("span", { className: "leise klein" }, "Nur senden, wenn es so lange dabei bleibt. 0 heißt: sofort.")),
      el("label", { className: "haken" }, aktiv, "Regel eingeschaltet")),
    wert: () => ({
      name: name.value.trim(), entity: f.wert(), bedingung: bedingung.value,
      wert: bedingung.value === "aendert" ? "" : f.zustand.value.trim(), dauer: Number(dauer.value) || 0, aktiv: aktiv.checked,
    }),
  };
}

const feld = (name, id, ...inhalt) => el("div", { className: "feld" },
  id ? el("label", { htmlFor: id }, name) : el("span", { className: "name" }, name), ...inhalt);

function oeffne(titel, inhalt, knoepfe, absenden) {
  const fehler = el("p", { className: "fehler", role: "alert", hidden: true });
  const rollen = el("div", { className: "rollen" }, fehler, inhalt);
  const formular = el("form", {
    noValidate: true,
    onsubmit: async (e) => {
      e.preventDefault();
      const knopf = formular.querySelector(".unten .wichtig");
      if (knopf.disabled) return;
      knopf.disabled = true;
      fehler.hidden = true;
      try {
        await absenden();
        dialog.close();
        await lade();
      } catch (err) {
        fehler.textContent = err.message;
        fehler.hidden = false;
        rollen.scrollTop = 0;
      }
      knopf.disabled = false;
    },
  },
    el("div", { className: "oben" }, el("h2", { id: "dialogtitel" }, titel),
      el("button", { type: "button", onclick: () => dialog.close() }, "Schließen")),
    rollen,
    el("div", { className: "unten" }, ...knoepfe.filter(Boolean),
      el("span", { className: "ende" },
        el("button", { type: "button", onclick: () => dialog.close() }, "Abbrechen"),
        el("button", { className: "wichtig", type: "submit" }, "Speichern"))));
  dialog.setAttribute("aria-labelledby", "dialogtitel");
  dialog.replaceChildren(formular);
  if (!dialog.open) dialog.showModal();
}

function nachrichtDialog(m) {
  const e = structuredClone(m.einstellungen);
  const aus = m.aufrufe[0] ?? {};
  const mehrere = m.aufrufe.length > 1;
  // Titel und Text kommen nur noch bei älteren Automationen von dort.
  const werte = [...new Set([
    ...["titel", "nachricht"].filter((f) => m.aufrufe.some((a) => a[f])),
    ...m.aufrufe.flatMap((a) => a.werte),
  ])];
  const neu = m.schluessel === null;
  const regel = m.regel && regelFeld(m.regel);
  const name = neu ? "Neue Regel" : m.meldung ? `${m.name}: ${m.meldung}` : m.name;
  const ersatzTitel = () => regel ? regel.name.value.trim() || "Neue Regel" : m.name;

  const vorschau = el("div", { className: "vorschau", "aria-label": "Vorschau" });
  const titelFeld = el("input", { id: "f-titel", value: e.titel, placeholder: aus.titel || m.name || "Name der Regel", oninput: zeichne });
  const textFeld = el("textarea", { id: "f-text", value: e.nachricht, placeholder: aus.nachricht || "Text der Nachricht", oninput: zeichne });
  let zuletzt = textFeld;
  for (const f of [titelFeld, textFeld]) f.addEventListener("focus", () => { zuletzt = f; });

  function fuelle(text) {
    return text.replace(/\{(\w+)\}/g, (ganz, wort) => {
      if (wort === "titel" && aus.titel) return istVorlage(aus.titel) ? "…" : aus.titel;
      if (wort === "nachricht" && aus.nachricht) return istVorlage(aus.nachricht) ? "…" : aus.nachricht;
      return werte.includes(wort) ? `‹${wort}›` : ganz;
    });
  }
  function zeichne() {
    const vonAutomation = (text) => istVorlage(text) ? "Wird von der Automation ausgefüllt" : text;
    const titel = titelFeld.value ? fuelle(titelFeld.value) : vonAutomation(aus.titel || ersatzTitel());
    const text = textFeld.value ? fuelle(textFeld.value) : vonAutomation(aus.nachricht || (titelFeld.value ? "" : "Noch kein Text"));
    vorschau.replaceChildren(bild(e.icon, name), el("div", {}, el("strong", {}, titel), text));
  }

  // Empfänger
  let standard = e.empfaenger === null;
  const wahl = empfaengerWahl(e.empfaenger);
  wahl.knoten.hidden = standard;
  const empfaengerArt = auswahl("empfaengerart",
    [["standard", `Standard (${empfaengerText(null) || "niemand"})`], ["eigene", "Selbst wählen"]],
    standard ? "standard" : "eigene",
    (ev) => { standard = ev.target.value === "standard"; wahl.knoten.hidden = standard; });

  // Priorität
  const prioText = el("span", { className: "leise klein" });
  const vorgabe = aus.wichtigkeit in PRIO ? PRIO[aus.wichtigkeit] : aus.wichtigkeit ? "wechselt" : "Normal";
  if (!aus.wichtigkeit) e.wichtigkeit ??= "active";
  const setzePrio = () => {
    prioText.textContent = PRIO_ERKLAERUNG[e.wichtigkeit] ?? "Es gilt, was in der Automation steht.";
  };
  const prio = auswahl("prio", [...(aus.wichtigkeit ? [["", `Aus Automation (${vorgabe})`]] : []), ...Object.entries(PRIO)], e.wichtigkeit ?? "",
    (ev) => { e.wichtigkeit = ev.target.value || null; setzePrio(); });
  setzePrio();

  const iconWahl = iconFeld(e.icon, (datei) => { e.icon = datei; zeichne(); });

  // Link
  const link = linkFeld(e.url, aus.url);

  const ruhe = auswahlFeld("f-ruhe", {
    leise: "Leise zustellen", normal: "Ganz normal senden",
    sammeln: "Sammeln und danach zusammengefasst schicken", verwerfen: "Nicht senden, nur im Verlauf merken",
  }, e.ruhezeit);
  const ton = el("input", { id: "f-ton", value: e.ton, placeholder: "z. B. bell oder alarm" });

  const ansage = el("textarea", { id: "f-ansage", value: e.ansage ?? "", placeholder: "Titel und Text" });

  // Anwesenheit
  const nachholen = el("input", { type: "checkbox", checked: e.nachholen });
  const nachholenZeile = el("label", { className: "haken" }, nachholen, "Beim Heimkommen nachholen");
  const nachholenText = el("span", { className: "leise klein" }, "Wer nicht zuhause ist, bekommt die Nachricht bei der Rückkehr, höchstens 48 Stunden später.");
  const anwesendText = el("span", { className: "leise klein" });
  const ohnePerson = stand.user.filter((u) => !u.person).map((u) => u.name);
  const setzeAnwesend = () => {
    const proUser = ["zuhause", "unterwegs"].includes(e.anwesenheit);
    anwesendText.textContent = ANWESENHEIT[e.anwesenheit][1]
      + (proUser && ohnePerson.length ? ` Ohne verknüpfte Person immer dabei: ${ohnePerson.join(", ")}.` : "");
    nachholenZeile.hidden = nachholenText.hidden = !["jemand", "zuhause"].includes(e.anwesenheit);
  };
  const anwesend = auswahl("anwesenheit", Object.entries(ANWESENHEIT).map(([k, [t]]) => [k, t]), e.anwesenheit,
    (ev) => { e.anwesenheit = ev.target.value; setzeAnwesend(); });
  setzeAnwesend();

  // Doppelte
  const sperre = zahl("f-sperre", e.sperre, 0, 10080);
  const sperreArt = auswahlFeld("f-sperreart", {
    inhalt: "Nur bei gleichem Titel und Text", alle: "Auch wenn sich der Text unterscheidet",
  }, e.sperre_art);

  // Ersetzen
  const kennung = el("input", { id: "f-kennung", value: e.kennung, placeholder: "z. B. {sendung}" });
  const kennungFeld = feld("Kennung", "f-kennung", kennung,
    el("span", { className: "leise klein" }, "Nachrichten dieser Automation mit gleicher Kennung ersetzen sich gegenseitig, auch wenn es verschiedene sind."),
    platzhalter(m.aufrufe.flatMap((a) => a.werte), () => kennung));
  kennungFeld.hidden = e.ersetzen !== "kennung";
  const ersetzen = auswahl("ersetzen", [["nein", "Nein"], ["nachricht", "Diese Nachricht"], ["kennung", "Nach Kennung"]], e.ersetzen,
    (ev) => { e.ersetzen = ev.target.value; kennungFeld.hidden = e.ersetzen !== "kennung"; });

  // Erinnern
  const erinnern = zahl("f-erinnern", e.erinnern || 15, 1, 10080);
  const erinnernMax = zahl("f-erinnernmax", e.erinnern_max, 1, 50);
  const fertig = zustandFeld(e);
  let erinnert = e.erinnern > 0;
  const erinnernBlock = el("div", {}, feld("Alle … Minuten", "f-erinnern", erinnern),
    feld("Höchstens … Mal", "f-erinnernmax", erinnernMax), fertig.knoten);
  erinnernBlock.hidden = !erinnert;
  const erinnernAn = el("input", { type: "checkbox", checked: erinnert, onchange: (ev) => { erinnert = ev.target.checked; erinnernBlock.hidden = !erinnert; } });

  const daten = () => ({
    empfaenger: standard ? null : wahl.wert(), wichtigkeit: e.wichtigkeit, icon: e.icon,
    titel: titelFeld.value.trim(), nachricht: textFeld.value.trim(), url: link.wert(),
    ruhezeit: ruhe.value, ton: ton.value.trim(), ansage: ansage.value.trim(), anwesenheit: e.anwesenheit, nachholen: nachholen.checked,
    sperre: Number(sperre.value) || 0, sperre_art: sperreArt.value,
    ersetzen: e.ersetzen, kennung: kennung.value.trim(),
    erinnern: erinnert ? Number(erinnern.value) || 0 : 0, erinnern_max: Number(erinnernMax.value) || 1, ...fertig.wert(),
    name: m.name, meldung: m.meldung,
  });

  regel?.name.addEventListener("input", zeichne);
  zeichne();
  oeffne(name, el("div", {},
    vorschau,
    regel?.knoten,
    feld("Empfänger", null, empfaengerArt, wahl.knoten),
    feld("Priorität", null, prio, prioText),
    feld("Icon", null, iconWahl,
      !stand.icon_adresse && el("span", { className: "leise klein" }, "Home Assistant kennt seine eigene Adresse nicht, deshalb kommen Icons nicht an. Trag sie unter Einstellungen > System > Netzwerk ein.")),
    feld("Titel", "f-titel", titelFeld),
    feld("Text", "f-text", textFeld,
      (aus.titel || aus.nachricht) && el("span", { className: "leise klein" }, "Leere Felder übernehmen den Text der Automation."),
      platzhalter(werte, () => zuletzt, zeichne),
      mehrere && el("span", { className: "leise klein" }, `Diese Automation sendet hier ${m.aufrufe.length} Nachrichten ohne eigenen Namen. Alle benutzen diese Einstellungen. Gib ihnen in der Automation unter „meldung“ verschiedene Namen, um sie zu trennen.`)),
    feld("Beim Antippen öffnen", null, link.knoten),
    feld("Anwesenheit", null, anwesend, anwesendText, nachholenZeile, nachholenText),
    feld("In der Ruhezeit", "f-ruhe", ruhe),
    lautsprecher().length > 0 && el("details", { open: Boolean(e.ansage) }, el("summary", {}, "Ansage auf Lautsprechern"),
      feld("Gesprochener Text", "f-ansage", ansage,
        el("span", { className: "leise klein" }, "Leer lassen, um Titel und Text vorzulesen. Lautsprecher schweigen, wenn niemand zuhause ist, und in der Ruhezeit (außer bei Notfällen)."),
        platzhalter(werte, () => ansage))),
    el("details", { open: erinnert }, el("summary", {}, "Erinnern, bis es erledigt ist"),
      el("label", { className: "haken" }, erinnernAn, "Erinnerungen schicken"), erinnernBlock),
    el("details", { open: e.sperre > 0 || e.ersetzen !== "nein" }, el("summary", {}, "Doppelte und ältere Nachrichten"),
      feld("Gleiche Nachricht frühestens nach … Minuten wieder", "f-sperre", sperre, el("span", { className: "leise klein" }, "0 heißt: immer senden.")),
      feld("Was als gleich zählt", "f-sperreart", sperreArt),
      feld("Ältere Nachricht auf dem Gerät ersetzen", null, ersetzen), kennungFeld),
    el("details", { open: Boolean(e.ton) }, el("summary", {}, "Ton"), feld("Bark-Ton", "f-ton", ton)),
  ), [
    el("button", {
      type: "button",
      onclick: (ev) => mache(ev.target, async () => {
        const fest = (text) => text && !istVorlage(text) ? text : undefined;
        const r = await rufe("meldung_testen", {
          daten: { ...daten(), name: ersatzTitel() }, titel: fest(aus.titel) ?? ersatzTitel(), nachricht: fest(aus.nachricht) ?? "Probe",
          ...(fest(aus.url) && { url: aus.url }),
          ...(aus.wichtigkeit in PRIO && { wichtigkeit: aus.wichtigkeit }),
          ...(regel?.entity() && { entity: regel.entity() }),
        });
        hinweis(ergebnisText(r));
      }),
    }, "Probe senden"),
    (m.eingestellt || m.regel) && !neu && el("button", {
      type: "button", className: "weg",
      onclick: (ev) => mache(ev.target, async () => {
        const frage = m.regel ? `Regel „${m.name}“ löschen?` : m.gefunden ? "Alle Einstellungen dieser Nachricht zurücksetzen?" : "Diese Einstellungen löschen?";
        if (!confirm(frage)) return;
        if (m.regel) await rufe("regel_loeschen", { regel: m.quelle.slice(6) });
        else await rufe("meldung_loeschen", { schluessel: m.schluessel });
        dialog.close();
        await lade();
      }),
    }, m.gefunden && !m.regel ? "Zurücksetzen" : "Löschen"),
  ], async () => {
    if (regel) {
      const { name: _, meldung: __, ...rest } = daten();
      await rufe("regel_speichern", { ...(!neu && { regel: m.quelle.slice(6) }), ausloeser: regel.wert(), daten: rest });
      merker.setze([...new Set([...merker.lies(), "regel"])]);
    } else await rufe("meldung_speichern", { schluessel: m.schluessel, daten: daten() });
    hinweis("Gespeichert.");
  });
}

function ergebnisText(r) {
  if (r.status === "unterdrueckt") return `Nicht gesendet: ${GRUND[r.grund] ?? r.grund}.`;
  if (r.status === "wartet") return `Aufgehoben für ${r.wartet.join(", ")}.`;
  const fehler = Object.entries(r.fehler).map(([name, grund]) => `${name}: ${grund}`).join("; ");
  return fehler ? `Teilweise gesendet. ${fehler}` : `Gesendet an ${r.empfaenger.join(", ")}.`;
}

/** Dropdown mit Vorschau. Ein normales Auswahlfeld kann keine Bilder zeigen. */
function iconFeld(start, gewaehlt) {
  let icon = start;
  const name = (datei) => datei ? iconName(datei) : "Kein Icon";
  const inhalt = (datei) => [
    datei ? el("img", { src: iconUrl(datei), alt: "" }) : el("span", { className: "leer", "aria-hidden": "true" }),
    el("span", { className: "iconname" }, name(datei)),
  ];
  const liste = el("div", { className: "iconliste", role: "listbox", "aria-label": "Icon", popover: "auto" });
  const knopf = el("button", { type: "button", className: "iconknopf", "aria-haspopup": "listbox", "aria-expanded": "false", popoverTargetElement: liste });
  const waehle = (datei) => {
    icon = datei;
    knopf.replaceChildren(...inhalt(icon));
    knopf.setAttribute("aria-label", `Icon: ${name(icon)}`);
    gewaehlt(datei);
  };
  // Unter dem Knopf öffnen, bei wenig Platz darüber. Wandert beim Scrollen mit.
  const platziere = (ev) => {
    if (ev?.target === liste) return;
    const r = knopf.getBoundingClientRect();
    const unten = innerHeight - r.bottom - 12;
    const oben = r.top - 12;
    const nachUnten = unten >= 260 || unten >= oben;
    Object.assign(liste.style, {
      left: `${r.left}px`, width: `${r.width}px`, maxHeight: `${Math.min(360, nachUnten ? unten : oben)}px`,
      top: nachUnten ? `${r.bottom + 4}px` : "auto", bottom: nachUnten ? "auto" : `${innerHeight - r.top + 4}px`,
    });
  };
  const markiere = (option) => {
    option.focus({ preventScroll: true });
    liste.scrollTop = option.offsetTop - (liste.clientHeight - option.offsetHeight) / 2;
  };

  liste.addEventListener("beforetoggle", (ev) => {
    if (ev.newState !== "open") return;
    liste.replaceChildren(...["", ...stand.icons].map((datei) => el("button", {
      type: "button", role: "option", tabIndex: -1, "aria-selected": String(icon === datei),
      onclick: () => { waehle(datei); liste.hidePopover(); knopf.focus(); },
    }, ...inhalt(datei))));
    platziere();
  });
  liste.addEventListener("toggle", (ev) => {
    const offen = ev.newState === "open";
    knopf.setAttribute("aria-expanded", String(offen));
    for (const art of ["scroll", "resize"]) {
      if (offen) addEventListener(art, platziere, true);
      else removeEventListener(art, platziere, true);
    }
    if (offen) markiere(liste.querySelector("[aria-selected=true]") ?? liste.firstChild);
  });
  liste.addEventListener("keydown", (ev) => {
    const alle = [...liste.children];
    const i = alle.indexOf(document.activeElement);
    const ziel = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: alle.length - 1 }[ev.key];
    if (ev.key === "Tab") liste.hidePopover();
    if (ziel === undefined) return;
    ev.preventDefault();
    markiere(alle[Math.max(0, Math.min(alle.length - 1, ziel))]);
  });
  knopf.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") { ev.preventDefault(); liste.showPopover(); }
  });
  knopf.replaceChildren(...inhalt(icon));
  knopf.setAttribute("aria-label", `Icon: ${name(icon)}`);
  return el("div", { className: "iconfeld" }, knopf, liste, hochladen(waehle));
}

function linkFeld(url, ausAutomation) {
  let art = !url ? "automation" : url.startsWith("/") ? "dashboard" : "adresse";
  const adresse = el("input", { type: "url", "aria-label": "Webadresse", placeholder: "https://…", value: art === "adresse" ? url : "" });
  const board = el("select", { "aria-label": "Dashboard" });
  const ansicht = el("select", { "aria-label": "Ansicht" });
  const boards = el("div", { className: "feld" }, board, ansicht);
  const [, startBoard = "", startAnsicht = ""] = art === "dashboard" ? url.match(/^\/([^/]+)\/?(.*)$/) ?? [] : [];
  let geladen = false;

  async function ansichten(gewaehlt = "") {
    const pfad = board.value;
    let views = [];
    try {
      const config = await rufe("lovelace/config", { url_path: pfad === "lovelace" ? null : pfad });
      views = (config.views ?? []).filter((v) => !v.subview).map((v, i) => [v.path ?? String(i), v.title ?? v.path ?? `Ansicht ${i + 1}`]);
    } catch { /* Automatisch erzeugte Dashboards haben keine feste Liste. */ }
    if (board.value !== pfad) return;
    if (gewaehlt && !views.some(([p]) => p === gewaehlt)) views.push([gewaehlt, gewaehlt]);
    ansicht.replaceChildren(el("option", { value: "" }, "Erste Ansicht"),
      ...views.map(([p, t]) => el("option", { value: p, selected: p === gewaehlt }, t)));
    ansicht.hidden = !views.length;
  }
  async function ladeBoards() {
    if (geladen) return;
    geladen = true;
    if (startBoard) board.replaceChildren(el("option", { value: startBoard }, startBoard));
    try {
      dashboards ??= await rufe("lovelace/dashboards/list");
    } catch (err) {
      geladen = false;
      hinweis(err.message);
      return;
    }
    const liste = dashboards.map((d) => [d.url_path, d.title]);
    if (!liste.some(([p]) => p === "lovelace")) liste.unshift(["lovelace", "Übersicht"]);
    if (startBoard && !liste.some(([p]) => p === startBoard)) liste.push([startBoard, startBoard]);
    board.replaceChildren(...liste.map(([p, t]) => el("option", { value: p, selected: p === startBoard }, t)));
    await ansichten(startAnsicht);
  }
  board.addEventListener("change", () => ansichten());
  function zeichne() {
    adresse.hidden = art !== "adresse";
    boards.hidden = art !== "dashboard";
    if (art === "dashboard") ladeBoards();
  }
  zeichne();
  return {
    knoten: el("div", { className: "feld" },
      auswahl("link", [["automation", ausAutomation ? "Aus Automation" : "Nichts"], ["dashboard", "Dashboard"], ["adresse", "Webadresse"]],
        art, (ev) => { art = ev.target.value; zeichne(); }),
      adresse, boards),
    wert() {
      if (art === "adresse") return adresse.value.trim();
      if (art === "dashboard") return board.value ? `/${board.value}${ansicht.value ? `/${ansicht.value}` : ""}` : url;
      return "";
    },
  };
}

/* ---- Icons ---- */

/** Bild auf 256 × 256 Punkte bringen, Seitenverhältnis bleibt. */
async function verkleinere(datei) {
  const adresse = URL.createObjectURL(datei);
  try {
    const quelle = new Image();
    quelle.src = adresse;
    await quelle.decode();
    const flaeche = el("canvas", { width: 256, height: 256 });
    const breite = quelle.naturalWidth || 256;
    const hoehe = quelle.naturalHeight || 256;
    const faktor = 256 / Math.max(breite, hoehe);
    flaeche.getContext("2d").drawImage(quelle,
      (256 - breite * faktor) / 2, (256 - hoehe * faktor) / 2, breite * faktor, hoehe * faktor);
    return flaeche.toDataURL("image/png").split(",")[1];
  } catch {
    throw new Error(FEHLER.kein_bild);
  } finally {
    URL.revokeObjectURL(adresse);
  }
}

function hochladen(fertig) {
  const eingabe = el("input", {
    type: "file", accept: "image/*", hidden: true,
    onchange: () => mache(knopf, async () => {
      const datei = eingabe.files[0];
      if (!datei) return;
      eingabe.value = "";
      const name = await rufe("icon_hochladen", { name: datei.name.replace(/\.\w+$/, ""), daten: await verkleinere(datei) });
      if (!stand.icons.includes(name)) stand.icons = [...stand.icons, name].sort();
      fertig(name);
    }),
  });
  const knopf = el("button", { type: "button", onclick: () => eingabe.click() }, "Bild hochladen");
  return el("div", {}, eingabe, knopf);
}

function icons() {
  return [karte("Icons", hochladen(() => { hinweis("Icon gespeichert."); zeige(); }), el("div", { className: "innen" },
    el("p", { className: "leise klein" }, "Alle Icons liegen in Home Assistant im Ordner config/nachrichtenzentrale/icons. Sie sind ohne Anmeldung abrufbar, damit die Bark-App sie laden kann."),
    stand.icons.length
      ? el("div", { className: "sammlung" }, stand.icons.map((datei) => {
          const benutzt = stand.meldungen.filter((m) => m.einstellungen.icon === datei).length;
          return el("figure", {},
            el("img", { src: iconUrl(datei), alt: "", loading: "lazy" }),
            el("figcaption", {}, iconName(datei)),
            el("button", {
              className: "weg", "aria-label": `${iconName(datei)} löschen`,
              onclick: (ev) => mache(ev.target, async () => {
                const zusatz = benutzt ? ` Es wird in ${benutzt === 1 ? "einer Nachricht" : `${benutzt} Nachrichten`} benutzt.` : "";
                if (!confirm(`Icon „${iconName(datei)}“ löschen?${zusatz}`)) return;
                await rufe("icon_loeschen", { datei });
                await lade();
              }),
            }, "Löschen"));
        }))
      : el("p", {}, "Noch keine Icons vorhanden.")))];
}

/* ---- Schreiben ---- */

function schreiben() {
  if (!stand.empfaenger.length) return [leereGeraete()];
  const schnelle = Object.entries(stand.schnell);
  const wahl = empfaengerWahl([]);
  const titel = el("input", { id: "w-titel", placeholder: "Nachricht" });
  const text = el("textarea", { id: "w-text", placeholder: "z. B. Essen ist fertig" });
  let icon = "";
  let prio = "active";
  const erklaerung = el("span", { className: "leise klein" }, PRIO_ERKLAERUNG[prio]);
  const link = linkFeld("", "");
  const knopf = el("button", { className: "wichtig" }, "Senden");
  const daten = () => ({
    empfaenger: wahl.wert(), titel: titel.value, nachricht: text.value, wichtigkeit: prio, icon, url: link.wert(),
  });
  const pruefe = () => { if (!wahl.wert().length) throw new Error("Bitte mindestens einen Empfänger wählen."); };
  const merken = el("button", {
    type: "button",
    onclick: () => mache(merken, async () => {
      pruefe();
      if (!titel.value.trim() && !text.value.trim()) throw new Error(FEHLER.text_leer);
      const name = prompt("Wie soll der Knopf heißen?", (titel.value.trim() || text.value.trim()).slice(0, 60));
      if (!name?.trim()) return;
      await rufe("schnell_speichern", { daten: { name, ...daten() } });
      await lade();
      hinweis("Schnellnachricht gespeichert.");
    }),
  }, "Als Schnellnachricht speichern");
  return [schnelle.length > 0 && karte("Schnellnachrichten", null, ...schnelle.map(([id, s]) => el("div", { className: "zeile" },
    bild(s.icon, s.name),
    el("span", { className: "mitte" }, el("span", { className: "titel" }, s.name),
      el("span", { className: "leise klein" }, `An ${empfaengerText(s.empfaenger) || "niemanden"}`)),
    el("span", { className: "reihe" },
      el("button", { "aria-label": `${s.name} senden`, onclick: (ev) => mache(ev.target, async () => hinweis(ergebnisText(await rufe("schnell_senden", { schnell: id })))) }, "Senden"),
      el("button", {
        className: "weg", "aria-label": `${s.name} löschen`,
        onclick: (ev) => mache(ev.target, async () => {
          if (!confirm(`Schnellnachricht „${s.name}“ löschen?`)) return;
          await rufe("schnell_loeschen", { schnell: id });
          await lade();
        }),
      }, "Löschen"))))), karte("Nachricht schreiben", null, el("form", {
    className: "innen", noValidate: true,
    onsubmit: (ev) => {
      ev.preventDefault();
      mache(knopf, async () => {
        pruefe();
        const r = await rufe("schreiben", daten());
        text.value = titel.value = "";
        hinweis(ergebnisText(r));
      });
    },
  },
    feld("An", null, wahl.knoten),
    feld("Titel", "w-titel", titel),
    feld("Text", "w-text", text),
    feld("Priorität", null, auswahl("wprio", Object.entries(PRIO), prio, (ev) => { prio = ev.target.value; erklaerung.textContent = PRIO_ERKLAERUNG[prio]; }), erklaerung),
    el("details", {}, el("summary", {}, "Icon und Link"),
      feld("Icon", null, iconFeld("", (datei) => { icon = datei; })),
      feld("Beim Antippen öffnen", null, link.knoten)),
    el("div", { className: "reihe" }, knopf, merken)))];
}

/* ---- User ---- */

function empfaenger() {
  const geraet = (g) => el("div", { className: "zeile" },
    el("span", { className: "mitte" },
      el("span", { className: "titel" }, g.name),
      el("span", { className: "leise klein" }, g.art === "bark" ? `Bark, Key endet auf ${g.key_ende}` : `Home-Assistant-App, ${g.dienst.replace("notify.mobile_app_", "")}`)),
    el("span", { className: "reihe" },
      el("button", {
        "aria-label": `${g.anzeige} testen`,
        onclick: (ev) => mache(ev.target, async () => hinweis(ergebnisText(await rufe("empfaenger_testen", { kuerzel: g.kuerzel })))),
      }, "Testen"),
      el("button", { "aria-label": `${g.anzeige} bearbeiten`, onclick: () => geraetDialog(g) }, "Bearbeiten")));
  const ohne = geraeteVon(null);
  return [
    el("div", { className: "kopfzeile" },
      el("p", { className: "leise" }, "Jeder User hat seine eigenen Geräte. Nachrichten gehen an den User oder an einzelne Geräte."),
      el("button", { className: "wichtig", onclick: () => userDialog() }, "User anlegen")),
    ...stand.user.map((u) => karte(u.name,
      el("span", { className: "reihe" },
        u.zuhause !== null && el("span", { className: `marke ${u.zuhause ? "gut" : ""}` }, u.zuhause ? "Zuhause" : "Unterwegs"),
        el("button", { "aria-label": `${u.name} bearbeiten`, onclick: () => userDialog(u) }, "Bearbeiten")),
      ...geraeteVon(u.kuerzel).map(geraet),
      el("div", { className: "zeile" }, el("button", { onclick: () => geraetDialog(null, u.kuerzel) }, "Gerät hinzufügen")))),
    ohne.length > 0 && karte("Ohne User", null,
      el("p", { className: "innen leise klein" }, "Öffne ein Gerät und ordne es einem User zu."), ...ohne.map(geraet)),
    karte("Lautsprecher", el("button", { onclick: () => lautsprecherDialog() }, "Hinzufügen"),
      el("p", { className: "innen leise klein" }, "Lesen Nachrichten vor, z. B. auf dem HomePod. Zur Auswahl stehen die Lautsprecher aus Music Assistant. Echo-Geräte erscheinen, sobald du in Home Assistant die Integration „Alexa Devices“ einrichtest."),
      ...lautsprecher().map((g) => el("div", { className: "zeile" },
        el("span", { className: "mitte" }, el("span", { className: "titel" }, g.name),
          el("span", { className: "leise klein" }, stand.lautsprecher.find((l) => l.entity_id === g.dienst)?.name ?? `${g.dienst} fehlt`)),
        el("span", { className: "reihe" },
          el("button", { "aria-label": `${g.name} testen`, onclick: (ev) => mache(ev.target, async () => hinweis(ergebnisText(await rufe("empfaenger_testen", { kuerzel: g.kuerzel })))) }, "Testen"),
          el("button", { "aria-label": `${g.name} bearbeiten`, onclick: () => lautsprecherDialog(g) }, "Bearbeiten"))))),
    !stand.user.length && !ohne.length && karte("Noch keine User", null, el("p", { className: "innen" }, "Leg den ersten User an, danach fügst du seine Geräte hinzu.")),
  ];
}

function lautsprecherDialog(alt) {
  const alle = stand.lautsprecher;
  const name = el("input", { id: "l-name", value: alt?.name ?? "", placeholder: "z. B. Küche", autocomplete: "off" });
  const beschreibung = (l) => `${l.name}${l.erreichbar ? "" : " (nicht erreichbar)"}`;
  const entity = auswahlFeld("l-geraet", Object.fromEntries(alle.map((l) => [l.entity_id, beschreibung(l)])), alt?.dienst);
  const art = el("span", { className: "leise klein" });
  const laut = zahl("l-laut", alt?.lautstaerke ?? 0, 0, 100);
  const signal = el("input", { type: "checkbox", checked: alt?.signalton ?? true });
  const extra = el("div", {}, feld("Lautstärke in Prozent", "l-laut", laut, el("span", { className: "leise klein" }, "Nur für die Ansage. 0 heißt: unverändert.")),
    el("label", { className: "haken" }, signal, "Vorher einen Signalton spielen"));
  const zeichne = () => {
    const l = alle.find((x) => x.entity_id === entity.value);
    art.textContent = !l ? "" : l.ansage ? "Unterbricht Musik und spielt sie danach weiter."
      : "Beendet laufende Musik. Nimm besser einen Lautsprecher aus Music Assistant.";
    extra.hidden = !l?.lautstaerke;
  };
  entity.addEventListener("change", zeichne);
  zeichne();
  oeffne(alt ? alt.name : "Lautsprecher hinzufügen", alle.length ? el("div", {},
    feld("Lautsprecher", "l-geraet", entity, art), feld("Name", "l-name", name), extra)
    : el("p", {}, "Kein Lautsprecher gefunden. Richte in Home Assistant zuerst „Music Assistant“ ein, für Echo-Geräte „Alexa Devices“."), [
    alt && el("button", {
      type: "button", className: "weg",
      onclick: (ev) => mache(ev.target, async () => {
        if (!confirm(`Lautsprecher „${alt.name}“ löschen?`)) return;
        await rufe("empfaenger_loeschen", { kuerzel: alt.kuerzel });
        dialog.close();
        await lade();
      }),
    }, "Löschen"),
  ], () => rufe("empfaenger_speichern", {
    ...(alt && { kuerzel: alt.kuerzel }), art: "lautsprecher", name: name.value, wert: entity.value ?? "",
    lautstaerke: Number(laut.value) || 0, signalton: signal.checked,
  }));
}

/** Einstellungen: Dienst und Stimme. */
function spracheKarte(formular) {
  const o = stand.optionen;
  const dienst = auswahlFeld("s-tts", { "": "Automatisch", ...Object.fromEntries(stand.tts_dienste.map((d) => [d.entity_id, d.name])) }, o.tts_dienst);
  const stimme = auswahlFeld("s-stimme", { "": "Standard" }, "");
  const stimmeFeld = feld("Stimme", "s-stimme", stimme);
  const ladeStimmen = async (gewaehlt) => {
    const id = dienst.value;
    stimmeFeld.hidden = !id;
    let liste = [];
    if (id) try { liste = await rufe("stimmen", { dienst: id }); } catch (err) { hinweis(err.message); }
    if (dienst.value !== id) return;
    stimme.replaceChildren(...[["", "Standard"], ...liste.map((v) => [v.id, v.name])].map(([v, t]) => el("option", { value: v, selected: v === gewaehlt }, t)));
  };
  dienst.addEventListener("change", () => ladeStimmen(""));
  ladeStimmen(o.tts_stimme);
  return formular("Sprachausgabe", () => rufe("optionen", { daten: { tts_dienst: dienst.value, tts_stimme: dienst.value ? stimme.value : "" } }),
    feld("Sprachdienst", "s-tts", dienst), stimmeFeld,
    el("p", { className: "leise klein" }, "Echo-Geräte sprechen immer mit der Stimme von Alexa."));
}

const appName = (dienst) => dienst.replace("notify.mobile_app_", "").replaceAll("_", " ");

function userDialog(alt) {
  const name = el("input", { id: "u-name", value: alt?.name ?? "", placeholder: "z. B. Max", autocomplete: "off" });
  const person = auswahlFeld("u-person", { "": "Keine", ...Object.fromEntries(stand.personen.map((p) => [p.entity_id, p.name])) }, alt?.person ?? "");
  const dienste = [...new Set([...stand.dienste, ...(alt?.ersatz ? [alt.ersatz] : [])])];
  const ersatz = auswahlFeld("u-ersatz", { "": "Keiner", ...Object.fromEntries(dienste.map((d) => [d, appName(d)])) }, alt?.ersatz ?? "");
  person.addEventListener("change", () => { if (!name.value && person.value) name.value = person.selectedOptions[0].text; });
  oeffne(alt ? alt.name : "User anlegen", el("div", {},
    feld("Name", "u-name", name),
    feld("Person in Home Assistant", "u-person", person,
      el("span", { className: "leise klein" }, "Damit weiß die Nachrichtenzentrale, ob der User zuhause ist.")),
    feld("Ersatzweg", "u-ersatz", ersatz,
      el("span", { className: "leise klein" }, "Schlägt Bark auf allen Geräten fehl, geht die Nachricht an die Home-Assistant-App auf diesem Gerät.")),
  ), [
    alt && el("button", {
      type: "button", className: "weg",
      onclick: (ev) => mache(ev.target, async () => {
        if (!confirm(`User „${alt.name}“ löschen? Die Geräte bleiben ohne User erhalten.`)) return;
        await rufe("user_loeschen", { kuerzel: alt.kuerzel });
        dialog.close();
        await lade();
      }),
    }, "Löschen"),
  ], () => rufe("user_speichern", { ...(alt && { kuerzel: alt.kuerzel }), name: name.value, person: person.value, ersatz: ersatz.value }));
}

/** Bark-Key aus einem QR-Code, einer ganzen Adresse oder dem Key selbst lesen. */
function leseBark(text) {
  const roh = text.trim();
  if (/^[A-Za-z0-9_-]+$/.test(roh)) return { key: roh, server: null };
  let url;
  try { url = new URL(roh); } catch { return null; }
  if (!/^https?:$/.test(url.protocol)) return null;
  // Hinter dem Key kann in kopierten Beispielen noch Text stehen, davor ein Unterordner.
  const teile = url.pathname.split("/").filter(Boolean);
  const key = teile.find((t) => /^[A-Za-z0-9]{16,}$/.test(t)) ?? teile.at(-1);
  return key && /^[A-Za-z0-9_-]+$/.test(key) ? { key, server: url.host } : null;
}

const gleicherServer = (host) => { try { return new URL(stand.bark_url).host === host; } catch { return true; } };

let qrLeser;
/** Der QR-Leser ist groß und wird erst geladen, wenn man ihn braucht. */
const ladeQr = () => qrLeser ??= new Promise((fertig, fehler) => {
  document.head.append(el("script", {
    src: "www/jsqr/jsQR.js", onload: () => fertig(globalThis.jsQR),
    onerror: () => { qrLeser = undefined; fehler(new Error("Der QR-Leser konnte nicht geladen werden.")); },
  }));
});

/** QR-Code mit der Kamera dieses Geräts lesen, ersatzweise aus einem Foto. */
function scanFeld(gefunden) {
  const video = el("video", { muted: true, playsInline: true, "aria-label": "Kamerabild" });
  const text = el("p", { className: "leise klein", role: "status" });
  const flaeche = el("canvas");
  let strom;
  let lauf = 0;

  async function lies(quelle, breite, hoehe) {
    const jsQR = await ladeQr();
    const faktor = Math.min(1, 900 / Math.max(breite, hoehe));
    flaeche.width = Math.round(breite * faktor);
    flaeche.height = Math.round(hoehe * faktor);
    const stift = flaeche.getContext("2d", { willReadFrequently: true });
    stift.drawImage(quelle, 0, 0, flaeche.width, flaeche.height);
    const punkte = stift.getImageData(0, 0, flaeche.width, flaeche.height);
    return jsQR(punkte.data, punkte.width, punkte.height)?.data ?? null;
  }
  function stoppe() {
    lauf++;
    strom?.getTracks().forEach((spur) => spur.stop());
    strom = undefined;
    video.srcObject = null;
    video.hidden = true;
  }
  function schliesse() { stoppe(); bereich.hidden = true; knopf.hidden = false; }
  function pruefe(code) {
    if (code === null) return false;
    if (gefunden(code)) { schliesse(); knopf.focus(); return true; }
    text.textContent = "Das ist kein QR-Code aus der Bark-App.";
    return false;
  }
  async function starte() {
    knopf.hidden = true;
    bereich.hidden = false;
    video.hidden = true;
    text.textContent = "Kamera wird geöffnet …";
    const meiner = ++lauf;
    try {
      // Ohne HTTPS gibt der Browser die Kamera nicht frei.
      if (!navigator.mediaDevices?.getUserMedia) throw new DOMException("", "NotSupportedError");
      const neu = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      if (meiner !== lauf) { neu.getTracks().forEach((spur) => spur.stop()); return; }
      strom = neu;
      video.srcObject = strom;
      video.hidden = false;
      await video.play();
      text.textContent = "Halte die Kamera auf den QR-Code in der Bark-App.";
    } catch (err) {
      if (meiner !== lauf) return;
      stoppe();
      text.textContent = {
        NotAllowedError: "Die Kamera ist nicht freigegeben. Erlaube sie oder nimm ein Foto des QR-Codes.",
        NotFoundError: "Dieses Gerät hat keine Kamera. Nimm ein Foto oder Bildschirmfoto des QR-Codes.",
        NotSupportedError: "Die Kamera geht nur über HTTPS. Nimm ein Foto oder Bildschirmfoto des QR-Codes.",
      }[err.name] ?? "Die Kamera lässt sich nicht öffnen. Nimm ein Foto des QR-Codes.";
      return;
    }
    while (meiner === lauf) {
      try {
        if (video.videoWidth && pruefe(await lies(video, video.videoWidth, video.videoHeight))) return;
      } catch (err) { text.textContent = err.message; stoppe(); return; }
      await new Promise((weiter) => setTimeout(weiter, 200));
    }
  }
  const foto = el("input", {
    type: "file", accept: "image/*", hidden: true,
    onchange: () => mache(fotoKnopf, async () => {
      const datei = foto.files[0];
      foto.value = "";
      if (!datei) return;
      stoppe();
      const adresse = URL.createObjectURL(datei);
      try {
        const aufnahme = new Image();
        aufnahme.src = adresse;
        await aufnahme.decode();
        const code = await lies(aufnahme, aufnahme.naturalWidth, aufnahme.naturalHeight);
        if (code === null) text.textContent = "Auf dem Bild ist kein QR-Code zu erkennen.";
        else pruefe(code);
      } catch (err) {
        text.textContent = err.name === "EncodingError" ? FEHLER.kein_bild : err.message;
      } finally { URL.revokeObjectURL(adresse); }
    }),
  });
  const fotoKnopf = el("button", { type: "button", onclick: () => foto.click() }, "Bild auswählen");
  const knopf = el("button", { type: "button", onclick: starte }, "QR-Code scannen");
  const bereich = el("div", { className: "scan", hidden: true }, video, text,
    el("div", { className: "reihe" }, fotoKnopf, el("button", { type: "button", onclick: schliesse }, "Scannen beenden")), foto);
  // Die Kamera darf nie unbemerkt weiterlaufen. Das close-Ereignis käme dafür zu spät.
  const verdeckt = () => { if (document.hidden && strom) schliesse(); };
  document.addEventListener("visibilitychange", verdeckt);
  const waechter = new MutationObserver(() => {
    if (dialog.open) return;
    stoppe();
    waechter.disconnect();
    document.removeEventListener("visibilitychange", verdeckt);
  });
  // Erst nach dem Öffnen des Fensters beobachten.
  setTimeout(() => waechter.observe(dialog, { attributeFilter: ["open"] }));
  return { knoten: el("div", {}, knopf, bereich), schliesse };
}

function geraetDialog(alt, fuerUser = null) {
  let art = alt?.art ?? (stand.bark_url || !stand.dienste.length ? "bark" : "app");
  const user = auswahlFeld("e-user", { "": "Ohne User", ...Object.fromEntries(stand.user.map((u) => [u.kuerzel, u.name])) }, alt ? alt.user ?? "" : fuerUser ?? "");
  const name = el("input", { id: "e-name", value: alt?.name ?? "", placeholder: "z. B. iPhone", autocomplete: "off" });
  const key = el("input", { id: "e-key", autocomplete: "off", spellcheck: false, placeholder: alt ? `Unverändert (endet auf ${alt.key_ende})` : "" });
  const dienst = auswahlFeld("e-dienst", Object.fromEntries(stand.dienste.map((d) => [d, appName(d)])), alt?.dienst);
  const inApp = el("input", { type: "checkbox", checked: !alt?.im_browser });
  const meldung = el("span", { className: "leise klein", role: "status" });
  const uebernimm = (text) => {
    const gelesen = leseBark(text);
    if (!gelesen) return false;
    key.value = gelesen.key;
    const anderer = gelesen.server && !gleicherServer(gelesen.server);
    meldung.textContent = anderer
      ? `Übernommen. Achtung: Dieser Key gehört zu ${gelesen.server}, eingetragen ist ${new URL(stand.bark_url).host}. Führen beide zum selben Server, ist das in Ordnung.`
      : gelesen.server ? "Key übernommen." : "";
    return true;
  };
  key.addEventListener("change", () => uebernimm(key.value));
  const scan = scanFeld(uebernimm);
  const barkFeld = el("div", {},
    feld("Bark-Key", "e-key", key, scan.knoten, meldung,
      el("span", { className: "leise klein" }, "In der Bark-App: beim ersten Beispiel das Kopieren-Symbol öffnen und „Show QR Code“ wählen. Oder die Adresse kopieren und hier ganz einfügen."),
      !stand.bark_url && el("span", { className: "leise klein" }, FEHLER.kein_bark_server)),
    el("div", { className: "feld" },
      el("label", { className: "haken" }, inApp, "Dashboards in der Home-Assistant-App öffnen"),
      el("span", { className: "leise klein" }, "Nur ausschalten, wenn die Home-Assistant-App auf diesem Gerät fehlt. Dann öffnet sich der Browser.")));
  const appFeld = feld("Gerät", "e-dienst", stand.dienste.length ? dienst : el("span", { className: "leise" }, "Kein Gerät mit der Home-Assistant-App gefunden."));
  const zeichne = () => { barkFeld.hidden = art !== "bark"; appFeld.hidden = art !== "app"; };
  zeichne();
  oeffne(alt ? alt.anzeige : "Gerät hinzufügen", el("div", {},
    feld("User", "e-user", user),
    !alt && feld("Zustellung über", null, auswahl("art", [["bark", "Bark"], ["app", "Home-Assistant-App"]], art, (ev) => { art = ev.target.value; scan.schliesse(); zeichne(); })),
    feld("Name", "e-name", name), barkFeld, appFeld,
  ), [
    alt && el("button", {
      type: "button", className: "weg",
      onclick: (ev) => mache(ev.target, async () => {
        if (!confirm(`„${alt.anzeige}“ löschen? Das Gerät bekommt dann keine Nachrichten mehr.`)) return;
        await rufe("empfaenger_loeschen", { kuerzel: alt.kuerzel });
        dialog.close();
        await lade();
      }),
    }, "Löschen"),
  ], () => rufe("empfaenger_speichern", {
    ...(alt && { kuerzel: alt.kuerzel }), art, name: name.value, user: user.value || null,
    wert: art === "bark" ? leseBark(key.value)?.key ?? key.value : dienst.value, im_browser: !inApp.checked,
  }));
}

/* ---- Verlauf ---- */

const STATUS = {
  gesendet: ["gut", "Gesendet"], teilweise: ["warnung", "Teilweise"], fehler: ["schlecht", "Fehler"],
  wartet: ["warnung", "Aufgehoben"], unterdrueckt: ["", "Nicht gesendet"],
};
const filter = { text: "", user: "", name: "", status: "", prio: "", zeit: "" };
const ZEITRAUM = { "": "Jeder Zeitraum", 1: "Letzte 24 Stunden", 7: "Letzte 7 Tage", 30: "Letzte 30 Tage" };
const uhrzeit = (zeit) => new Date(zeit).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" });

function verlaufZeile(v) {
  const [farbe, text] = STATUS[v.status] ?? ["", v.status];
  const fehler = Object.entries(v.fehler ?? {}).map(([name, grund]) => `${name}: ${grund}`).join("; ");
  return el("div", { className: "zeile" }, el("span", { className: "mitte" },
    el("span", { className: "titel" }, v.titel),
    v.nachricht !== v.titel && el("span", { className: "umbruch" }, v.nachricht),
    el("span", { className: "leise klein" }, [uhrzeit(v.zeit), v.name, PRIO[v.wichtigkeit], v.empfaenger.join(", ")].filter(Boolean).join(" · ")),
    v.wartet?.length > 0 && el("span", { className: "leise klein" }, `Aufgehoben für ${v.wartet.join(", ")}`),
    fehler && el("span", { className: "klein umbruch" }, fehler)),
    el("span", { className: "rechts" },
      el("span", { className: `marke ${farbe}` }, v.grund && v.status !== "gesendet" ? GRUND[v.grund] ?? v.grund : text),
      v.erneut && el("button", {
        "aria-label": `${v.titel} erneut senden`,
        onclick: (ev) => mache(ev.target, async () => {
          const r = await rufe("erneut", { eintrag: v.id });
          await lade();
          hinweis(ergebnisText(r));
        }),
      }, "Erneut senden")));
}

function wartetZeile(w, text) {
  return el("div", { className: "zeile" }, el("span", { className: "mitte" },
    el("span", { className: "titel" }, w.titel),
    w.nachricht !== w.titel && el("span", { className: "umbruch" }, w.nachricht),
    el("span", { className: "leise klein" }, text)),
    el("button", {
      "aria-label": `${w.titel} verwerfen`,
      onclick: (ev) => mache(ev.target, async () => { await rufe("verwerfen", { eintrag: w.id }); await lade(); }),
    }, "Verwerfen"));
}

function verlauf() {
  const auf = { ruhe: "nach der Ruhezeit", heim: "beim Heimkommen", jemand: "sobald jemand zuhause ist" };
  const liste = el("div", {});
  const zeichne = () => {
    const ab = filter.zeit ? Date.now() - filter.zeit * 86400000 : 0;
    const treffer = stand.verlauf.filter((v) => (!filter.user || v.user?.includes(filter.user))
      && (!filter.name || v.name === filter.name) && (!filter.status || v.status === filter.status)
      && (!filter.prio || v.wichtigkeit === filter.prio) && new Date(v.zeit) >= ab
      && passt(filter.text, v.titel, v.nachricht, v.name, v.meldung, v.empfaenger, v.wartet, Object.entries(v.fehler ?? {}),
        STATUS[v.status]?.[1], GRUND[v.grund], PRIO[v.wichtigkeit], uhrzeit(v.zeit)));
    liste.replaceChildren(...(treffer.length ? treffer.map(verlaufZeile)
      : [el("p", { className: "innen" }, stand.verlauf.length ? "Keine passenden Nachrichten." : "Noch keine Nachrichten.")]));
  };
  const waehler = (name, id, optionen) => {
    if (!(filter[id] in optionen)) filter[id] = "";
    const knoten = auswahlFeld(`v-${id}`, optionen, filter[id]);
    knoten.setAttribute("aria-label", name);
    knoten.addEventListener("change", () => { filter[id] = knoten.value; zeichne(); });
    return knoten;
  };
  const namen = [...new Set(stand.verlauf.map((v) => v.name))].sort((a, b) => a.localeCompare(b, "de"));
  const leiste = el("div", { className: "filter" },
    el("input", { type: "search", "aria-label": "Verlauf durchsuchen", placeholder: "Suchen", value: filter.text, oninput: (ev) => { filter.text = ev.target.value; zeichne(); } }),
    stand.user.length > 0 && waehler("User", "user", { "": "Alle User", ...Object.fromEntries(stand.user.map((u) => [u.kuerzel, u.name])) }),
    waehler("Automation", "name", { "": "Alle Quellen", ...Object.fromEntries(namen.map((n) => [n, n])) }),
    waehler("Priorität", "prio", { "": "Jede Priorität", ...PRIO }),
    waehler("Zeitraum", "zeit", ZEITRAUM),
    waehler("Status", "status", { "": "Jeder Status", ...Object.fromEntries(Object.entries(STATUS).map(([k, [, t]]) => [k, t])) }));
  zeichne();
  return [
    stand.wartend.length + stand.erinnerungen.length > 0 && karte("Steht noch aus", null,
      ...stand.wartend.map((w) => wartetZeile(w, `Vom ${uhrzeit(w.zeit)}, kommt ${auf[w.auf]} an ${w.geraete.join(", ")}`)),
      ...stand.erinnerungen.map((x) => wartetZeile(x, `Nächste Erinnerung ${uhrzeit(x.zeit)}, noch höchstens ${x.uebrig}`))),
    karte("Verlauf", el("button", { onclick: lade }, "Neu laden"), el("div", { className: "innen" }, leiste), liste),
  ];
}

/* ---- Sicherung ---- */

async function sichern(mitKeys) {
  const daten = await rufe("sichern", { mit_keys: mitKeys });
  daten.icons = await Promise.all(stand.icons.map(async (datei) => {
    const bytes = new Uint8Array(await (await fetch(iconUrl(datei))).arrayBuffer());
    let text = "";
    for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
    return { datei, daten: btoa(text) };
  }));
  const name = `nachrichtenzentrale-${new Date().toLocaleDateString("sv")}.json`;
  const datei = new File([JSON.stringify(daten, null, 2)], name, { type: "application/json" });
  // In der iPhone-App gibt es keinen Download, dort öffnet sich das Teilen-Menü.
  if (navigator.maxTouchPoints > 1 && navigator.canShare?.({ files: [datei] })) {
    try { await navigator.share({ files: [datei] }); } catch (err) { if (err.name !== "AbortError") throw new Error("Teilen hat nicht geklappt."); }
    return;
  }
  const adresse = URL.createObjectURL(datei);
  el("a", { href: adresse, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(adresse), 10000);
}

async function einspielen(datei) {
  let daten;
  try { daten = JSON.parse(await datei.text()); } catch { /* unten gemeldet */ }
  if (daten?.format !== 1 || !Array.isArray(daten.icons) || !daten.meldungen) throw new Error("Diese Datei ist keine Sicherung der Nachrichtenzentrale.");
  if (!confirm(`Sicherung vom ${new Date(datei.lastModified).toLocaleDateString("de-DE")} einspielen? Alle Einstellungen der Nachrichten werden ersetzt. Zusätzlich angelegte User und Geräte bleiben.`)) return;
  const { icons: bilder, ...rest } = daten;
  const neu = {};
  for (const b of bilder) {
    neu[b.datei] = await rufe("icon_hochladen", { name: b.datei.replace(/-[0-9a-f]{16}\.\w+$/, "").replace(/\.\w+$/, ""), daten: b.daten });
  }
  for (const m of Object.values(rest.meldungen)) if (m.icon) m.icon = neu[m.icon] ?? "";
  const { ohne_key: fehlt } = await rufe("einspielen", { daten: rest });
  await lade();
  hinweis(fehlt.length ? `Eingespielt. Ohne Bark-Key ausgelassen: ${fehlt.join(", ")}.` : "Sicherung eingespielt.");
}

function sicherungKarte() {
  const mitKeys = el("input", { type: "checkbox" });
  const eingabe = el("input", {
    type: "file", accept: ".json,application/json", hidden: true,
    onchange: () => mache(laden, async () => { const d = eingabe.files[0]; if (d) { await einspielen(d); eingabe.value = ""; } }),
  });
  const laden = el("button", { type: "button", onclick: () => eingabe.click() }, "Sicherung einspielen");
  return karte("Sichern und übertragen", null, el("div", { className: "innen" },
    el("p", { className: "leise klein" }, "Speichert User, Geräte, Icons und alle Einstellungen in einer Datei."),
    el("label", { className: "haken" }, mitKeys, "Bark-Keys mitspeichern"),
    el("p", { className: "leise klein" }, "Mit den Keys kann jeder Nachrichten an deine Geräte schicken. Bewahr die Datei dann sicher auf."),
    el("div", { className: "reihe" }, el("button", { onclick: (ev) => mache(ev.target, () => sichern(mitKeys.checked)) }, "Sicherung speichern"), laden, eingabe)));
}

/* ---- Einstellungen ---- */

function barkZeile() {
  const b = stand.bark;
  const text = el("span", { className: "leise klein" }, b.geprueft ? [
    b.erreichbar ? `Antwortet${b.antwortzeit !== null ? ` in ${b.antwortzeit} ms` : ""}` : b.fehler,
    `${b.erreichbar ? "erreichbar" : "gestört"} seit ${uhrzeit(b.seit)}`, `geprüft ${uhrzeit(b.geprueft)}`,
  ].join(" · ") : "Wird gerade geprüft.");
  return el("div", { className: "feld" }, el("div", { className: "reihe" },
    el("span", { className: `status ${b.erreichbar ? "gut" : b.erreichbar === false ? "schlecht" : ""}` }, b.erreichbar ? "Erreichbar" : b.erreichbar === false ? "Nicht erreichbar" : "Unbekannt"),
    el("button", { type: "button", onclick: (ev) => mache(ev.target, async () => { stand.bark = await rufe("bark_pruefen"); zeige(); }) }, "Jetzt prüfen")), text);
}

function einstellungen() {
  const o = stand.optionen;
  const adresse = el("input", { id: "s-adresse", type: "url", value: stand.bark_url, placeholder: "https://bark.example.com" });
  const formular = (titel, speichern, ...inhalt) => karte(titel, null, el("form", {
    className: "innen", noValidate: true,
    onsubmit: (e) => {
      e.preventDefault();
      mache(e.submitter ?? e.target.querySelector("button.wichtig"), async () => { await speichern(); await lade(); hinweis("Gespeichert."); });
    },
  }, ...inhalt, el("button", { className: "wichtig" }, "Speichern")));

  let alle = o.standard_empfaenger === null;
  const wahl = empfaengerWahl(o.standard_empfaenger);
  wahl.knoten.hidden = alle;
  const personen = auswahl("personen", stand.personen.map((p) => [p.entity_id, p.name]), o.personen, null, true);
  const aktiv = el("input", { type: "checkbox", checked: o.ruhe_aktiv });
  const von = el("input", { id: "s-von", type: "time", value: o.ruhe_von.slice(0, 5) });
  const bis = el("input", { id: "s-bis", type: "time", value: o.ruhe_bis.slice(0, 5) });
  const anzahl = el("input", { id: "s-anzahl", type: "number", min: 10, max: 500, value: o.verlauf_max });
  const gewaehlt = (knoten) => [...knoten.querySelectorAll(":checked")].map((x) => x.value);

  return [
    formular("Bark-Server", () => rufe("server", { bark_url: adresse.value }), stand.bark_url && barkZeile(), feld("Adresse", "s-adresse", adresse)),
    formular("Standardempfänger", () => rufe("optionen", { daten: { standard_empfaenger: alle ? null : wahl.wert() } }),
      el("p", { className: "leise klein" }, "Bekommen jede Nachricht, für die du keine eigenen Empfänger gewählt hast. Lautsprecher gehören nur dazu, wenn du sie auswählst."),
      el("div", { className: "feld" },
        auswahl("standardart", [["alle", "Alle"], ["eigene", "Selbst wählen"]], alle ? "alle" : "eigene",
          (ev) => { alle = ev.target.value === "alle"; wahl.knoten.hidden = alle; }),
        wahl.knoten)),
    formular("Ruhezeit und Anwesenheit", () => rufe("optionen", {
      daten: { ruhe_aktiv: aktiv.checked, ruhe_von: von.value, ruhe_bis: bis.value, personen: gewaehlt(personen), verlauf_max: Number(anzahl.value) },
    }),
      el("label", { className: "haken" }, aktiv, "Ruhezeit eingeschaltet"),
      feld("Von", "s-von", von), feld("Bis", "s-bis", bis),
      stand.personen.length > 0 && feld("Wer bei „Jemand zuhause“ zählt", null, personen,
        el("span", { className: "leise klein" }, "Nichts auswählen heißt: alle Personen.")),
      feld("Nachrichten im Verlauf", "s-anzahl", anzahl)),
    stand.tts_dienste.length > 0 && spracheKarte(formular),
    sicherungKarte(),
    el("p", { className: "leise klein" }, `Version ${stand.version}`),
  ];
}

lade();
