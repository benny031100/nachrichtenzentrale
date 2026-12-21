"""Einrichtung über die Oberfläche."""

from __future__ import annotations

import re
from typing import Any

from aiohttp import ClientError, ClientTimeout
import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)
from homeassistant.util import slugify

from .const import (
    ART_APP,
    ART_BARK,
    CONF_ART,
    CONF_BARK_KEY,
    CONF_BARK_URL,
    CONF_DIENST,
    CONF_EMPFAENGER,
    CONF_KATEGORIEN,
    CONF_KUERZEL,
    CONF_NUR_ZUHAUSE,
    CONF_PERSONEN,
    CONF_RUHE_AKTIV,
    CONF_RUHE_BIS,
    CONF_RUHE_VON,
    CONF_RUHEZEIT,
    CONF_STARTKATEGORIEN,
    CONF_TON,
    CONF_VERLAUF_MAX,
    CONF_WICHTIGKEIT,
    DOMAIN,
    RUHE_MODI,
    STANDARD_KATEGORIE,
    STANDARD_OPTIONEN,
    START_KATEGORIEN,
    SUB_EMPFAENGER,
    SUB_KATEGORIE,
    WICHTIGKEITEN,
)
from .zentrale import subentries

KEY_MUSTER = re.compile(r"[A-Za-z0-9_-]+")


async def _pruefe_bark(hass: HomeAssistant, eingabe: str) -> tuple[str, str | None]:
    """Bark-Adresse säubern und testen, liefert Adresse und Fehler."""
    adresse = eingabe.strip().rstrip("/")
    try:
        url = URL(adresse)
        gueltig = url.scheme in ("http", "https") and bool(url.host)
    except ValueError:
        gueltig = False
    if not gueltig:
        return adresse, "ungueltige_adresse"
    try:
        async with async_get_clientsession(hass).get(
            f"{adresse}/ping", timeout=ClientTimeout(total=10)
        ) as antwort:
            daten = await antwort.json(content_type=None)
            if (
                antwort.status == 200
                and isinstance(daten, dict)
                and daten.get("message") == "pong"
            ):
                return adresse, None
            return adresse, "kein_bark"
    except ValueError:
        return adresse, "kein_bark"
    except (ClientError, TimeoutError):
        return adresse, "nicht_erreichbar"


def _auswahl(entry: ConfigEntry, art: str) -> SelectSelector:
    """Mehrfachauswahl aus Kategorien oder Empfängern."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=kuerzel, label=sub.title)
                for kuerzel, sub in subentries(entry, art).items()
            ],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )


class ZentraleConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ersteinrichtung."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Einstellungen."""
        return ZentraleOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Empfänger und Kategorien."""
        return {SUB_EMPFAENGER: EmpfaengerFlow, SUB_KATEGORIE: KategorieFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Bark-Server und Startkategorien abfragen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            daten = {}
            if user_input.get(CONF_BARK_URL, "").strip():
                daten[CONF_BARK_URL], fehler = await _pruefe_bark(
                    self.hass, user_input[CONF_BARK_URL]
                )
                if fehler:
                    errors[CONF_BARK_URL] = fehler
            namen = {
                slugify(name): name.strip()
                for name in user_input[CONF_STARTKATEGORIEN]
                if name.strip()
            }
            if not errors:
                return self.async_create_entry(
                    title="Nachrichtenzentrale",
                    data=daten,
                    options=STANDARD_OPTIONEN,
                    subentries=[
                        ConfigSubentryData(
                            subentry_type=SUB_KATEGORIE,
                            title=name,
                            unique_id=f"{SUB_KATEGORIE}-{kuerzel}",
                            data={**STANDARD_KATEGORIE, CONF_KUERZEL: kuerzel},
                        )
                        for kuerzel, name in namen.items()
                    ],
                )
        schema = vol.Schema(
            {
                vol.Optional(CONF_BARK_URL): TextSelector(),
                vol.Optional(
                    CONF_STARTKATEGORIEN, default=START_KATEGORIEN
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=START_KATEGORIEN, multiple=True, custom_value=True
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Bark-Server ändern."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            daten = {}
            if user_input.get(CONF_BARK_URL, "").strip():
                daten[CONF_BARK_URL], fehler = await _pruefe_bark(
                    self.hass, user_input[CONF_BARK_URL]
                )
                if fehler:
                    errors[CONF_BARK_URL] = fehler
            if not errors:
                self.hass.config_entries.async_update_entry(entry, data=daten)
                return self.async_abort(reason="reconfigure_successful")
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Optional(CONF_BARK_URL): TextSelector()}),
                user_input if user_input is not None else entry.data,
            ),
            errors=errors,
        )


class ZentraleOptionsFlow(OptionsFlow):
    """Ruhezeit, Anwesenheit und Verlauf."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Einstellungen bearbeiten."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    **STANDARD_OPTIONEN,
                    **user_input,
                    CONF_VERLAUF_MAX: int(user_input[CONF_VERLAUF_MAX]),
                }
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_RUHE_AKTIV): BooleanSelector(),
                vol.Required(CONF_RUHE_VON): TimeSelector(),
                vol.Required(CONF_RUHE_BIS): TimeSelector(),
                vol.Optional(CONF_PERSONEN): EntitySelector(
                    EntitySelectorConfig(domain="person", multiple=True)
                ),
                vol.Required(CONF_VERLAUF_MAX): NumberSelector(
                    NumberSelectorConfig(
                        min=10, max=500, step=10, mode=NumberSelectorMode.BOX
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, {**STANDARD_OPTIONEN, **self.config_entry.options}
            ),
        )


