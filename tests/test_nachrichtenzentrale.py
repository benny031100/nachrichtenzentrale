import asyncio
import base64
from datetime import timedelta
import json
from pathlib import Path
from aiohttp import web
import pytest
import yaml
from homeassistant import config_entries
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er, device_registry as dr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service
from unittest.mock import patch
D="nachrichtenzentrale"; B="http://bark.local:8080"
PNG="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="

async def sub(hass, e, typ, daten, menu=None):
    r=await hass.config_entries.subentries.async_init((e.entry_id,typ),context={"source":"user"})
    if menu: r=await hass.config_entries.subentries.async_configure(r["flow_id"],{"next_step_id":menu})
    assert r["type"]=="form",r
    return await hass.config_entries.subentries.async_configure(r["flow_id"],daten)

@pytest.fixture
async def e(hass, aioclient_mock, tmp_path):
    aioclient_mock.get(B+"/ping",json={"code":200,"message":"pong"})
    aioclient_mock.post(B+"/push",json={"code":200})
    hass.config.external_url="https://ha.example.com"
    hass.config.config_dir=str(tmp_path)
    r=await hass.config_entries.flow.async_init(D,context={"source":"user"})
    r=await hass.config_entries.flow.async_configure(r["flow_id"],{"bark_url":B+"/"})
    assert r["type"]=="create_entry",r
    await hass.async_block_till_done()
    e=r["result"]
    hass.apps=async_mock_service(hass,"notify","mobile_app_ipad")
    r=await sub(hass,e,"empfaenger",{"name":"Max iPhone","bark_key":"KEY1"},"bark")
    assert r["type"]=="create_entry",r
    r=await sub(hass,e,"empfaenger",{"name":"Max iPad","dienst":"notify.mobile_app_ipad"},"app")
    assert r["type"]=="create_entry",r
    await hass.async_block_till_done()
    return e

def posts(m): return [c[2] for c in m.mock_calls if c[0].upper()=="POST"]
async def send(hass,**k): return await hass.services.async_call(D,"senden",k,blocking=True,return_response=True)

@pytest.fixture
async def ws(hass, e, hass_ws_client, monkeypatch):
    # Zeitsprünge würden sonst das Lebenszeichen auslösen und die Verbindung trennen.
    echt=web.WebSocketResponse
    monkeypatch.setattr(web,"WebSocketResponse",lambda **k: echt(**{**k,"heartbeat":None}))
    c=await hass_ws_client(hass)
    async def rufe(befehl, fehler=None, **k):
        await c.send_json_auto_id({"type":f"{D}/{befehl}",**k})
        r=await c.receive_json()
        await hass.async_block_till_done()
        if fehler:
            assert not r["success"] and r["error"]["code"]==fehler,r
            return None
        assert r["success"],r
        return r["result"]
    return rufe

def aktion(**daten): return {"action":f"{D}.senden","data":daten}

@pytest.fixture
async def automationen(hass, e):
    assert await async_setup_component(hass,"script",{"script":{"melder":{"alias":"Melder","sequence":[aktion(titel="Aus Skript")]}}})
    assert await async_setup_component(hass,"automation",{"automation":[
        {"id":"a1","alias":"Akku","triggers":[{"trigger":"event","event_type":"akku"}],"actions":[
            {"choose":[
                {"conditions":"{{ trigger.event.data.leer }}","sequence":[aktion(meldung="Akku schwach",titel="Schwach",nachricht="{{ trigger.event.data.name }} leer",werte={"geraet":"{{ trigger.event.data.name }}"})]}],
             "default":[aktion(meldung="geladen",nachricht="voll",wichtigkeit="passive")]},
            {"enabled":False,**aktion(meldung="aus")}]},
        {"id":"a2","alias":"Klingel","triggers":[{"trigger":"event","event_type":"klingel"}],"actions":[{"action":"script.melder"},aktion(nachricht="Ding")]},
        {"id":"a3","alias":"Berechnet","triggers":[{"trigger":"event","event_type":"berechnet"}],"actions":[aktion(meldung="{{ trigger.event.data.art }}",nachricht="x")]},
        {"id":"a4","alias":"Unbeteiligt","triggers":[{"trigger":"event","event_type":"nix"}],"actions":[{"event":"egal"}]}]})
    await hass.async_block_till_done()

async def feuere(hass, ereignis, **daten):
    hass.bus.async_fire(ereignis,daten); await hass.async_block_till_done()

async def test_liste(hass, ws, automationen):
    s=await ws("stand"); m={x["schluessel"]:x for x in s["meldungen"]}
    assert set(m)=={"automation:a1/akku_schwach","automation:a1/geladen","automation:a2/","script:melder/"}
    x=m["automation:a1/akku_schwach"]
    assert x["name"]=="Akku" and x["meldung"]=="Akku schwach" and x["aktiv"] and not x["eingestellt"]
    assert x["aufrufe"][0]["titel"]=="Schwach" and x["aufrufe"][0]["werte"]==["geraet"]
    assert x["einstellungen"]["empfaenger"] is None
    # Berechnete Namen tauchen nach dem ersten Senden auf.
    await feuere(hass,"berechnet",art="Post")
    assert "automation:a3/post" in {x["schluessel"] for x in (await ws("stand"))["meldungen"]}

async def test_einstellungen_pro_nachricht(hass, e, ws, automationen, aioclient_mock):
    # Ohne Einstellung gilt, was die Automation mitgibt, an alle.
    await feuere(hass,"akku",name="Tür",leer=True)
    v=e.runtime_data.verlauf[0]
    assert v["empfaenger"]==["Max iPhone","Max iPad"] and (v["titel"],v["nachricht"])==("Schwach","Tür leer")
    z=e.runtime_data
    bild=await ws("icon_hochladen",name="Akku rot",daten=PNG)
    await ws("meldung_speichern",schluessel="automation:a1/akku_schwach",daten={
        "empfaenger":["max_iphone"],"wichtigkeit":"time_sensitive","titel":"Akku von {geraet}","nachricht":"{nachricht}! {fehlt}","url":"/dash/{geraet}","icon":bild})
    assert e.runtime_data is z  # kein Neuladen
    n=len(hass.apps); await feuere(hass,"akku",name="Tor",leer=True)
    assert posts(aioclient_mock)[-1]=={"device_key":"KEY1","title":"Akku von Tor","body":"Tor leer! {fehlt}","group":"Akku","level":"timeSensitive","url":"homeassistant://navigate/dash/Tor","icon":f"https://ha.example.com/api/{D}/icon/{bild}"}
    assert len(hass.apps)==n
    # Die andere Nachricht derselben Automation ist nicht betroffen.
    await feuere(hass,"akku",name="Tor",leer=False)
    v=e.runtime_data.verlauf[0]; assert v["schluessel"]=="automation:a1/geladen" and v["wichtigkeit"]=="passive" and len(v["empfaenger"])==2
    # Neuladen behält Einstellungen und Verlauf
    n=len(z.verlauf); assert await hass.config_entries.async_reload(e.entry_id); await hass.async_block_till_done()
    assert "automation:a1/akku_schwach" in e.runtime_data.meldungen and len(e.runtime_data.verlauf)==n
    await feuere(hass,"akku",name="Tor",leer=True); assert e.runtime_data.verlauf[0]["empfaenger"]==["Max iPhone"]
    await ws("meldung_loeschen",schluessel="automation:a1/akku_schwach")
    await feuere(hass,"akku",name="Tor",leer=True); assert e.runtime_data.verlauf[0]["titel"]=="Schwach"

async def test_skript_in_automation(hass, e, automationen):
    await feuere(hass,"klingel")
    assert {(v["schluessel"],v["name"]) for v in e.runtime_data.verlauf}=={("script:melder/","Melder"),("automation:a2/","Klingel")}

