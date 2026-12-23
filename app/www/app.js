const REITER = {
  nachrichten: "Nachrichten",
  empfaenger: "Empfänger",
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
};
const GRUND = {
  ruhezeit: "Ruhezeit",
  niemand_zuhause: "Niemand zuhause",
  kein_empfaenger: "Kein Empfänger gewählt",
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
    else if (name in knoten && name !== "list") knoten[name] = wert;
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
  zeige();
}

function zeigeFehler(text) {
  $("reiter").replaceChildren();
  $("inhalt").replaceChildren(
    el("section", { className: "karte" }, el("div", { className: "innen allein" },
      el("p", {}, text), el("button", { onclick: lade }, "Erneut versuchen"))));
}

function zeigeEinrichtung() {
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
  const seiten = { nachrichten, empfaenger, icons, verlauf, einstellungen };
  $("inhalt").replaceChildren(...seiten[reiter]().filter(Boolean));
}

const iconUrl = (datei) => `${stand.icon_url}/${datei}`;
const iconName = (datei) => datei.replace(/-[0-9a-f]{16}\.\w+$/, "").replace(/\.\w+$/, "").replaceAll("_", " ");
const bild = (datei, ersatz) => datei
  ? el("img", { className: "bild", src: iconUrl(datei), alt: "" })
  : el("span", { className: "bild", "aria-hidden": "true" }, ersatz.trim().charAt(0).toUpperCase());
const karte = (titel, extra, ...inhalt) => el("section", { className: "karte" },
  el("div", { className: "kopf" }, el("h2", {}, titel), extra), ...inhalt);
