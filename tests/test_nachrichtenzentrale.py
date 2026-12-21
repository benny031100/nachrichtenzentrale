import json
from datetime import timedelta
import pytest
from homeassistant import config_entries
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er, device_registry as dr
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_mock_service
from unittest.mock import patch
D="nachrichtenzentrale"; B="http://bark.local:8080"

async def sub(hass, e, typ, daten, menu=None):
    r=await hass.config_entries.subentries.async_init((e.entry_id,typ),context={"source":"user"})
    if menu: r=await hass.config_entries.subentries.async_configure(r["flow_id"],{"next_step_id":menu})
    assert r["type"]=="form",r
    return await hass.config_entries.subentries.async_configure(r["flow_id"],daten)

@pytest.fixture
async def e(hass, aioclient_mock):
    aioclient_mock.get(B+"/ping",json={"code":200,"message":"pong"})
    aioclient_mock.post(B+"/push",json={"code":200})
    hass.config.external_url="https://ha.example.com"
    r=await hass.config_entries.flow.async_init(D,context={"source":"user"})
    r=await hass.config_entries.flow.async_configure(r["flow_id"],{"bark_url":B+"/","startkategorien":["Pakete","Klingel"]})
    assert r["type"]=="create_entry",r
    await hass.async_block_till_done()
    e=r["result"]
    hass.apps=async_mock_service(hass,"notify","mobile_app_ipad")
    r=await sub(hass,e,"empfaenger",{"name":"Max iPhone","bark_key":"KEY1","kategorien":["pakete","klingel"]},"bark")
    assert r["type"]=="create_entry",r
    r=await sub(hass,e,"empfaenger",{"name":"Max iPad","dienst":"notify.mobile_app_ipad","kategorien":["klingel"]},"app")
    assert r["type"]=="create_entry",r
    await hass.async_block_till_done()
    return e

def posts(m): return [c[2] for c in m.mock_calls if c[0].upper()=="POST"]
async def send(hass,**k): return await hass.services.async_call(D,"senden",k,blocking=True,return_response=True)

async def test_routing(hass,e,aioclient_mock):
    assert e.data["bark_url"]==B
    print(sorted(s.entity_id+"="+s.state for s in hass.states.async_all()))
    assert hass.states.get("switch.pakete_max_iphone").state=="on"
    assert hass.states.get("switch.pakete_max_ipad").state=="off"
    r=await send(hass,kategorie="Pakete",nachricht="da",url="/dash/x",wichtigkeit="time_sensitive",anruf=True,tag="t")
    assert r["status"]=="gesendet" and r["empfaenger"]==["Max iPhone"]
    p=posts(aioclient_mock)[-1]
    assert p=={"device_key":"KEY1","title":"Pakete","body":"da","group":"Pakete","level":"timeSensitive","url":"https://ha.example.com/dash/x","call":"1","id":"t"}
    assert not hass.apps
    z=e.runtime_data
    await hass.services.async_call("switch","turn_on",{"entity_id":"switch.pakete_max_ipad"},blocking=True)
    await hass.services.async_call("switch","turn_off",{"entity_id":"switch.pakete_max_iphone"},blocking=True)
    await hass.async_block_till_done()
    assert e.runtime_data is z  # kein Neuladen
    assert hass.states.get("switch.pakete_max_ipad").state=="on"
    n=len(posts(aioclient_mock))
    await send(hass,kategorie="pakete",nachricht="x",titel="T",wichtigkeit="critical")
    assert len(posts(aioclient_mock))==n
    assert hass.apps[0].data["data"]["push"]=={"interruption-level":"critical","sound":{"name":"default","critical":1,"volume":1.0}}
    with pytest.raises(ServiceValidationError): await send(hass,kategorie="gibtsnicht",nachricht="x")
    await hass.services.async_call("notify","send_message",{"entity_id":"notify.klingel","message":"hi","title":"Tür"},blocking=True)
    assert posts(aioclient_mock)[-1]["title"]=="Tür" and len(hass.apps)==2
    await hass.services.async_call("button","press",{"entity_id":"button.max_iphone_testnachricht" if hass.states.get("button.max_iphone_testnachricht") else "button.max_iphone_test_message"},blocking=True)
    assert posts(aioclient_mock)[-1]["title"]=="Testnachricht"
    from homeassistant.helpers.service import SERVICE_DESCRIPTION_CACHE as C; d=hass.data[C]
    assert {"value":"klingel","label":"Klingel"} in d[(D,"senden")]["fields"]["kategorie"]["selector"]["select"]["options"]
    v=await hass.services.async_call(D,"verlauf",{"kategorie":"Pakete"},blocking=True,return_response=True)
    assert len(v["verlauf"])==2
    s=[s for s in hass.states.async_all("sensor")][0]; assert len(s.attributes["verlauf"])==4
    # Neuladen behält Verlauf und Schalter
    assert await hass.config_entries.async_reload(e.entry_id); await hass.async_block_till_done()
    assert len(e.runtime_data.verlauf)==4 and hass.states.get("switch.pakete_max_ipad").state=="on"