@pytest.mark.parametrize("ausloeser",[
    {"trigger":"state","entity_id":"event.klingel"},
    {"trigger":"event.received","target":{"entity_id":"event.klingel"},"options":{"event_type":["ring"]}}])
async def test_ausloeser_zustand(hass, e, ausloeser):
    """Automationen mit Zustandsauslöser senden, bevor ihr Start gemeldet ist."""
    def klingeln(zeit): hass.states.async_set("event.klingel",zeit,{"event_type":"ring","event_types":["ring"]})
    klingeln("2026-01-01T10:00:00.000+00:00")
    assert await async_setup_component(hass,"script",{"script":{"melder":{"alias":"Melder","sequence":[aktion()]}}})
    assert await async_setup_component(hass,"automation",{"automation":[
        {"id":"direkt","alias":"Direkt","triggers":[ausloeser],"actions":[aktion(werte={"uhrzeit":"11:00"})]},
        {"id":"skript","alias":"Per Skript","triggers":[ausloeser],"actions":[{"action":"script.melder"}]}]})
    await hass.async_block_till_done()
    klingeln("2026-01-01T11:00:00.000+00:00"); await hass.async_block_till_done()
    assert {v["schluessel"] for v in e.runtime_data.verlauf}=={"automation:direkt/","script:melder/"}

async def test_verwaiste_einstellung(hass, ws, automationen):
    await ws("meldung_speichern",schluessel="automation:weg/x",daten={"name":"Alte Automation","meldung":"x"})
    x=[m for m in (await ws("stand"))["meldungen"] if m["schluessel"]=="automation:weg/x"][0]
    assert not x["gefunden"] and x["name"]=="Alte Automation"

async def test_direkt(hass, e, aioclient_mock):
    r=await send(hass,nachricht="da",titel="T",url="/dash/x",wichtigkeit="time_sensitive",anruf=True,tag="t")
    assert r["status"]=="gesendet" and r["empfaenger"]==["Max iPhone","Max iPad"]
    assert posts(aioclient_mock)[-1]=={"device_key":"KEY1","title":"T","body":"da","group":"Nachrichtenzentrale","level":"timeSensitive","url":"homeassistant://navigate/dash/x","call":"1","id":"t"}
    r=await send(hass,meldung="Nur Name"); assert (r["titel"],r["nachricht"])==("Nur Name","Nur Name")  # nie leer
    await send(hass,nachricht="x",wichtigkeit="critical")
    assert hass.apps[-1].data["data"]["push"]=={"interruption-level":"critical","sound":{"name":"default","critical":1,"volume":1.0}}
    k=[s.entity_id for s in hass.states.async_all("button") if "iphone" in s.entity_id][0]
    await hass.services.async_call("button","press",{"entity_id":k},blocking=True)
    assert posts(aioclient_mock)[-1]["title"]=="Testnachricht"
    v=await hass.services.async_call(D,"verlauf",{"meldung":"nur name"},blocking=True,return_response=True); assert len(v["verlauf"])==1
    s=hass.states.async_all("sensor")[0]; assert len(s.attributes["verlauf"])==4

@pytest.mark.parametrize(("jetzt","ruhig"),[("2026-12-21 23:30:00+01:00",True),("2026-12-21 06:59:00+01:00",True),("2026-12-21 07:00:00+01:00",False),("2026-12-21 15:00:00+01:00",False)])
async def test_ruhe(hass,e,ws,aioclient_mock,freezer,jetzt,ruhig):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(jetzt)
    ruhe=[s.entity_id for s in hass.states.async_all("switch") if "von" in s.attributes][0]
    r=await send(hass,meldung="pakete",nachricht="x"); assert r["wichtigkeit"]=="active"
    await hass.services.async_call("switch","turn_on",{"entity_id":ruhe},blocking=True); await hass.async_block_till_done()
    assert hass.states.get(ruhe).state=="on"
    r=await send(hass,meldung="pakete",nachricht="x",anruf=True)
    assert r["wichtigkeit"]==("passive" if ruhig else "active")
    assert ("call" in posts(aioclient_mock)[-1])==(not ruhig)
    r=await send(hass,meldung="pakete",nachricht="x",wichtigkeit="critical"); assert posts(aioclient_mock)[-1]["level"]=="critical"
    await ws("meldung_speichern",schluessel="allgemein/pakete",daten={"ruhezeit":"verwerfen"})
    r=await send(hass,meldung="pakete",nachricht="x"); assert (r["status"],r["grund"])==(("unterdrueckt","ruhezeit") if ruhig else ("gesendet",None))
    r=await ws("meldung_testen",daten={"ruhezeit":"verwerfen"},titel="P"); assert r["status"]=="gesendet"  # Probe kommt immer an

async def test_zuhause_und_optionen(hass,e,ws):
    await ws("meldung_speichern",schluessel="allgemein/pakete",daten={"anwesenheit":"jemand"})
    hass.states.async_set("person.max","Arbeit"); hass.states.async_set("person.anna","unknown")
    r=await send(hass,meldung="Pakete",nachricht="x"); assert r["grund"]=="niemand_zuhause"
    hass.states.async_set("person.anna","home")
    r=await send(hass,meldung="pakete",nachricht="x"); assert r["status"]=="gesendet"
    o=await hass.config_entries.options.async_init(e.entry_id)
    o=await hass.config_entries.options.async_configure(o["flow_id"],{"ruhe_aktiv":False,"ruhe_von":"23:00:00","ruhe_bis":"06:00:00","personen":["person.max"],"verlauf_max":10})
    assert o["type"]=="create_entry"; await hass.async_block_till_done()
    assert "allgemein/pakete" in e.options["meldungen"]  # Dialog behält die Einstellungen
    r=await send(hass,meldung="pakete",nachricht="x"); assert r["grund"]=="niemand_zuhause"
    o=await hass.config_entries.options.async_init(e.entry_id)
    o=await hass.config_entries.options.async_configure(o["flow_id"],{"ruhe_aktiv":False,"ruhe_von":"23:00:00","ruhe_bis":"06:00:00","verlauf_max":10})
    await hass.async_block_till_done(); assert e.options["personen"]==[]
    for _ in range(15): await send(hass,nachricht="x")
    assert len(e.runtime_data.verlauf)==10
    await ws("optionen",daten={"standard_empfaenger":["max_ipad"],"ruhe_von":"21:30","verlauf_max":50}); assert e.options["ruhe_von"]=="21:30:00"
    r=await send(hass,nachricht="x"); assert r["empfaenger"]==["Max iPad"]
    await ws("optionen",daten={"standard_empfaenger":[]}); r=await send(hass,nachricht="x"); assert r["grund"]=="kein_empfaenger"
    await ws("optionen","invalid_format",daten={"verlauf_max":1})

async def test_fehler(hass,e,ws,aioclient_mock):
    await ws("meldung_speichern",schluessel="allgemein/nur_iphone",daten={"empfaenger":["max_iphone"]})
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",status=500)
    with patch("custom_components.nachrichtenzentrale.zentrale.PAUSE",0):
        r=await send(hass,nachricht="x")
        assert r["status"]=="teilweise" and r["empfaenger"]==["Max iPad"] and len(posts(aioclient_mock))==3
        with pytest.raises(HomeAssistantError): await send(hass,meldung="nur_iphone",nachricht="x")
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",status=400)
    with pytest.raises(HomeAssistantError): await send(hass,meldung="nur_iphone",nachricht="x")
    assert len(posts(aioclient_mock))==1
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",exc=TimeoutError)
    with pytest.raises(HomeAssistantError): await send(hass,meldung="nur_iphone",nachricht="x")
    assert len(posts(aioclient_mock))==1
    await ws("empfaenger_testen","fehlgeschlagen",kuerzel="max_iphone")

