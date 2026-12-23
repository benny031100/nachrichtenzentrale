"""Einrichtung über die Oberfläche."""

from __future__ import annotations

from collections.abc import Container
import re
from typing import Any

from aiohttp import ClientError, ClientTimeout
import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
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

from .ansage import lautsprecher
from .const import (
    ART_APP,
    ART_BARK,
    ART_LAUTSPRECHER,
    CONF_ART,
    CONF_BARK_KEY,
    CONF_BARK_URL,
    CONF_DIENST,
    CONF_KUERZEL,
    CONF_PERSONEN,
    CONF_RUHE_AKTIV,
    CONF_RUHE_BIS,
    CONF_RUHE_VON,
    CONF_USER,
    CONF_VERLAUF_MAX,
    DOMAIN,
    STANDARD_OPTIONEN,
    SUB_EMPFAENGER,
)
from .zentrale import subentries

KEY_MUSTER = re.compile(r"[A-Za-z0-9_-]+")


async def pruefe_bark(hass: HomeAssistant, eingabe: str) -> tuple[str, str | None]:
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


def pruefe_empfaenger(
    hass: HomeAssistant,
    entry: ConfigEntry,
    art: str,
    name: str,
    wert: str,
    eigene_id: str | None = None,
    user: str | None = None,
) -> dict[str, str]:
    """Eingaben eines Geräts prüfen, liefert Fehler nach Feld."""
    errors: dict[str, str] = {}
    if not name:
        errors[CONF_NAME] = "name_leer"
    # Zwei User dürfen beide ein „iPhone“ haben.
    if any(
        sub.subentry_id != eigene_id
        and sub.data.get(CONF_USER) == user
        and sub.title.casefold() == name.casefold()
        for sub in subentries(entry, SUB_EMPFAENGER).values()
    ):
        errors[CONF_NAME] = "name_vorhanden"
    if art == ART_BARK and not KEY_MUSTER.fullmatch(wert):
        errors[CONF_BARK_KEY] = "ungueltiger_key"
    if art == ART_LAUTSPRECHER and wert not in {
        box["entity_id"] for box in lautsprecher(hass, entry)
    }:
        errors[CONF_DIENST] = "lautsprecher_fehlt"
    if art == ART_APP and not hass.services.has_service(
        "notify", wert.removeprefix("notify.")
    ):
        errors[CONF_DIENST] = "dienst_unbekannt"
    return errors


def neues_kuerzel(vorhanden: Container[str], *teile: str) -> str:
    """Freies Kürzel aus einem Namen bilden."""
    basis = slugify(" ".join(teile))
    kuerzel, nummer = basis, 2
    while kuerzel in vorhanden:
        kuerzel, nummer = f"{basis}_{nummer}", nummer + 1
    return kuerzel


class ZentraleConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ersteinrichtung."""

    VERSION = 3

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
        """Empfänger."""
        return {SUB_EMPFAENGER: EmpfaengerFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Bark-Server abfragen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            daten = {}
            if user_input.get(CONF_BARK_URL, "").strip():
                daten[CONF_BARK_URL], fehler = await pruefe_bark(
                    self.hass, user_input[CONF_BARK_URL]
                )
                if fehler:
                    errors[CONF_BARK_URL] = fehler
            if not errors:
                return self.async_create_entry(
                    title="Nachrichtenzentrale", data=daten, options=STANDARD_OPTIONEN
                )
        schema = vol.Schema({vol.Optional(CONF_BARK_URL): TextSelector()})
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
                daten[CONF_BARK_URL], fehler = await pruefe_bark(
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
                    **self.config_entry.options,
                    CONF_PERSONEN: [],  # leer heißt alle und fehlt dann in der Eingabe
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


class EmpfaengerFlow(ConfigSubentryFlow):
    """Empfänger anlegen und bearbeiten."""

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
        if self._get_reconfigure_subentry().data[CONF_ART] == ART_LAUTSPRECHER:
            return self.async_abort(reason="nur_in_app")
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
            errors = pruefe_empfaenger(
                self.hass,
                entry,
                art,
                name,
                wert,
                sub and sub.subentry_id,
                sub and sub.data.get(CONF_USER),
            )
            if not errors:
                if sub is not None:
                    return self.async_update_and_abort(
                        entry, sub, title=name, data_updates={feld: wert}
                    )
                kuerzel = neues_kuerzel(subentries(entry, SUB_EMPFAENGER), name)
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