@pytest.mark.parametrize(("jetzt","ruhig"),[("2026-12-21 23:30:00+01:00",True),("2026-12-21 06:59:00+01:00",True),("2026-12-21 07:00:00+01:00",False),("2026-12-21 15:00:00+01:00",False)])
async def test_ruhe(hass,e,aioclient_mock,freezer,jetzt,ruhig):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(jetzt)
    ruhe=[s.entity_id for s in hass.states.async_all("switch") if "von" in s.attributes][0]
    r=await send(hass,kategorie="pakete",nachricht="x"); assert r["wichtigkeit"]=="active"
    await hass.services.async_call("switch","turn_on",{"entity_id":ruhe},blocking=True); await hass.async_block_till_done()
    assert hass.states.get(ruhe).state=="on"
    r=await send(hass,kategorie="pakete",nachricht="x",anruf=True)
    assert r["wichtigkeit"]==("passive" if ruhig else "active")
    assert ("call" in posts(aioclient_mock)[-1])==(not ruhig)
    r=await send(hass,kategorie="pakete",nachricht="x",wichtigkeit="critical"); assert posts(aioclient_mock)[-1]["level"]=="critical"
    k=e.runtime_data.kategorien["pakete"]
    hass.config_entries.async_update_subentry(e,k,data={**k.data,"ruhezeit":"verwerfen"}); await hass.async_block_till_done()
    r=await send(hass,kategorie="pakete",nachricht="x"); assert (r["status"],r["grund"])==(("unterdrueckt","ruhezeit") if ruhig else ("gesendet",None))

async def test_zuhause(hass,e):
    s=[x for x in e.subentries.values() if x.title=="Pakete"][0]
    r=await e.start_subentry_reconfigure_flow(hass,s.subentry_id) if hasattr(e,"start_subentry_reconfigure_flow") else await hass.config_entries.subentries.async_init((e.entry_id,"kategorie"),context={"source":"reconfigure","subentry_id":s.subentry_id})
    r=await hass.config_entries.subentries.async_configure(r["flow_id"],{"name":"Lieferungen","empfaenger":["max_iphone"],"wichtigkeit":"active","ruhezeit":"leise","nur_zuhause":True})
    assert r["reason"]=="reconfigure_successful"; await hass.async_block_till_done()
    assert (await send(hass,kategorie="pakete",nachricht="x"))["kategorie"]=="Lieferungen"  # altes Kürzel gilt weiter
    hass.states.async_set("person.max","Arbeit"); hass.states.async_set("person.anna","unknown")
    r=await send(hass,kategorie="Lieferungen",nachricht="x"); assert r["grund"]=="niemand_zuhause"
    hass.states.async_set("person.anna","home")
    r=await send(hass,kategorie="pakete",nachricht="x"); assert r["status"]=="gesendet"
    # Options-Dialog
    o=await hass.config_entries.options.async_init(e.entry_id)
    o=await hass.config_entries.options.async_configure(o["flow_id"],{"ruhe_aktiv":True,"ruhe_von":"23:00:00","ruhe_bis":"06:00:00","personen":["person.max"],"verlauf_max":10})
    assert o["type"]=="create_entry"; await hass.async_block_till_done()
    r=await send(hass,kategorie="pakete",nachricht="x"); assert r["grund"]=="niemand_zuhause"
    o=await hass.config_entries.options.async_init(e.entry_id)
    o=await hass.config_entries.options.async_configure(o["flow_id"],{"ruhe_aktiv":False,"ruhe_von":"23:00:00","ruhe_bis":"06:00:00","verlauf_max":10})
    await hass.async_block_till_done(); assert e.options["personen"]==[]
    for _ in range(15): await send(hass,kategorie="pakete",nachricht="x")
    assert len(e.runtime_data.verlauf)==10