async def test_formulare_und_loeschen(hass,e,ws,aioclient_mock,hass_storage):
    r=await sub(hass,e,"empfaenger",{"name":"max iphone","bark_key":"http://x/K"},"bark")
    assert r["errors"]=={"name":"name_vorhanden","bark_key":"ungueltiger_key"}
    r=await sub(hass,e,"empfaenger",{"name":"Neu","dienst":"notify.mobile_app_nix"},"app"); assert r["errors"]=={"dienst":"dienst_unbekannt"}
    s=[x for x in e.subentries.values() if x.title=="Max iPhone"][0]
    r=await hass.config_entries.subentries.async_init((e.entry_id,"empfaenger"),context={"source":"reconfigure","subentry_id":s.subentry_id})
    r=await hass.config_entries.subentries.async_configure(r["flow_id"],{"name":"B Phone","bark_key":"KEY2"}); assert r["type"]=="abort"
    await hass.async_block_till_done()
    await ws("meldung_speichern",schluessel="allgemein/p",daten={"empfaenger":["max_iphone","max_ipad"]})
    await send(hass,meldung="p",nachricht="x"); assert posts(aioclient_mock)[-1]["device_key"]=="KEY2"  # Kürzel bleibt
    await ws("empfaenger_loeschen",kuerzel="max_ipad")
    assert not [x for x in er.async_get(hass).entities if "ipad" in x]
    assert "Max iPad" not in [d.name for d in dr.async_get(hass).devices]
    assert e.runtime_data.meldungen["allgemein/p"]["empfaenger"]==["max_iphone"]
    await hass.config_entries.async_remove(e.entry_id); await hass.async_block_till_done()
    assert not [k for k in hass_storage if k.startswith(D)]
    await ws("stand","nicht_eingerichtet")
    with pytest.raises(ServiceValidationError): await send(hass,nachricht="x")

async def test_empfaenger_in_der_app(hass,e,ws,aioclient_mock):
    await ws("empfaenger_speichern",name="Neues Pad",art="bark",wert="KEY9")
    s=await ws("stand"); x=[x for x in s["empfaenger"] if x["kuerzel"]=="neues_pad"][0]
    assert x["key_ende"]=="KEY9"[-4:] and "KEY1" not in str([{**x,"key_ende":""} for x in s["empfaenger"]])
    await ws("empfaenger_speichern",kuerzel="neues_pad",name="Pad Küche")  # leerer Key bleibt
    await ws("empfaenger_testen",kuerzel="neues_pad"); p=posts(aioclient_mock)[-1]; assert p["device_key"]=="KEY9" and "Pad Küche" in p["body"]
    await ws("empfaenger_speichern","name_vorhanden",name="max iphone",wert="K")
    await ws("empfaenger_speichern","ungueltiger_key",name="Y",wert="https://x/y")
    await ws("empfaenger_loeschen","unbekannt",kuerzel="gibtsnicht")
    await ws("server","ungueltige_adresse",bark_url="bark.local")
    await ws("server",bark_url=""); await ws("empfaenger_speichern","kein_bark_server",name="Z",wert="K")
    await ws("server",bark_url=B+"/"); assert e.data["bark_url"]==B

@pytest.mark.parametrize(("url","app","browser"),[
    ("/dash/x?a=1","homeassistant://navigate/dash/x?a=1","https://ha.example.com/dash/x?a=1"),
    ("https://ha.example.com/dash","homeassistant://navigate/dash","https://ha.example.com/dash"),
    ("/local/bild.png","https://ha.example.com/local/bild.png","https://ha.example.com/local/bild.png"),
    ("https://ha.example.com.fremd.de/x",)*3,
    ("https://example.com/a","https://example.com/a","https://example.com/a")])
async def test_links(hass,e,ws,aioclient_mock,url,app,browser):
    await send(hass,nachricht="x",url=url); assert posts(aioclient_mock)[-1]["url"]==app
    assert hass.apps[-1].data["data"]["url"]==url
    await ws("empfaenger_speichern",kuerzel="max_iphone",name="Max iPhone",im_browser=True)
    assert (await ws("stand"))["empfaenger"][0]["im_browser"]
    await send(hass,nachricht="x",url=url); assert posts(aioclient_mock)[-1]["url"]==browser
    await ws("empfaenger_speichern",kuerzel="max_iphone",name="Max"); assert (await ws("stand"))["empfaenger"][0]["im_browser"]  # bleibt

def test_editor_zeigt_nur_name_und_platzhalter():
    ordner=Path(__file__).parent.parent/"custom_components"/D
    assert set(yaml.safe_load((ordner/"services.yaml").read_text("utf-8"))["senden"]["fields"])=={"meldung","werte"}
    for sprache in ("de","en"): assert set(json.loads((ordner/f"translations/{sprache}.json").read_text("utf-8"))["services"]["senden"]["fields"])=={"meldung","werte"}

async def test_icons(hass,e,ws,hass_client_no_auth):
    datei=await ws("icon_hochladen",name="../Böse Datei",daten=PNG)
    assert datei.startswith("bose_datei-") and datei.endswith(".png")
    assert (await ws("stand"))["icons"]==[datei]
    c=await hass_client_no_auth()
    r=await c.get(f"/api/{D}/icon/{datei}"); assert r.status==200 and r.content_type=="image/png" and await r.read()==base64.b64decode(PNG)
    for weg in ("fehlt.png","..%2F..%2Fsecrets.yaml","%2e%2e%2fx.png",".storage"): assert (await c.get(f"/api/{D}/icon/{weg}")).status in (400,404)
    await ws("icon_hochladen","kein_bild",name="x",daten=base64.b64encode(b"<svg/>").decode())
    await ws("icon_hochladen","zu_gross",name="x",daten=base64.b64encode(base64.b64decode(PNG)+b"0"*1024*1024).decode())
    await ws("icon_loeschen","ungueltig",datei="../../secrets.yaml")
    await ws("meldung_speichern","invalid_format",schluessel="allgemein/p",daten={"icon":"../x.png"})
    await ws("meldung_speichern",schluessel="allgemein/p",daten={"icon":datei})
    await ws("icon_loeschen",datei=datei); s=await ws("stand"); assert s["icons"]==[] and s["meldungen"][0]["einstellungen"]["icon"]==""

async def test_nur_admins(hass,e,hass_ws_client,hass_read_only_access_token):
    c=await hass_ws_client(hass,hass_read_only_access_token)
    await c.send_json_auto_id({"type":f"{D}/stand"}); assert (await c.receive_json())["error"]["code"]=="unauthorized"

async def regel(ws, fehler=None, daten=None, id=None, **r):
    return await ws("regel_speichern",fehler,**({"regel":id} if id else {}),ausloeser={"name":"Fenster","entity":"sensor.x","bedingung":"ist","wert":"offen",**r},daten={"empfaenger":["max_iphone"],"nachricht":"{name}: {vorher} -> {zustand}",**(daten or {})})
async def setze(hass, *werte, entity="sensor.x", **attr):
    for w in werte: hass.states.async_set(entity,w,{"friendly_name":"X",**attr}); await hass.async_block_till_done()

