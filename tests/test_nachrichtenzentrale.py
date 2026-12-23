import base64
import json
from pathlib import Path
import pytest
import yaml
from homeassistant import config_entries
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er, device_registry as dr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service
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
async def ws(hass, e, hass_ws_client):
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
    await ws("meldung_speichern",schluessel="allgemein/pakete",daten={"nur_zuhause":True})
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

async def test_umstellung_von_version_1(hass,aioclient_mock,hass_storage):
    aioclient_mock.post(B+"/push",json={"code":200})
    def eintrag(typ,name,**d): return {"subentry_type":typ,"title":name,"unique_id":f"{typ}-{d['kuerzel']}","data":d}
    e=MockConfigEntry(domain=D,title="Nachrichtenzentrale",version=1,data={"bark_url":B},options={"ruhe_aktiv":False,"ruhe_von":"22:00:00","ruhe_bis":"07:00:00","personen":[],"verlauf_max":100},subentries_data=[
        eintrag("empfaenger","Max iPhone",kuerzel="max_iphone",art="bark",bark_key="K1"),eintrag("empfaenger","Max iPad",kuerzel="max_ipad",art="bark",bark_key="K2"),
        eintrag("kategorie","Lieferungen",kuerzel="pakete",wichtigkeit="active",ruhezeit="verwerfen",nur_zuhause=False,empfaenger=["max_ipad"],ton="bell")])
    hass_storage[f"{D}.{e.entry_id}"]={"version":1,"minor_version":1,"key":f"{D}.{e.entry_id}","data":{"verlauf":[{"zeit":"2026-12-21T10:00:00+01:00","kategorie":"Alt","titel":"T","nachricht":"N","wichtigkeit":"active","status":"gesendet","grund":None,"empfaenger":[],"fehler":{}}]}}
    e.add_to_hass(hass); assert await hass.config_entries.async_setup(e.entry_id); await hass.async_block_till_done()
    assert e.version==2 and {s.subentry_type for s in e.subentries.values()}=={"empfaenger"}
    r=await send(hass,kategorie="pakete",nachricht="x",wichtigkeit="time_sensitive")  # alter Aufruf
    assert r["empfaenger"]==["Max iPad"] and r["wichtigkeit"]=="time_sensitive" and posts(aioclient_mock)[-1]["sound"]=="bell"
    assert e.runtime_data.meldungen["allgemein/pakete"]["ruhezeit"]=="verwerfen"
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