async def test_fehler(hass,e,aioclient_mock,caplog):
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",status=500)
    with patch("custom_components.nachrichtenzentrale.zentrale.PAUSE",0):
        r=await send(hass,kategorie="klingel",nachricht="x")
        assert r["status"]=="teilweise" and r["empfaenger"]==["Max iPad"] and len(posts(aioclient_mock))==3
        with pytest.raises(HomeAssistantError): await send(hass,kategorie="pakete",nachricht="x")
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",status=400)
    with pytest.raises(HomeAssistantError): await send(hass,kategorie="pakete",nachricht="x")
    assert len(posts(aioclient_mock))==1
    aioclient_mock.clear_requests(); aioclient_mock.post(B+"/push",exc=TimeoutError)
    with pytest.raises(HomeAssistantError): await send(hass,kategorie="pakete",nachricht="x")
    assert len(posts(aioclient_mock))==1

async def test_formulare_und_loeschen(hass,e,aioclient_mock,hass_storage):
    r=await sub(hass,e,"empfaenger",{"name":"max iphone","bark_key":"http://x/K"},"bark")
    assert r["errors"]=={"name":"name_vorhanden","bark_key":"ungueltiger_key"}
    r=await sub(hass,e,"empfaenger",{"name":"Neu","dienst":"notify.mobile_app_nix"},"app"); assert r["errors"]=={"dienst":"dienst_unbekannt"}
    r=await sub(hass,e,"kategorie",{"name":" ","wichtigkeit":"active","ruhezeit":"leise","nur_zuhause":False}); assert r["errors"]
    r=await sub(hass,e,"kategorie",{"name":"Wäsche","empfaenger":["max_ipad"],"wichtigkeit":"passive","ruhezeit":"leise","nur_zuhause":False}); assert r["type"]=="create_entry"
    await hass.async_block_till_done(); assert hass.states.get("switch.wasche_max_ipad").state=="on"
    for art,titel,neu in (("empfaenger","Max iPhone",{"name":"B Phone","bark_key":"KEY2"}),):
        s=[x for x in e.subentries.values() if x.title==titel][0]
        r=await hass.config_entries.subentries.async_init((e.entry_id,art),context={"source":"reconfigure","subentry_id":s.subentry_id})
        r=await hass.config_entries.subentries.async_configure(r["flow_id"],neu); assert r["type"]=="abort"
    await hass.async_block_till_done()
    await send(hass,kategorie="pakete",nachricht="x"); assert posts(aioclient_mock)[-1]["device_key"]=="KEY2"
    s=[x for x in e.subentries.values() if x.title=="Max iPad"][0]
    hass.config_entries.async_remove_subentry(e,s.subentry_id); await hass.async_block_till_done()
    assert not [x for x in er.async_get(hass).entities if "ipad" in x]
    s=[x for x in e.subentries.values() if x.title=="Klingel"][0]
    hass.config_entries.async_remove_subentry(e,s.subentry_id); await hass.async_block_till_done()
    assert not [x for x in er.async_get(hass).entities if "klingel" in x]
    assert "Klingel" not in [d.name for d in dr.async_get(hass).devices]
    await hass.config_entries.async_remove(e.entry_id); await hass.async_block_till_done()
    assert not [k for k in hass_storage if k.startswith(D)]
    with pytest.raises(ServiceValidationError): await send(hass,kategorie="pakete",nachricht="x")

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