async def test_regel_grundlagen(hass, e, ws, aioclient_mock):
    z=e.runtime_data; await setze(hass,"offen"); i=await regel(ws); assert e.runtime_data is z  # kein Neuladen
    def neu(): return [v["nachricht"] for v in e.runtime_data.verlauf]
    await setze(hass,"offen"); assert not neu()  # galt schon beim Anlegen
    await setze(hass,"zu","Offen"); assert neu()==["X: zu -> Offen"]
    v=e.runtime_data.verlauf[0]; assert (v["schluessel"],v["name"],v["titel"],v["empfaenger"])==(f"regel:{i}/","Fenster","Fenster",["Max iPhone"])
    await setze(hass,"Offen",andere=1); await setze(hass,"unavailable","Offen"); assert len(neu())==1  # Attribut und kurzer Ausfall
    await setze(hass,"zu","unavailable","offen"); assert len(neu())==2  # echter Wechsel über einen Ausfall hinweg
    await setze(hass,"zu","unknown"); assert await hass.config_entries.async_reload(e.entry_id); await hass.async_block_till_done()
    await setze(hass,"offen"); assert len(neu())==2  # nach Neustart ohne bekannten Vorzustand still
    await setze(hass,"zu","offen"); assert len(neu())==3
    m=[m for m in (await ws("stand"))["meldungen"] if m["art"]=="regel"][0]; assert m["regel"]["entity"]=="sensor.x" and m["regel"]["entity_name"]=="X" and m["gefunden"] and m["aufrufe"][0]["werte"]==["name","zustand","vorher","uhrzeit"]
    await regel(ws,id=i,aktiv=False); await setze(hass,"zu","offen"); assert len(neu())==3
    await regel(ws,id=i,name="Neu"); await setze(hass,"zu","offen"); assert e.runtime_data.verlauf[0]["name"]=="Neu"
    await ws("regel_loeschen",regel=i); await setze(hass,"zu","offen"); assert len(neu())==4 and not e.runtime_data.meldungen
    await ws("regel_loeschen","unbekannt",regel=i); await regel(ws,"unbekannt",id="weg")

async def test_regel_bedingungen(hass, e, ws):
    def n(): return len(e.runtime_data.verlauf)
    await setze(hass,"20.0",unit_of_measurement="°C"); a=await regel(ws,bedingung="ueber",wert="21,5")
    await setze(hass,"21.5",unit_of_measurement="°C"); assert n()==0
    await setze(hass,"22.1","23","20","fehler","25",unit_of_measurement="°C"); assert n()==1 and e.runtime_data.verlauf[0]["nachricht"]=="X: 21,5 °C -> 22,1 °C"
    await ws("regel_loeschen",regel=a); await setze(hass,"5"); a=await regel(ws,bedingung="unter",wert="3"); await setze(hass,"2","1"); assert n()==2
    await ws("regel_loeschen",regel=a); await setze(hass,"end"); a=await regel(ws,bedingung="nicht",wert="end"); await setze(hass,"run","spin","end","run"); assert n()==4
    await ws("regel_loeschen",regel=a); a=await regel(ws,bedingung="aendert",wert=""); await setze(hass,"a","b","unavailable","b"); assert n()==6
    await regel(ws,"wert_keine_zahl",bedingung="ueber",wert="viel"); await regel(ws,"wert_leer",wert=" "); await regel(ws,"entity_fehlt",entity=""); await regel(ws,"name_leer",name=" "); await regel(ws,"invalid_format",bedingung="x")

async def test_regel_dauer_und_einstellungen(hass, e, ws, freezer, aioclient_mock):
    def n(): return len(e.runtime_data.verlauf)
    await setze(hass,"zu"); i=await regel(ws,dauer=10); await setze(hass,"offen"); await warte(hass,freezer,minutes=9); assert n()==0
    await setze(hass,"zu","offen"); await warte(hass,freezer,minutes=9); assert n()==0  # Zeit beginnt neu
    await warte(hass,freezer,minutes=2); assert n()==1
    await setze(hass,"zu","offen"); await regel(ws,id=i,dauer=0,daten={"sperre":60}); await warte(hass,freezer,minutes=11); assert n()==1
    await setze(hass,"zu","offen","zu","offen"); assert [v["grund"] for v in e.runtime_data.verlauf[:2]]==["doppelt",None]  # normale Einstellungen gelten
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",status=400); await regel(ws,id=i); await setze(hass,"zu","offen"); assert e.runtime_data.verlauf[0]["status"]=="fehler"
    r=await ws("meldung_testen",entity="sensor.x",daten={"empfaenger":["max_ipad"],"nachricht":"{name} {zustand}"}); assert r["nachricht"]=="X offen"

async def test_bark_status(hass, e, ws, aioclient_mock, freezer):
    b=(await ws("stand"))["bark"]; assert b["erreichbar"] and b["antwortzeit"] is not None and b["fehler"] is None
    s=[x.entity_id for x in hass.states.async_all("binary_sensor")][0]; assert hass.states.get(s).state=="on"
    aioclient_mock.clear_requests(); aioclient_mock.get(B+"/ping",exc=TimeoutError)
    await warte(hass,freezer,minutes=2); assert hass.states.get(s).state=="on"
    await warte(hass,freezer,minutes=4); assert hass.states.get(s).state=="off" and hass.states.get(s).attributes["fehler"]=="Antwortet nicht"
    seit=(await ws("bark_pruefen"))["seit"]; freezer.tick(timedelta(minutes=1)); assert (await ws("bark_pruefen"))["seit"]==seit
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",json={"code":200}); await send(hass,nachricht="x"); assert hass.states.get(s).state=="on"  # Versand zählt auch
    aioclient_mock.get(B+"/ping",status=502); assert (await ws("bark_pruefen"))["fehler"]=="HTTP 502"
    await ws("server",bark_url=""); assert not hass.states.async_all("binary_sensor") and (await ws("karte"))["bark"] is None

async def test_schnell_und_karte(hass, e, ws, hass_ws_client, hass_read_only_access_token, hass_client_no_auth):
    d={"name":" Essen ","empfaenger":["max_iphone"],"nachricht":"Essen ist fertig"}
    i=await ws("schnell_speichern",daten=d); await ws("schnell_speichern","text_leer",daten={**d,"nachricht":" "}); await ws("schnell_speichern","invalid_format",daten={**d,"name":" "})
    c=await hass_ws_client(hass,hass_read_only_access_token)  # die Karte funktioniert für alle
    async def rufe(typ,**k):
        await c.send_json_auto_id({"type":f"{D}/{typ}",**k})
        while (r:=await c.receive_json())["type"]!="result": pass
        return r
    assert (await rufe("abo"))["success"]; k=(await rufe("karte",anzahl=1))["result"]; assert k["schnell"]==[{"id":i,"name":"Essen","icon":""}] and k["bark"]["erreichbar"] and "KEY1" not in str(k) and "optionen" not in k
    r=await rufe("schnell_senden",schnell=i); assert r["result"]["empfaenger"]==["Max iPhone"]
    assert len((await rufe("karte",anzahl=1))["result"]["verlauf"])==1 and (await rufe("schnell_senden",schnell="x"))["error"]["code"]=="unbekannt"
    for typ,k in (("stand",{}),("verwerfen",{"eintrag":"x"}),("schnell_loeschen",{"schnell":i}),("regel_loeschen",{"regel":"x"})): assert (await rufe(typ,**k))["error"]["code"]=="unauthorized"
    await hass.async_block_till_done(); await ws("schnell_loeschen",schnell=i); assert (await c.receive_json())["type"]=="event"; assert not (await rufe("karte"))["result"]["schnell"]
    r=await (await hass_client_no_auth()).get(f"/{D}/karte.js"); assert r.status==200 and "customElements.define" in await r.text()

async def test_sicherung_mit_regeln(hass, e, ws):
    i=await regel(ws); await ws("schnell_speichern",daten={"name":"S","empfaenger":["max_iphone"],"titel":"T"}); d=await ws("sichern")
    await ws("regel_loeschen",regel=i); await ws("einspielen",daten=d); s=await ws("stand"); assert i in s["regeln"] and len(s["schnell"])==1 and [m for m in s["meldungen"] if m["schluessel"]==f"regel:{i}/"][0]["einstellungen"]["empfaenger"]==["max_iphone"]
    await setze(hass,"zu","offen"); assert e.runtime_data.verlauf[0]["name"]=="Fenster"
    alt={k:v for k,v in d.items() if k not in ("ausloeser","schnell")}; await ws("einspielen",daten=alt); assert i in (await ws("stand"))["regeln"]  # Sicherung aus Version 2