const istVorlage = (text) => /\{\{|\{%/.test(text);

function geraete(kuerzel) {
  const wirksam = kuerzel ?? stand.optionen.standard_empfaenger;
  if (wirksam === null) return "Alle Geräte";
  return stand.empfaenger.filter((e) => wirksam.includes(e.kuerzel)).map((e) => e.name).join(", ");
}

/* ---- Nachrichten ---- */

function nachrichten() {
  const gruppen = new Map();
  for (const m of stand.meldungen) {
    const id = m.gefunden ? m.quelle : m.quelle === "allgemein" ? "allgemein" : "weg";
    if (!gruppen.has(id)) gruppen.set(id, []);
    gruppen.get(id).push(m);
  }
  const titel = {
    allgemein: ["Ohne feste Automation", "Gilt für Aufrufe mit diesem Namen, egal woher sie kommen."],
    weg: ["Nicht mehr gefunden", "Die Automation wurde gelöscht oder sendet diese Nachricht nicht mehr."],
  };
  const karten = [...gruppen].sort((a, b) => (a[0] in titel) - (b[0] in titel)).map(([id, liste]) => {
    const [name, text] = titel[id] ?? [liste[0].name, liste[0].art === "script" ? "Skript" : null];
    return karte(name,
      liste[0].gefunden && !liste[0].aktiv && el("span", { className: "marke warnung" }, "Ausgeschaltet"),
      text && el("p", { className: "innen leise klein" }, text),
      ...liste.map(nachrichtZeile));
  });
  return [
    !stand.empfaenger.length && leereGeraete(),
    ...karten,
    !stand.meldungen.some((m) => m.gefunden) && anleitung(),
  ];
}

function leereGeraete() {
  return karte("Noch keine Geräte", null, el("div", { className: "innen" },
    el("p", {}, "Leg zuerst die Geräte an, die Nachrichten bekommen sollen."),
    el("button", { className: "wichtig", onclick: () => { reiter = "empfaenger"; zeige(); empfaengerDialog(); } }, "Gerät hinzufügen")));
}

function anleitung() {
  return karte("Noch keine Automation gefunden", null, el("div", { className: "innen" },
    el("p", {}, "Hier erscheint jede Automation, die die Aktion „Nachrichtenzentrale: Nachricht senden“ benutzt. So sieht sie aus:"),
    el("pre", {}, "action: nachrichtenzentrale.senden\ndata:\n  meldung: akku_schwach\n  werte:\n    geraet: \"{{ geraet }}\""),
    el("p", { className: "leise klein" }, "„meldung“ brauchst du nur, wenn eine Automation verschiedene Nachrichten sendet. „werte“ kannst du hier als Platzhalter im Text verwenden."),
    el("button", { onclick: lade }, "Neu laden")));
}

function nachrichtZeile(m) {
  const e = m.einstellungen;
  const aus = m.aufrufe[0] ?? {};
  const an = geraete(e.empfaenger);
  const prio = e.wichtigkeit || (aus.wichtigkeit in PRIO ? aus.wichtigkeit : "active");
  const link = e.url || aus.url;
  return el("button", { className: "zeile", onclick: () => nachrichtDialog(m) },
    bild(e.icon, m.meldung || m.name),
    el("span", { className: "mitte" },
      el("span", { className: "titel" }, m.meldung || (m.gefunden ? "Nachricht" : m.name)),
      el("span", { className: "marken" },
        el("span", { className: `marke ${an ? "" : "warnung"}` }, an || "Kein Gerät"),
        el("span", { className: "marke" }, PRIO[prio]),
        link && el("span", { className: "marke" }, link.startsWith("/") ? "Dashboard" : "Link"),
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
  const name = m.meldung ? `${m.name}: ${m.meldung}` : m.name;

  const vorschau = el("div", { className: "vorschau", "aria-label": "Vorschau" });
  const titelFeld = el("input", { id: "f-titel", value: e.titel, placeholder: aus.titel || m.name, oninput: zeichne });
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
    const titel = titelFeld.value ? fuelle(titelFeld.value) : vonAutomation(aus.titel || m.name);
    const text = textFeld.value ? fuelle(textFeld.value) : vonAutomation(aus.nachricht || (titelFeld.value ? "" : "Noch kein Text"));
    vorschau.replaceChildren(bild(e.icon, name), el("div", {}, el("strong", {}, titel), text));
  }

  // Empfänger
  const geraeteListe = auswahl("geraet", stand.empfaenger.map((x) => [x.kuerzel, x.name]), e.empfaenger ?? [], () => {
    e.empfaenger = [...geraeteListe.querySelectorAll(":checked")].map((x) => x.value);
  }, true);
  geraeteListe.hidden = e.empfaenger === null;
  const empfaengerArt = auswahl("empfaengerart",
    [["standard", `Standard (${geraete(null) || "niemand"})`], ["eigene", "Selbst wählen"]],
    e.empfaenger === null ? "standard" : "eigene",
    (ev) => {
      const eigene = ev.target.value === "eigene";
      e.empfaenger = eigene ? [...geraeteListe.querySelectorAll(":checked")].map((x) => x.value) : null;
      geraeteListe.hidden = !eigene;
    });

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

  // Icon
  const iconListe = el("div", { className: "icons" });
  function zeichneIcons() {
    iconListe.replaceChildren(
      el("button", { type: "button", "aria-pressed": String(!e.icon), onclick: () => waehleIcon("") }, "Keins"),
      ...stand.icons.map((datei) => el("button", {
        type: "button", title: iconName(datei), "aria-label": iconName(datei),
        "aria-pressed": String(e.icon === datei), onclick: () => waehleIcon(datei),
      }, el("img", { src: iconUrl(datei), alt: "", loading: "lazy" }))));
  }
  function waehleIcon(datei) { e.icon = datei; zeichneIcons(); zeichne(); }
  zeichneIcons();

  // Link
  const link = linkFeld(e.url, aus.url);

  const ruhe = el("select", { id: "f-ruhe" },
    [["leise", "Leise zustellen"], ["normal", "Ganz normal senden"], ["verwerfen", "Nicht senden, nur im Verlauf merken"]]
      .map(([wert, text]) => el("option", { value: wert, selected: wert === e.ruhezeit }, text)));
  const zuhause = el("input", { type: "checkbox", checked: e.nur_zuhause });
  const ton = el("input", { id: "f-ton", value: e.ton, placeholder: "z. B. bell oder alarm" });

  const daten = () => ({
    empfaenger: e.empfaenger, wichtigkeit: e.wichtigkeit, icon: e.icon,
    titel: titelFeld.value.trim(), nachricht: textFeld.value.trim(), url: link.wert(),
    ruhezeit: ruhe.value, nur_zuhause: zuhause.checked, ton: ton.value.trim(),
    name: m.name, meldung: m.meldung,
  });

  zeichne();
  oeffne(name, el("div", {},
    vorschau,
    feld("Geräte", null, stand.empfaenger.length ? empfaengerArt : el("span", { className: "leise" }, "Noch keine Geräte angelegt."), geraeteListe),
    feld("Priorität", null, prio, prioText),
    feld("Icon", null, iconListe, hochladen((datei) => waehleIcon(datei)),
      !stand.icon_adresse && el("span", { className: "leise klein" }, "Home Assistant kennt seine eigene Adresse nicht, deshalb kommen Icons nicht an. Trag sie unter Einstellungen > System > Netzwerk ein.")),
    feld("Titel", "f-titel", titelFeld),
    feld("Text", "f-text", textFeld,
      (aus.titel || aus.nachricht) && el("span", { className: "leise klein" }, "Leere Felder übernehmen den Text der Automation."),
      werte.length > 0 && el("span", { className: "leise klein" }, "Platzhalter einfügen:"),
      werte.length > 0 && el("div", { className: "reihe" }, werte.map((wort) => el("button", {
        type: "button",
        onclick: () => {
          zuletzt.setRangeText(`{${wort}}`, zuletzt.selectionStart, zuletzt.selectionEnd, "end");
          zuletzt.focus();
          zeichne();
        },
      }, `{${wort}}`))),
      mehrere && el("span", { className: "leise klein" }, `Diese Automation sendet hier ${m.aufrufe.length} Nachrichten ohne eigenen Namen. Alle benutzen diese Einstellungen. Gib ihnen in der Automation unter „meldung“ verschiedene Namen, um sie zu trennen.`)),
    feld("Beim Antippen öffnen", null, link.knoten),
    el("details", {}, el("summary", {}, "Weitere Einstellungen"),
      feld("In der Ruhezeit", "f-ruhe", ruhe),
      el("label", { className: "haken" }, zuhause, "Nur senden, wenn jemand zuhause ist"),
      feld("Bark-Ton", "f-ton", ton)),
  ), [
    el("button", {
      type: "button",
      onclick: (ev) => mache(ev.target, async () => {
        const fest = (text) => text && !istVorlage(text) ? text : undefined;
        const r = await rufe("meldung_testen", {
          daten: daten(), titel: fest(aus.titel) ?? m.name, nachricht: fest(aus.nachricht) ?? "Probe",
          ...(fest(aus.url) && { url: aus.url }),
          ...(aus.wichtigkeit in PRIO && { wichtigkeit: aus.wichtigkeit }),
        });
        hinweis(ergebnisText(r));
      }),
    }, "Probe senden"),
    m.eingestellt && el("button", {
      type: "button", className: "weg",
      onclick: (ev) => mache(ev.target, async () => {
        if (!confirm(m.gefunden ? "Alle Einstellungen dieser Nachricht zurücksetzen?" : "Diese Einstellungen löschen?")) return;
        await rufe("meldung_loeschen", { schluessel: m.schluessel });
        dialog.close();
        await lade();
      }),
    }, m.gefunden ? "Zurücksetzen" : "Löschen"),
  ], async () => {
    await rufe("meldung_speichern", { schluessel: m.schluessel, daten: daten() });
    hinweis("Gespeichert.");
  });
}

function ergebnisText(r) {
  if (r.status === "unterdrueckt") return `Nicht gesendet: ${GRUND[r.grund] ?? r.grund}.`;
  const fehler = Object.entries(r.fehler).map(([name, grund]) => `${name}: ${grund}`).join("; ");
  return fehler ? `Teilweise gesendet. ${fehler}` : `Gesendet an ${r.empfaenger.join(", ")}.`;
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

/* ---- Empfänger ---- */

function empfaenger() {
  return [karte("Empfänger",
    el("button", { className: "wichtig", onclick: () => empfaengerDialog() }, "Hinzufügen"),
    !stand.empfaenger.length && el("p", { className: "innen" }, "Noch keine Geräte angelegt."),
    ...stand.empfaenger.map((e) => el("div", { className: "zeile" },
      el("span", { className: "mitte" },
        el("span", { className: "titel" }, e.name),
        el("span", { className: "leise klein" }, e.art === "bark" ? `Bark, Key endet auf ${e.key_ende}` : `Home-Assistant-App, ${e.dienst}`)),
      el("span", { className: "reihe" },
        el("button", {
          onclick: (ev) => mache(ev.target, async () => hinweis(ergebnisText(await rufe("empfaenger_testen", { kuerzel: e.kuerzel })))),
        }, "Testen"),
        el("button", { onclick: () => empfaengerDialog(e) }, "Bearbeiten")))))];
}

function empfaengerDialog(alt) {
  let art = alt?.art ?? (stand.bark_url || !stand.dienste.length ? "bark" : "app");
  const name = el("input", { id: "e-name", value: alt?.name ?? "", placeholder: "z. B. Max iPhone", autocomplete: "off" });
  const key = el("input", { id: "e-key", autocomplete: "off", spellcheck: false, placeholder: alt ? `Unverändert (endet auf ${alt.key_ende})` : "" });
  const dienst = el("select", { id: "e-dienst" }, stand.dienste.map((d) =>
    el("option", { value: d, selected: d === alt?.dienst }, d.replace("notify.mobile_app_", "").replaceAll("_", " "))));
  const barkFeld = feld("Bark-Key", "e-key", key, el("span", { className: "leise klein" }, "Steht in der Bark-App in der Adresse hinter dem Servernamen."),
    !stand.bark_url && el("span", { className: "leise klein" }, FEHLER.kein_bark_server));
  const appFeld = feld("Gerät", "e-dienst", stand.dienste.length ? dienst : el("span", { className: "leise" }, "Kein Gerät mit der Home-Assistant-App gefunden."));
  const inApp = el("input", { type: "checkbox", checked: !alt?.im_browser });
  const linkFeld = el("div", { className: "feld" },
    el("label", { className: "haken" }, inApp, "Dashboards in der Home-Assistant-App öffnen"),
    el("span", { className: "leise klein" }, "Nur ausschalten, wenn die Home-Assistant-App auf diesem Gerät fehlt. Dann öffnet sich der Browser."));
  const zeichne = () => { barkFeld.hidden = linkFeld.hidden = art !== "bark"; appFeld.hidden = art !== "app"; };
  zeichne();
  oeffne(alt ? alt.name : "Gerät hinzufügen", el("div", {},
    !alt && feld("Zustellung über", null, auswahl("art", [["bark", "Bark"], ["app", "Home-Assistant-App"]], art, (ev) => { art = ev.target.value; zeichne(); })),
    feld("Name", "e-name", name), barkFeld, linkFeld, appFeld,
  ), [
    alt && el("button", {
      type: "button", className: "weg",
      onclick: (ev) => mache(ev.target, async () => {
        if (!confirm(`„${alt.name}“ löschen? Das Gerät bekommt dann keine Nachrichten mehr.`)) return;
        await rufe("empfaenger_loeschen", { kuerzel: alt.kuerzel });
        dialog.close();
        await lade();
      }),
    }, "Löschen"),
  ], () => rufe("empfaenger_speichern", {
    ...(alt && { kuerzel: alt.kuerzel }), art, name: name.value, wert: art === "bark" ? key.value : dienst.value, im_browser: !inApp.checked,
  }));
}

/* ---- Verlauf ---- */

function verlauf() {
  const status = { gesendet: ["gut", "Gesendet"], teilweise: ["warnung", "Teilweise"], fehler: ["schlecht", "Fehler"], unterdrueckt: ["warnung", "Nicht gesendet"] };
  return [karte("Verlauf", el("button", { onclick: lade }, "Neu laden"),
    !stand.verlauf.length && el("p", { className: "innen" }, "Noch keine Nachrichten."),
    ...stand.verlauf.map((v) => {
      const [farbe, text] = status[v.status] ?? ["", v.status];
      const fehler = Object.entries(v.fehler ?? {}).map(([name, grund]) => `${name}: ${grund}`).join("; ");
      return el("div", { className: "zeile" }, el("span", { className: "mitte" },
        el("span", { className: "titel" }, v.titel),
        el("span", { style: "white-space: pre-wrap; overflow-wrap: anywhere" }, v.nachricht),
        el("span", { className: "leise klein" }, [
          new Date(v.zeit).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }),
          v.name, PRIO[v.wichtigkeit], v.empfaenger.join(", "),
        ].filter(Boolean).join(" · ")),
        fehler && el("span", { className: "klein" }, fehler)),
        el("span", { className: `marke ${farbe}` }, v.grund ? GRUND[v.grund] ?? v.grund : text));
    }))];
}

/* ---- Einstellungen ---- */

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

  const liste = auswahl("standard", stand.empfaenger.map((e) => [e.kuerzel, e.name]), o.standard_empfaenger ?? [], null, true);
  liste.hidden = o.standard_empfaenger === null;
  let alle = o.standard_empfaenger === null;
  const personen = auswahl("personen", stand.personen.map((p) => [p.entity_id, p.name]), o.personen, null, true);
  const aktiv = el("input", { type: "checkbox", checked: o.ruhe_aktiv });
  const von = el("input", { id: "s-von", type: "time", value: o.ruhe_von.slice(0, 5) });
  const bis = el("input", { id: "s-bis", type: "time", value: o.ruhe_bis.slice(0, 5) });
  const anzahl = el("input", { id: "s-anzahl", type: "number", min: 10, max: 500, value: o.verlauf_max });
  const gewaehlt = (knoten) => [...knoten.querySelectorAll(":checked")].map((x) => x.value);

  return [
    formular("Bark-Server", () => rufe("server", { bark_url: adresse.value }), feld("Adresse", "s-adresse", adresse)),
    formular("Standardgeräte", () => rufe("optionen", { daten: { standard_empfaenger: alle ? null : gewaehlt(liste) } }),
      el("p", { className: "leise klein" }, "Bekommen jede Nachricht, für die du keine eigenen Geräte gewählt hast."),
      el("div", { className: "feld" },
        auswahl("standardart", [["alle", "Alle Geräte"], ["eigene", "Selbst wählen"]], alle ? "alle" : "eigene",
          (ev) => { alle = ev.target.value === "alle"; liste.hidden = alle; }),
        liste)),
    formular("Ruhezeit und Anwesenheit", () => rufe("optionen", {
      daten: { ruhe_aktiv: aktiv.checked, ruhe_von: von.value, ruhe_bis: bis.value, personen: gewaehlt(personen), verlauf_max: Number(anzahl.value) },
    }),
      el("label", { className: "haken" }, aktiv, "Ruhezeit eingeschaltet"),
      feld("Von", "s-von", von), feld("Bis", "s-bis", bis),
      stand.personen.length > 0 && feld("Personen für „nur wenn jemand zuhause ist“", null, personen,
        el("span", { className: "leise klein" }, "Nichts auswählen heißt: alle Personen.")),
      feld("Nachrichten im Verlauf", "s-anzahl", anzahl)),
    el("p", { className: "leise klein" }, `Integration Version ${stand.version}`),
  ];
}

lade();