class _UnterFlow(ConfigSubentryFlow):
    """Gemeinsames für Empfänger und Kategorien."""

    art: str

    def _name_fehler(self, name: str, eigene_id: str | None = None) -> str | None:
        """Leere und doppelte Namen ablehnen."""
        if not name.strip():
            return "name_leer"
        for sub in self._get_entry().subentries.values():
            if (
                sub.subentry_type == self.art
                and sub.subentry_id != eigene_id
                and (
                    sub.title.casefold() == name.strip().casefold()
                    or (
                        eigene_id is None
                        and sub.data[CONF_KUERZEL] == slugify(name)
                    )
                )
            ):
                return "name_vorhanden"
        return None


class EmpfaengerFlow(_UnterFlow):
    """Empfänger anlegen und bearbeiten."""

    art = SUB_EMPFAENGER

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Zustellweg wählen."""
        return self.async_show_menu(step_id="user", menu_options=[ART_BARK, ART_APP])

    async def async_step_bark(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Bark-Gerät anlegen."""
        if not self._get_entry().data.get(CONF_BARK_URL):
            return self.async_abort(reason="kein_bark_server")
        return self._formular(ART_BARK, ART_BARK, user_input)

    async def async_step_app(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Gerät mit Home-Assistant-App anlegen."""
        return self._formular(ART_APP, ART_APP, user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Zum passenden Formular springen."""
        if self._get_reconfigure_subentry().data[CONF_ART] == ART_BARK:
            return await self.async_step_bark_bearbeiten()
        return await self.async_step_app_bearbeiten()

    async def async_step_bark_bearbeiten(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Bark-Gerät bearbeiten."""
        return self._formular("bark_bearbeiten", ART_BARK, user_input, neu=False)

    async def async_step_app_bearbeiten(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """App-Gerät bearbeiten."""
        return self._formular("app_bearbeiten", ART_APP, user_input, neu=False)

    def _app_dienste(self) -> SelectSelector:
        dienste = sorted(
            name
            for name in self.hass.services.async_services_for_domain("notify")
            if name.startswith("mobile_app_")
        )
        return SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(
                        value=f"notify.{name}",
                        label=name.removeprefix("mobile_app_").replace("_", " "),
                    )
                    for name in dienste
                ],
                custom_value=True,
                mode=SelectSelectorMode.DROPDOWN,
            )
        )

    @callback
    def _formular(
        self,
        step_id: str,
        art: str,
        user_input: dict[str, Any] | None,
        *,
        neu: bool = True,
    ) -> SubentryFlowResult:
        entry = self._get_entry()
        sub = None if neu else self._get_reconfigure_subentry()
        feld = CONF_BARK_KEY if art == ART_BARK else CONF_DIENST
        errors: dict[str, str] = {}

        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            wert = user_input[feld].strip()
            if fehler := self._name_fehler(name, sub and sub.subentry_id):
                errors[CONF_NAME] = fehler
            if art == ART_BARK and not KEY_MUSTER.fullmatch(wert):
                errors[feld] = "ungueltiger_key"
            if art == ART_APP and not self.hass.services.has_service(
                "notify", wert.removeprefix("notify.")
            ):
                errors[feld] = "dienst_unbekannt"
            if not errors:
                if sub is not None:
                    return self.async_update_and_abort(
                        entry, sub, title=name, data_updates={feld: wert}
                    )
                kuerzel = slugify(name)
                gewaehlt = user_input.get(CONF_KATEGORIEN, [])
                for kat_kuerzel, kat in subentries(entry, SUB_KATEGORIE).items():
                    liste = [e for e in kat.data[CONF_EMPFAENGER] if e != kuerzel]
                    if kat_kuerzel in gewaehlt:
                        liste.append(kuerzel)
                    self.hass.config_entries.async_update_subentry(
                        entry, kat, data={**kat.data, CONF_EMPFAENGER: liste}
                    )
                return self.async_create_entry(
                    title=name,
                    data={CONF_KUERZEL: kuerzel, CONF_ART: art, feld: wert},
                    unique_id=f"{SUB_EMPFAENGER}-{kuerzel}",
                )

        felder: dict[Any, Any] = {
            vol.Required(CONF_NAME): TextSelector(),
            vol.Required(feld): (
                TextSelector() if art == ART_BARK else self._app_dienste()
            ),
        }
        if neu and (kategorien := subentries(entry, SUB_KATEGORIE)):
            felder[vol.Optional(CONF_KATEGORIEN, default=list(kategorien))] = _auswahl(
                entry, SUB_KATEGORIE
            )
        vorgabe = user_input
        if vorgabe is None and sub is not None:
            vorgabe = {CONF_NAME: sub.title, **sub.data}
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(felder), vorgabe
            ),
            errors=errors,
        )


class KategorieFlow(_UnterFlow):
    """Kategorie anlegen und bearbeiten."""

    art = SUB_KATEGORIE

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Kategorie anlegen."""
        return self._formular("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Kategorie bearbeiten."""
        return self._formular("reconfigure", user_input, neu=False)

    @callback
    def _formular(
        self, step_id: str, user_input: dict[str, Any] | None, *, neu: bool = True
    ) -> SubentryFlowResult:
        entry = self._get_entry()
        sub = None if neu else self._get_reconfigure_subentry()
        empfaenger = subentries(entry, SUB_EMPFAENGER)
        errors: dict[str, str] = {}

        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            if fehler := self._name_fehler(name, sub and sub.subentry_id):
                errors[CONF_NAME] = fehler
            else:
                daten = {
                    CONF_KUERZEL: sub.data[CONF_KUERZEL] if sub else slugify(name),
                    CONF_WICHTIGKEIT: user_input[CONF_WICHTIGKEIT],
                    CONF_RUHEZEIT: user_input[CONF_RUHEZEIT],
                    CONF_NUR_ZUHAUSE: user_input[CONF_NUR_ZUHAUSE],
                    CONF_EMPFAENGER: user_input.get(CONF_EMPFAENGER, []),
                }
                if ton := user_input.get(CONF_TON, "").strip():
                    daten[CONF_TON] = ton
                if sub is not None:
                    return self.async_update_and_abort(
                        entry, sub, title=name, data=daten
                    )
                return self.async_create_entry(
                    title=name,
                    data=daten,
                    unique_id=f"{SUB_KATEGORIE}-{daten[CONF_KUERZEL]}",
                )

        felder: dict[Any, Any] = {vol.Required(CONF_NAME): TextSelector()}
        if empfaenger:
            felder[vol.Optional(CONF_EMPFAENGER)] = _auswahl(entry, SUB_EMPFAENGER)
        felder |= {
            vol.Required(CONF_WICHTIGKEIT): SelectSelector(
                SelectSelectorConfig(
                    options=WICHTIGKEITEN,
                    translation_key="wichtigkeit",
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(CONF_RUHEZEIT): SelectSelector(
                SelectSelectorConfig(
                    options=RUHE_MODI,
                    translation_key="ruhezeit",
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(CONF_NUR_ZUHAUSE): BooleanSelector(),
            vol.Optional(CONF_TON): TextSelector(),
        }
        vorgabe = user_input
        if vorgabe is None:
            vorgabe = {**STANDARD_KATEGORIE, CONF_EMPFAENGER: list(empfaenger)}
            if sub is not None:
                vorgabe |= {CONF_NAME: sub.title, **sub.data}
                vorgabe[CONF_EMPFAENGER] = [
                    e for e in sub.data[CONF_EMPFAENGER] if e in empfaenger
                ]
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(felder), vorgabe
            ),
            errors=errors,
        )