@pytest.fixture
async def boxen(hass, ws, monkeypatch, entity_registry):
    """HomePod über Music Assistant, einfacher Lautsprecher und Echo."""
    from custom_components.nachrichtenzentrale import ansage
    ma=entity_registry.async_get_or_create("media_player","music_assistant","1",suggested_object_id="homepod").entity_id
    echo=entity_registry.async_get_or_create("notify","alexa_devices","1",suggested_object_id="echo_speak").entity_id
    entity_registry.async_get_or_create("notify","mobile_app","1",suggested_object_id="handy")
    hass.states.async_set(ma,"playing",{"friendly_name":"HomePod","supported_features":512|1048576}); hass.states.async_set("media_player.radio","off",{"friendly_name":"Radio","supported_features":512})
    hass.states.async_set("media_player.tv","off",{"supported_features":1}); hass.states.async_set(echo,"unknown",{"friendly_name":"Echo"}); hass.states.async_set("notify.handy","unknown")
    hass.states.async_set("person.max","home")
    monkeypatch.setattr(ansage,"_tts_adresse",lambda hass,text,dienst,stimme: f"tts:{text}|{dienst}|{stimme}")
    hass.gespielt=async_mock_service(hass,"media_player","play_media"); hass.echo=async_mock_service(hass,"notify","send_message")
    await ws("empfaenger_speichern",art="lautsprecher",name="Wohnzimmer",wert=ma,lautstaerke=40,signalton=True,user="egal")
    await ws("empfaenger_speichern",art="lautsprecher",name="Echo",wert=echo)

async def test_lautsprecher_auswahl(hass, e, ws, boxen):
    s=await ws("stand"); assert [(l["entity_id"],l["ansage"],l["lautstaerke"]) for l in s["lautsprecher"]]==[("notify.echo_speak",True,False),("media_player.homepod",True,True)]  # nur Music Assistant und Echo
    assert [(g["name"],g["user"],g["lautstaerke"]) for g in s["empfaenger"] if g["art"]=="lautsprecher"]==[("Wohnzimmer",None,40),("Echo",None,0)]
    assert (await send(hass,nachricht="x"))["empfaenger"]==["Max iPhone","Max iPad"] and not hass.gespielt  # „Alle“ meint keine Lautsprecher
    await ws("empfaenger_speichern","lautsprecher_fehlt",art="lautsprecher",name="X",wert="media_player.weg"); await ws("empfaenger_speichern","lautsprecher_fehlt",art="lautsprecher",name="X",wert="light.lampe"); await ws("empfaenger_speichern","lautsprecher_fehlt",art="lautsprecher",name="X",wert="media_player.radio")
    r=await ws("schreiben",empfaenger=["wohnzimmer","echo","max_iphone"],nachricht="Essen ist fertig 🍝"); assert r["empfaenger"]==["Max iPhone","Wohnzimmer","Echo"]
    d=hass.gespielt[0].data; assert d["entity_id"]=="media_player.homepod" and d["media_content_id"]=="tts:Essen ist fertig.||" and d["announce"] and d["extra"]=={"use_pre_announce":True,"announce_volume":40}
    assert dict(hass.echo[0].data)=={"entity_id":"notify.echo_speak","message":"Essen ist fertig."}
    sub=[x for x in e.subentries.values() if x.title=="Wohnzimmer"][0]; hass.config_entries.async_update_subentry(e,sub,data={**sub.data,"dienst":"media_player.radio"}); await hass.async_block_till_done()  # aus 3.2.0
    assert "media_player.radio" in [l["entity_id"] for l in (await ws("stand"))["lautsprecher"]]
    await ws("empfaenger_speichern",kuerzel="wohnzimmer",name="Wohnzimmer",wert="media_player.radio"); await ws("empfaenger_testen",kuerzel="wohnzimmer"); assert "extra" not in hass.gespielt[-1].data
    sub=[x for x in e.subentries.values() if x.title=="Echo"][0]; f=await hass.config_entries.subentries.async_init((e.entry_id,"empfaenger"),context={"source":"reconfigure","subentry_id":sub.subentry_id}); assert f["reason"]=="nur_in_app"
    d=await ws("sichern"); await ws("empfaenger_loeschen",kuerzel="echo"); assert (await ws("einspielen",daten=d))["ohne_key"]==[] and "echo" in e.runtime_data.empfaenger

async def test_lautsprecher_regeln(hass, e, ws, boxen, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin"); freezer.move_to("2026-12-21 15:00:00+01:00"); n=lambda: len(hass.echo)
    await stell(ws,empfaenger=["echo","max_iphone"],titel="🪫 Akku",nachricht="{g}: 12 %"); await send(hass,meldung="m",werte={"g":"Tür"}); assert hass.echo[-1].data["message"]=="Akku. Tür: 12 %."
    await stell(ws,empfaenger=["echo","max_iphone"],ansage="Bitte {g} laden!",ruhezeit="normal"); await send(hass,meldung="m",werte={"g":"Tür"}); assert hass.echo[-1].data["message"]=="Bitte Tür laden!" and n()==2
    hass.states.async_set("person.max","Arbeit"); r=await send(hass,meldung="m"); assert r["empfaenger"]==["Max iPhone"] and n()==2  # niemand zuhause
    hass.states.async_set("person.max","home"); await stell(ws,empfaenger=["echo"],anwesenheit="unterwegs"); assert (await send(hass,meldung="m"))["status"]=="unterdrueckt" and n()==2
    await ws("optionen",daten={"ruhe_aktiv":True}); freezer.move_to("2026-12-21 23:00:00+01:00")
    for modus in ("normal","leise","sammeln","verwerfen"):
        await stell(ws,empfaenger=["echo"],ruhezeit=modus); r=await send(hass,meldung="m"); assert (r["status"],r["grund"])==("unterdrueckt","ruhezeit"),modus
    assert n()==2 and not (await ws("stand"))["wartend"]
    await stell(ws,empfaenger=["echo","max_iphone"],ruhezeit="normal"); assert (await send(hass,meldung="m"))["empfaenger"]==["Max iPhone"]
    await send(hass,meldung="m",wichtigkeit="critical",nachricht="Wasser"); assert n()==3  # Notfall

async def test_lautsprecher_fehler(hass, e, ws, boxen, monkeypatch):
    from custom_components.nachrichtenzentrale import ansage
    hass.states.async_set("media_player.homepod","unavailable"); r=await ws("schreiben",empfaenger=["wohnzimmer","max_iphone"],nachricht="x"); assert r["status"]=="teilweise" and r["fehler"]=={"Wohnzimmer":"Lautsprecher nicht erreichbar"}
    ende=asyncio.Event()
    async def langsam(call): await ende.wait()
    hass.services.async_register("notify","send_message",langsam); monkeypatch.setattr(ansage,"WARTEN",0.05)
    r=await ws("schreiben",empfaenger=["echo"],nachricht="lang"); assert r["status"]=="gesendet"  # lange Ansagen halten nichts auf
    ende.set(); await hass.async_block_till_done(wait_background_tasks=True)

def test_sprechtext():
    from custom_components.nachrichtenzentrale.ansage import sprechtext
    assert sprechtext("Nachricht","Essen ist fertig!")=="Essen ist fertig!"
    assert sprechtext("✅ Zugestellt (DHL)","Paket ist da\n\n• 21,5 °C – ok https://x.de/a?b")=="Zugestellt (DHL). Paket ist da. 21,5 °C – ok."
    assert sprechtext("🎉","🎉")=="" and len(sprechtext("T","x"*2000))==600

async def test_sprachdienst(hass, monkeypatch):
    from types import SimpleNamespace as N
    from custom_components.nachrichtenzentrale import ansage
    sprachen={"tts.home_assistant_cloud":"de-DE","tts.englisch":None,"tts.anderer":"de"}
    monkeypatch.setattr(ansage,"_sprache",lambda hass,d: sprachen[d])
    with pytest.raises(HomeAssistantError): ansage.waehle_dienst(hass,"")
    for t in ("anderer","englisch","home_assistant_cloud"): hass.states.async_set(f"tts.{t}","unknown")
    assert ansage.waehle_dienst(hass,"")==("tts.home_assistant_cloud","de-DE") and ansage.waehle_dienst(hass,"tts.anderer")[0]=="tts.anderer" and ansage.waehle_dienst(hass,"tts.englisch")[0]=="tts.home_assistant_cloud"

async def test_echter_sprachdienst(hass, e, ws, entity_registry):
    """Ohne Attrappen: Stimme und Sprache kommen beim Sprachdienst von Home Assistant an."""
    from homeassistant.components import tts
    from homeassistant.components.tts.media_source import parse_media_source_id
    hass.config.components.add("ffmpeg"); hass.config.language="de"
    class Dienst(tts.TextToSpeechEntity):
        _attr_name="Probe"; _attr_unique_id="probe"; _attr_default_language="en-US"; _attr_supported_languages=["en-US","de-DE","de-AT"]; _attr_supported_options=["voice"]
        def async_get_supported_voices(self,language): return [tts.Voice("anna_"+language,"Anna")]
    assert await async_setup_component(hass,"tts",{}); d=Dienst(); await hass.data["tts"].async_add_entities([d]); await hass.async_block_till_done()
    assert (await ws("stand"))["tts_dienste"]==[{"entity_id":d.entity_id,"name":"Probe"}] and await ws("stimmen",dienst=d.entity_id)==[{"id":"anna_de-DE","name":"Anna"}]
    entity_registry.async_get_or_create("media_player","music_assistant","1",suggested_object_id="radio"); hass.states.async_set("media_player.radio","off",{"supported_features":512}); hass.states.async_set("person.max","home"); g=async_mock_service(hass,"media_player","play_media")
    await ws("empfaenger_speichern",art="lautsprecher",name="Radio",wert="media_player.radio")
    async def sprich():
        await ws("empfaenger_testen",kuerzel="radio"); q=g[-1].data["media_content_id"]; assert q.startswith("media-source://tts/"); return parse_media_source_id(q.removeprefix("media-source://tts/"))
    q=await sprich(); assert q["message"]=="Testnachricht. Radio ist richtig eingerichtet." and q["options"]["language"]=="de-DE" and "voice" not in (q["options"]["options"] or {})
    await ws("optionen",daten={"tts_dienst":d.entity_id,"tts_stimme":"anna_de-DE"}); assert (await sprich())["options"]["options"]["voice"]=="anna_de-DE"

async def test_umstellung_von_version_2(hass,aioclient_mock,entity_registry):
    aioclient_mock.post(B+"/push",json={"code":200})
    entity_registry.async_get_or_create("person","person","1",suggested_object_id="max",original_name="Max")
    def geraet(name,**d): return {"subentry_type":"empfaenger","title":name,"unique_id":f"empfaenger-{d['kuerzel']}","data":{"art":"bark","im_browser":False,**d}}
    alt={"empfaenger":["maxs_iphone"],"wichtigkeit":"active","titel":"T","nachricht":"N","url":"","icon":"","ton":"","ruhezeit":"leise","nur_zuhause":False,"name":"X","meldung":"x"}
    e=MockConfigEntry(domain=D,version=2,data={"bark_url":B},options={"standard_empfaenger":["maxs_iphone"],"meldungen":{"allgemein/x":alt}},subentries_data=[geraet("Maxs iPhone",kuerzel="maxs_iphone",bark_key="K1"),geraet("Tablet",kuerzel="tablet",bark_key="K2")])
    e.add_to_hass(hass); assert await hass.config_entries.async_setup(e.entry_id); await hass.async_block_till_done()
    z=e.runtime_data; assert e.version==3 and z.user=={"max":{"name":"Max","person":"person.max","ersatz":""}}
    assert z.user_von(z.empfaenger["maxs_iphone"])=="max" and z.user_von(z.empfaenger["tablet"]) is None
    r=await send(hass,meldung="x"); assert r["empfaenger"]==["Maxs iPhone"] and r["user"]==["max"] and (r["titel"],r["nachricht"])==("T","N")

@pytest.fixture
async def familie(hass, ws):
    """Max mit iPhone und iPad, Anna mit iPhone und Ersatzweg."""
    hass.states.async_set("person.max","home"); hass.states.async_set("person.anna","Arbeit")
    assert await ws("user_speichern",name="Max",person="person.max")=="max"
    assert await ws("user_speichern",name=" Anna ",person="person.anna",ersatz="notify.mobile_app_ipad")=="anna"
    await ws("empfaenger_speichern",kuerzel="max_iphone",name="iPhone",user="max")
    await ws("empfaenger_speichern",kuerzel="max_ipad",name="iPad",user="max")
    await ws("empfaenger_speichern",name="iPhone",wert="KEYA",user="anna")

def namen(r): return (r["status"],r["grund"],r["empfaenger"],r["wartet"])
async def stell(ws, **d): await ws("meldung_speichern",schluessel="allgemein/m",daten=d)
async def warte(hass, freezer, **zeit):
    freezer.tick(timedelta(**zeit)); async_fire_time_changed(hass); await hass.async_block_till_done(wait_background_tasks=True)

async def test_user_und_geraete(hass, e, ws, familie):
    s=await ws("stand")
    assert {g["kuerzel"]:(g["user"],g["anzeige"]) for g in s["empfaenger"]}=={"max_iphone":("max","Max iPhone"),"max_ipad":("max","Max iPad"),"anna_iphone":("anna","Anna iPhone")}
    assert {u["kuerzel"]:u["zuhause"] for u in s["user"]}=={"max":True,"anna":False}
    await ws("empfaenger_speichern","name_vorhanden",name="IPHONE",wert="K",user="max")
    await ws("empfaenger_speichern","unbekannt",name="Neu",wert="K",user="niemand")
    await ws("user_speichern","name_vorhanden",name="max"); await ws("user_speichern","invalid_format",name=" ")
    await stell(ws,empfaenger=["user:max"]); assert (await send(hass,meldung="m"))["empfaenger"]==["Max iPhone","Max iPad"]
    await ws("empfaenger_speichern",name="Uhr",wert="KEYU",user="max")  # neues Gerät ist sofort dabei
    assert (await send(hass,meldung="m"))["empfaenger"]==["Max iPhone","Max iPad","Max Uhr"]
    await stell(ws,empfaenger=["max_ipad","user:anna"]); r=await send(hass,meldung="m"); assert r["empfaenger"]==["Max iPad","Anna iPhone"] and r["user"]==["max","anna"]
    await ws("user_speichern",kuerzel="anna",name="Anni",person="person.anna"); assert (await send(hass,meldung="m"))["empfaenger"]==["Max iPad","Anni iPhone"]
    await ws("user_loeschen",kuerzel="anna"); s=await ws("stand")
    assert [g["user"] for g in s["empfaenger"] if g["kuerzel"]=="anna_iphone"]==[None] and e.runtime_data.meldungen["allgemein/m"]["empfaenger"]==["max_ipad"]

async def test_anwesenheit_pro_user(hass, ws, familie):
    alle=["user:max","user:anna"]
    await stell(ws,empfaenger=alle,anwesenheit="zuhause"); assert namen(await send(hass,meldung="m"))==("gesendet",None,["Max iPhone","Max iPad"],[])
    await stell(ws,empfaenger=alle,anwesenheit="unterwegs"); assert (await send(hass,meldung="m"))["empfaenger"]==["Anna iPhone"]
    hass.states.async_set("person.max","unknown"); assert len((await send(hass,meldung="m"))["empfaenger"])==3  # im Zweifel senden
    hass.states.async_set("person.max","home"); await stell(ws,empfaenger=["user:max"],anwesenheit="unterwegs",nachholen=True)
    assert namen(await send(hass,meldung="m"))==("unterdrueckt","niemand_unterwegs",[],[])

async def test_beim_heimkommen_nachholen(hass, e, ws, familie, aioclient_mock, freezer):
    await stell(ws,empfaenger=["user:max","user:anna"],anwesenheit="zuhause",nachholen=True,nachricht="Fertig")
    assert namen(await send(hass,meldung="m"))==("gesendet",None,["Max iPhone","Max iPad"],["Anna iPhone"])
    await send(hass,meldung="m"); assert len((await ws("stand"))["wartend"])==1  # gleiche Nachricht nur einmal
    assert await hass.config_entries.async_reload(e.entry_id); await hass.async_block_till_done()  # übersteht Neuladen
    hass.states.async_set("person.anna","unknown"); await warte(hass,freezer,minutes=1); assert (await ws("stand"))["wartend"]
    hass.states.async_set("person.anna","home"); await hass.async_block_till_done()
    p=posts(aioclient_mock)[-1]; assert p["device_key"]=="KEYA" and p["body"].startswith("Fertig (") and p["body"].endswith(" Uhr)")
    assert not (await ws("stand"))["wartend"]
    hass.states.async_set("person.anna","Arbeit"); await send(hass,meldung="m"); await warte(hass,freezer,hours=49); assert not (await ws("stand"))["wartend"]  # verfällt

async def test_nachholen_wenn_jemand_heimkommt(hass, ws, familie):
    hass.states.async_set("person.max","Arbeit"); await stell(ws,empfaenger=["user:max","user:anna"],anwesenheit="jemand",nachholen=True)
    assert namen(await send(hass,meldung="m"))[:3]==("wartet","niemand_zuhause",[])
    hass.states.async_set("person.max","home"); await hass.async_block_till_done()
    assert (await ws("stand"))["verlauf"][0]["empfaenger"]==["Max iPhone","Max iPad","Anna iPhone"]

async def test_zusammenfassung(hass, e, ws, familie, aioclient_mock, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin"); freezer.move_to("2026-12-21 23:30:00+01:00")
    await ws("optionen",daten={"ruhe_aktiv":True})
    await stell(ws,empfaenger=["max_iphone","anna_iphone"],ruhezeit="sammeln",titel="{titel}")
    assert namen(await send(hass,meldung="m",titel="Eins",nachricht="a"))==("wartet","ruhezeit",[],["Max iPhone","Anna iPhone"])
    await send(hass,meldung="m",titel="Zwei",nachricht="b\nc"); await stell(ws,empfaenger=["max_iphone"],ruhezeit="sammeln"); await send(hass,meldung="m",titel="Drei",nachricht="Drei")
    n=len(posts(aioclient_mock)); r=await send(hass,meldung="m",wichtigkeit="critical",nachricht="Feuer"); assert r["status"]=="gesendet"
    await warte(hass,freezer,hours=7); assert len(posts(aioclient_mock))==n+1  # 6:30 Uhr, noch still
    assert await hass.config_entries.async_reload(e.entry_id); await hass.async_block_till_done()
    await warte(hass,freezer,minutes=31); p=posts(aioclient_mock)[n+1:]; assert len(p)==2
    k={x["device_key"]:x for x in p}
    assert k["KEY1"]["title"]=="3 Nachrichten aus der Ruhezeit" and k["KEY1"]["body"]=="• Eins: a (21.12. 23:30 Uhr)\n• Zwei: b, c (21.12. 23:30 Uhr)\n• Drei (21.12. 23:30 Uhr)"
    assert k["KEYA"]["title"]=="2 Nachrichten aus der Ruhezeit"
    await warte(hass,freezer,hours=1); assert len(posts(aioclient_mock))==n+3

def test_zusammenfassung_bleibt_kurz():
    from custom_components.nachrichtenzentrale.warten import zusammenfassung
    n={"text":"x"*200,"titel":"T","gruppe":"G"}
    t=zusammenfassung([{"nachricht":n,"erstellt":"2026-12-21T10:00:00+01:00"}]*50).text; assert len(t)<1600 and t.endswith("weitere")

async def test_doppelte(hass, ws, familie, aioclient_mock, freezer):
    await stell(ws,empfaenger=["max_iphone"],sperre=5)
    assert (await send(hass,meldung="m",nachricht="a"))["status"]=="gesendet"
    assert (await send(hass,meldung="m",nachricht="a"))["grund"]=="doppelt"
    assert (await send(hass,meldung="m",nachricht="b"))["status"]=="gesendet"
    freezer.tick(timedelta(minutes=6)); assert (await send(hass,meldung="m",nachricht="a"))["status"]=="gesendet"
    await stell(ws,empfaenger=["max_iphone"],sperre=5,sperre_art="alle"); await send(hass,meldung="m",nachricht="c"); assert (await send(hass,meldung="m",nachricht="d"))["grund"]=="doppelt"
    freezer.tick(timedelta(minutes=6)); aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",status=400)
    for _ in range(2):  # Fehlgeschlagenes sperrt nicht
        with pytest.raises(HomeAssistantError): await send(hass,meldung="m",nachricht="e")

async def test_ersetzen(hass, ws, familie, automationen, aioclient_mock):
    await stell(ws,empfaenger=["max_iphone"],ersetzen="nachricht"); await send(hass,meldung="m",nachricht="a"); await send(hass,meldung="m",nachricht="b")
    a,b=posts(aioclient_mock)[-2:]; assert a["id"]==b["id"]
    # Gleiche Kennung ersetzt auch andere Nachrichten derselben Automation.
    for m in ("akku_schwach","geladen"): await ws("meldung_speichern",schluessel=f"automation:a1/{m}",daten={"empfaenger":["max_iphone"],"ersetzen":"kennung","kennung":"fest"})
    await feuere(hass,"akku",name="T",leer=True); await feuere(hass,"akku",name="T",leer=False); c,d=posts(aioclient_mock)[-2:]; assert c["id"]==d["id"]!=a["id"]
    await ws("meldung_speichern",schluessel="automation:a1/akku_schwach",daten={"empfaenger":["max_iphone"],"ersetzen":"kennung","kennung":"{geraet}"})
    await feuere(hass,"akku",name="X",leer=True); await feuere(hass,"akku",name="Y",leer=True); x,y=posts(aioclient_mock)[-2:]; assert x["id"]!=y["id"]

async def test_erinnern(hass, e, ws, familie, aioclient_mock, freezer):
    regel=dict(empfaenger=["max_iphone"],erinnern=10,erinnern_max=2,erledigt_entity="sensor.trockner",erledigt_zustand="end",erledigt_ist=False,titel="Fertig")
    hass.states.async_set("sensor.trockner","end"); await stell(ws,**regel); n=len(posts(aioclient_mock))
    def neu(): return posts(aioclient_mock)[n:]
    await send(hass,meldung="m"); await warte(hass,freezer,minutes=5); assert len(neu())==1
    await warte(hass,freezer,minutes=6); assert neu()[1]["title"]=="Erinnerung: Fertig" and neu()[0]["id"]==neu()[1]["id"]
    assert await hass.config_entries.async_reload(e.entry_id); await hass.async_block_till_done(); assert (await ws("stand"))["erinnerungen"][0]["uebrig"]==1
    hass.states.async_set("sensor.trockner","unavailable"); await hass.async_block_till_done(); assert (await ws("stand"))["erinnerungen"]
    hass.states.async_set("sensor.trockner","running"); await hass.async_block_till_done(); assert not (await ws("stand"))["erinnerungen"]
    await warte(hass,freezer,minutes=30); assert len(neu())==2
    await send(hass,meldung="m"); assert not (await ws("stand"))["erinnerungen"]  # schon erledigt
    hass.states.async_set("sensor.trockner","end"); await send(hass,meldung="m"); n=len(posts(aioclient_mock))
    for _ in range(5): await warte(hass,freezer,minutes=11)
    assert len(neu())==2  # höchstens zweimal
    await send(hass,meldung="m"); x=(await ws("stand"))["erinnerungen"][0]["id"]; await ws("verwerfen",eintrag=x); assert not (await ws("stand"))["erinnerungen"]; await ws("verwerfen","unbekannt",eintrag=x)
    await send(hass,meldung="m"); await stell(ws,**{**regel,"erinnern":0}); assert not (await ws("stand"))["erinnerungen"]

async def test_ersatzweg(hass, ws, familie, aioclient_mock):
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",status=400); n=len(hass.apps)
    await stell(ws,empfaenger=["user:anna"]); r=await send(hass,meldung="m",nachricht="x")
    assert r["status"]=="teilweise" and r["empfaenger"]==["Anna (Ersatzweg)"] and "Anna iPhone" in r["fehler"] and len(hass.apps)==n+1
    await stell(ws,empfaenger=["max_iphone"])  # ohne Ersatzweg
    with pytest.raises(HomeAssistantError): await send(hass,meldung="m",nachricht="x")

async def test_schreiben_und_erneut(hass, ws, familie, aioclient_mock):
    r=await ws("schreiben",empfaenger=["user:max"],nachricht="Essen ist fertig",wichtigkeit="time_sensitive",url="/kueche")
    assert r["empfaenger"]==["Max iPhone","Max iPad"]; p=posts(aioclient_mock)[-1]; assert p["body"]=="Essen ist fertig" and p["title"]=="Nachricht" and p["url"]=="homeassistant://navigate/kueche"
    await ws("schreiben","text_leer",empfaenger=["user:max"]); assert (await ws("schreiben",empfaenger=[],titel="x"))["grund"]=="kein_empfaenger"
    v=[x for x in (await ws("stand"))["verlauf"] if x["erneut"]][0]; r=await ws("erneut",eintrag=v["id"]); assert r["nachricht"]=="Essen ist fertig" and r["id"]!=v["id"]
    await ws("erneut","unbekannt",eintrag="x")
    assert "erneut" not in hass.states.async_all("sensor")[0].attributes["verlauf"][0]

async def test_entitaeten(hass, ws):
    hass.states.async_set("sensor.trockner","end",{"friendly_name":"Trockner Status","options":["end","running"]}); hass.states.async_set("binary_sensor.tuer","on")
    assert (await ws("entitaeten",suche="status trock"))==[{"entity_id":"sensor.trockner","name":"Trockner Status","zustand":"end","zustaende":["end","running"]}]
    assert (await ws("entitaeten",suche="binary_sensor.tuer"))[0]["zustaende"]==["on","off"]

async def test_sichern_und_einspielen(hass, e, ws, familie):
    await stell(ws,empfaenger=["user:anna"],titel="Alt"); await ws("optionen",daten={"ruhe_aktiv":True,"standard_empfaenger":["user:max"]})
    ohne=await ws("sichern"); assert "KEY" not in json.dumps(ohne); mit=await ws("sichern",mit_keys=True); assert "KEYA" in json.dumps(mit)
    await stell(ws,titel="Neu"); await ws("user_loeschen",kuerzel="anna"); await ws("empfaenger_loeschen",kuerzel="anna_iphone"); await ws("empfaenger_speichern",kuerzel="max_iphone",name="Telefon")
    assert (await ws("einspielen",daten=ohne))=={"ohne_key":["Anna iPhone"]}
    assert (await ws("einspielen",daten=mit))=={"ohne_key":[]}
    s=await ws("stand"); assert {g["anzeige"] for g in s["empfaenger"]}=={"Max iPhone","Max iPad","Anna iPhone"} and s["optionen"]["ruhe_aktiv"]
    assert e.runtime_data.empfaenger["max_iphone"].data["bark_key"]=="KEY1" and e.options["standard_empfaenger"]==["user:max"]
    assert (await ws("sichern",mit_keys=True))["user"]==mit["user"]; await ws("einspielen",daten=mit); r=await send(hass,meldung="m",wichtigkeit="critical"); assert r["titel"]=="Alt"
    await ws("einspielen","invalid_format",daten={**mit,"format":2}); await ws("einspielen","invalid_format",daten={**mit,"geraete":[{"kuerzel":"../x"}]})

async def test_umstellung_von_version_1(hass,aioclient_mock,hass_storage):
    aioclient_mock.post(B+"/push",json={"code":200})
    def eintrag(typ,name,**d): return {"subentry_type":typ,"title":name,"unique_id":f"{typ}-{d['kuerzel']}","data":d}
    e=MockConfigEntry(domain=D,title="Nachrichtenzentrale",version=1,data={"bark_url":B},options={"ruhe_aktiv":False,"ruhe_von":"22:00:00","ruhe_bis":"07:00:00","personen":[],"verlauf_max":100},subentries_data=[
        eintrag("empfaenger","Max iPhone",kuerzel="max_iphone",art="bark",bark_key="K1"),eintrag("empfaenger","Max iPad",kuerzel="max_ipad",art="bark",bark_key="K2"),
        eintrag("kategorie","Lieferungen",kuerzel="pakete",wichtigkeit="active",ruhezeit="verwerfen",nur_zuhause=True,empfaenger=["max_ipad"],ton="bell")])
    hass_storage[f"{D}.{e.entry_id}"]={"version":1,"minor_version":1,"key":f"{D}.{e.entry_id}","data":{"verlauf":[{"zeit":"2026-12-21T10:00:00+01:00","kategorie":"Alt","titel":"T","nachricht":"N","wichtigkeit":"active","status":"gesendet","grund":None,"empfaenger":[],"fehler":{}}]}}
    e.add_to_hass(hass); assert await hass.config_entries.async_setup(e.entry_id); await hass.async_block_till_done()
    assert e.version==3 and {s.subentry_type for s in e.subentries.values()}=={"empfaenger"}
    r=await send(hass,kategorie="pakete",nachricht="x",wichtigkeit="time_sensitive")  # alter Aufruf
    assert r["empfaenger"]==["Max iPad"] and r["wichtigkeit"]=="time_sensitive" and posts(aioclient_mock)[-1]["sound"]=="bell"
    m=e.runtime_data.meldungen["allgemein/pakete"]; assert m["ruhezeit"]=="verwerfen" and m["anwesenheit"]=="jemand" and "nur_zuhause" not in m
    v=await hass.services.async_call(D,"verlauf",{"kategorie":"Alt"},blocking=True,return_response=True); assert len(v["verlauf"])==1

async def test_bark_url(hass,aioclient_mock):
    r=await hass.config_entries.flow.async_init(D,context={"source":"user"})
    r=await hass.config_entries.flow.async_configure(r["flow_id"],{"bark_url":"bark.local"}); assert r["errors"]=={"bark_url":"ungueltige_adresse"}
    aioclient_mock.get(B+"/ping",text="<html>"); r=await hass.config_entries.flow.async_configure(r["flow_id"],{"bark_url":B}); assert r["errors"]=={"bark_url":"kein_bark"}
    aioclient_mock.clear_requests(); aioclient_mock.get(B+"/ping",exc=TimeoutError); r=await hass.config_entries.flow.async_configure(r["flow_id"],{"bark_url":B}); assert r["errors"]=={"bark_url":"nicht_erreichbar"}
    r=await hass.config_entries.flow.async_configure(r["flow_id"],{}); assert r["type"]=="create_entry"; await hass.async_block_till_done()
    e=r["result"]
    f=await hass.config_entries.subentries.async_init((e.entry_id,"empfaenger"),context={"source":"user"})
    f=await hass.config_entries.subentries.async_configure(f["flow_id"],{"next_step_id":"bark"}); assert f["reason"]=="kein_bark_server"
    aioclient_mock.clear_requests(); aioclient_mock.get(B+"/ping",json={"message":"pong"})
    r=await hass.config_entries.flow.async_init(D,context={"source":"reconfigure","entry_id":e.entry_id}); r=await hass.config_entries.flow.async_configure(r["flow_id"],{"bark_url":B}); assert r["reason"]=="reconfigure_successful"
    await hass.async_block_till_done(); assert e.data["bark_url"]==B
