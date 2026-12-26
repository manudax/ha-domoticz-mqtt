"""Tests de l'import Domoticz : association des dispositifs et client HTTP (faux serveur Domoticz)."""
import base64
import importlib
import pathlib
import sys
import types
import unittest

# Paquet factice pointant sur le dossier de l'intégration (évite d'importer Home Assistant)
_DIR = pathlib.Path(__file__).parent.parent / "custom_components" / "domoticz_mqtt"
_pkg = types.ModuleType("dz")
_pkg.__path__ = [str(_DIR)]
sys.modules["dz"] = _pkg
importer = importlib.import_module("dz.importer")

try:
    import aiohttp
    from aiohttp import web
    from aiohttp.test_utils import TestServer
    api = importlib.import_module("dz.domoticz_api")
except ImportError:  # aiohttp absent : les tests réseau sont ignorés
    aiohttp = None


def b64(text):
    return base64.b64encode(text.encode()).decode()


def specs(device):
    return [(s.sub, s.type, s.name, s.unit, s.device_class) for s in importer.map_device(device)]


SELECTEUR = {"idx": "443", "Name": "test switchlight", "Type": "Light/Switch", "SubType": "Selector Switch",
             "SwitchType": "Selector", "LevelNames": b64("Off|Level1|Level2|Level3"),
             "LevelInt": 20, "Status": "Set Level: 20 %", "Data": "Set Level: 20 %"}
ONOFF = {"idx": "123", "Name": "Capteur principal", "Type": "Light/Switch", "SubType": "Switch",
         "SwitchType": "On/Off", "Status": "On", "Data": "On"}


# Jeux de données au format de l'API Domoticz 2026.4 ; adresses, noms et textes fictifs
# (plage d'adresses réservée à la documentation : 192.0.2.x).
_IR_CODES = [
    "0xE0E040BF",
    "0xE0E048B7",
    "0xE0E008F7",
    "0xE0E0E01F",
    "0xE0E0D02F",
    "0xE0E0F00F",
    "0xE0E08877",
    "0xE0E020DF",
    "0xE0E0A05F",
    "0xE0E0609F",
    "0xE0E010EF",
    "0xE0E0906F",
    "0xE0E050AF",
    "0xE0E030CF",
    "0xE0E0B04F",
    "0xE0E0708F",
]
TELECOMMANDE = {
    "idx": "85", "Name": "T\u00e9l\u00e9commande TV", "Type": "Light/Switch", "SubType": "Selector Switch",
    "SwitchType": "Selector", "Description": "", "HardwareTypeVal": 15, "Level": 30, "LevelInt": 30,
    "Status": "Set Level: 30 %", "StrParam1": "", "StrParam2": "",
    "LevelNames": b64("OFF|ON/OFF|CH+|CH-|Vol+|Vol-|Mute|0|1|2|3|4|5|6|7|8|9"),
    "LevelActions": b64("|" + "|".join(f"http://192.0.2.32/control?cmd=IRSEND,SAMSUNG,{code},32" for code in _IR_CODES)),
}
RELAIS = {
    "idx": "159", "Name": "Relais tableau \u00e9lectrique", "Type": "Light/Switch", "SubType": "Switch",
    "SwitchType": "On/Off", "HardwareTypeVal": 15, "Status": "Off", "Level": 0, "LevelInt": 0,
    "Description": "IP : 192.0.2.40\nMAC : 00:11:22:33:44:55\nRelais dans le tableau \u00e9lectrique\ncoupe l'\u00e9clairage de la cuisine\ncoupe la sonnette",
    "StrParam1": b64("http://192.0.2.40/cm?cmnd=Power%20On"),
    "StrParam2": b64("http://192.0.2.40/cm?cmnd=Power1%20Off"),
}


class TestAssociation(unittest.TestCase):
    def test_selecteur(self):
        result = importer.map_device(SELECTEUR)
        self.assertEqual(len(result), 1)
        spec = result[0]
        self.assertEqual((spec.idx, spec.sub, spec.type, spec.value), (443, 1, "select", 20))
        self.assertEqual(spec.levels, ["Off", "Level1", "Level2", "Level3"])

    def test_selecteur_niveaux_illisibles_repli_number(self):
        bad = dict(SELECTEUR, LevelNames=b64("Off"))
        self.assertEqual(specs(bad), [(1, "number", "test switchlight", None, None)])

    def test_interrupteur(self):
        spec = importer.map_device(ONOFF)[0]
        self.assertEqual((spec.sub, spec.type, spec.value), (0, "switch", 1))
        self.assertEqual(importer.map_device(dict(ONOFF, Status="Off"))[0].value, 0)

    def test_variateur(self):
        dimmer = {"idx": "20", "Name": "Lampe", "Type": "Light/Switch", "SwitchType": "Dimmer",
                  "Status": "Set Level: 50 %", "LevelInt": 50}
        self.assertEqual(specs(dimmer), [(0, "switch", "Lampe", None, None), (1, "number", "Lampe niveau", None, None)])
        self.assertEqual([s.value for s in importer.map_device(dimmer)], [1, 50])

    def test_detecteur_lecture_seule(self):
        motion = {"idx": "9", "Name": "Couloir", "Type": "Light/Switch", "SwitchType": "Motion Sensor", "Status": "Off"}
        self.assertEqual(specs(motion), [(0, "binary_sensor", "Couloir", None, "motion")])

    def test_temperature_humidite(self):
        # mêmes indices que la découverte MQTT : les valeurs de svalue commencent à l'indice 0
        dev = {"idx": "12", "Name": "Salon", "Type": "Temp + Humidity", "Data": "21.5 C, 45 %"}
        self.assertEqual(specs(dev), [
            (0, "sensor", "Salon température", "°C", "temperature"),
            (1, "sensor", "Salon humidité", "%", "humidity"),
            (2, "sensor", "Salon état humidité", None, None)])

    def test_temp_hum_baro_indices(self):
        dev = {"idx": "13", "Name": "Ext", "Type": "Temp + Humidity + Baro"}
        self.assertEqual([s[0] for s in specs(dev)], [0, 1, 2, 3, 4])
        self.assertEqual(specs(dev)[3][3:], ("hPa", "pressure"))

    def test_temp_simple_garde_le_nom(self):
        self.assertEqual(specs({"idx": "14", "Name": "Cave", "Type": "Temp"}), [(0, "sensor", "Cave", "°C", "temperature")])

    def test_capteur_une_valeur(self):
        dev = {"idx": "30", "Name": "Tension", "Type": "General", "SubType": "Voltage", "Data": "230.5 V"}
        self.assertEqual(specs(dev), [(0, "sensor", "Tension", "V", "voltage")])

    def test_texte_sans_unite(self):
        dev = {"idx": "31", "Name": "Message", "Type": "General", "SubType": "Text", "Data": "hello world"}
        self.assertEqual(specs(dev), [(0, "sensor", "Message", None, None)])

    def test_humidite_etat_puis_valeur(self):
        # Domoticz : svalue = état (indice 0), nvalue = humidité (indice 1, comme dans la découverte MQTT)
        dev = {"idx": "32", "Name": "Hum", "Type": "Humidity", "Data": "55 %"}
        self.assertEqual(specs(dev), [(0, "sensor", "Hum état", None, None), (1, "sensor", "Hum", "%", "humidity")])

    def test_alerte(self):
        # texte (svalue) à l'indice 0, niveau (nvalue) à l'indice 1
        dev = {"idx": "33", "Name": "Alarme", "Type": "General", "SubType": "Alert"}
        self.assertEqual([(s[0], s[2]) for s in specs(dev)], [(0, "Alarme"), (1, "Alarme niveau")])

    def test_dispositif_invalide(self):
        self.assertEqual(importer.map_device({"Name": "sans idx"}), [])
        self.assertEqual(importer.map_device({"idx": "0", "Name": "x"}), [])

    def test_nom_de_l_appareil_repris_de_domoticz(self):
        dev = {"idx": "48", "Name": "Bandeau Cuisine Blanc", "Type": "Light/Switch", "SwitchType": "Dimmer", "Status": "Off", "LevelInt": 0}
        self.assertEqual({s.device_name for s in importer.map_device(dev)}, {"Bandeau Cuisine Blanc"})
        self.assertEqual({s.device_name for s in importer.map_device(dict(dev, Name=""))}, {None})

    # --- extraits réels d'un Domoticz 2026.4 : sélecteur à 17 niveaux et relais avec actions On/Off ---
    def test_selecteur_17_niveaux_avec_actions(self):
        result = importer.map_device(TELECOMMANDE)
        self.assertEqual(len(result), 1)
        spec = result[0]
        self.assertEqual((spec.idx, spec.sub, spec.type, spec.value), (85, 1, "select", 30))
        self.assertEqual(len(spec.levels), 17)  # pas de limite à 11 niveaux
        self.assertEqual((spec.levels[0], spec.levels[3], spec.levels[16]), ("OFF", "CH-", "9"))
        levels = spec.actions["levels"]
        self.assertEqual(len(levels), 17)
        self.assertEqual(levels[0], "")  # niveau OFF : aucune action
        self.assertEqual(levels[1], "http://192.0.2.32/control?cmd=IRSEND,SAMSUNG,0xE0E040BF,32")
        self.assertEqual(levels[16], "http://192.0.2.32/control?cmd=IRSEND,SAMSUNG,0xE0E0708F,32")
        self.assertEqual(sum(1 for url in levels if url), 16)
        self.assertEqual(spec.skipped_actions, 0)
        self.assertFalse(spec.publish_out)  # matériel Dummy : seule l'action agit
        self.assertEqual(spec.device_name, "Télécommande TV")
        self.assertIsNone(spec.description)

    def test_relais_actions_on_off_et_description(self):
        spec = importer.map_device(RELAIS)[0]
        self.assertEqual((spec.idx, spec.sub, spec.type, spec.value), (159, 0, "switch", 0))
        self.assertEqual(spec.actions, {"on": "http://192.0.2.40/cm?cmnd=Power%20On",
                                        "off": "http://192.0.2.40/cm?cmnd=Power1%20Off"})
        self.assertEqual(spec.description.splitlines()[1], "MAC : 00:11:22:33:44:55")
        self.assertEqual(len(spec.description.splitlines()), 5)
        self.assertFalse(spec.publish_out)

    def test_description_reprise_pour_tous_les_capteurs(self):
        dev = {"idx": "12", "Name": "Salon", "Type": "Temp + Humidity", "Description": "Capteur du salon\nIP : 192.0.2.50"}
        self.assertEqual({s.description for s in importer.map_device(dev)}, {"Capteur du salon\nIP : 192.0.2.50"})

    def test_action_script_non_reprise(self):
        dev = dict(RELAIS, StrParam1=b64("script:///opt/domoticz/on.sh"))
        spec = importer.map_device(dev)[0]
        self.assertEqual(spec.skipped_actions, 1)
        self.assertEqual(spec.actions, {"off": "http://192.0.2.40/cm?cmnd=Power1%20Off"})

    def test_materiel_reel_garde_la_publication(self):
        dev = dict(RELAIS, HardwareTypeVal=21)
        self.assertTrue(importer.map_device(dev)[0].publish_out)
        sans_action = dict(RELAIS, StrParam1="", StrParam2="")
        self.assertTrue(importer.map_device(dict(sans_action, HardwareTypeVal=15))[0].publish_out)

    def test_libelle(self):
        self.assertEqual(importer.device_label(SELECTEUR), "IDX 443 · test switchlight (Light/Switch / Selector Switch)")


@unittest.skipIf(aiohttp is None, "aiohttp indisponible")
class TestClientHttp(unittest.IsolatedAsyncioTestCase):
    async def _serve(self, mode):
        """Faux Domoticz : mode 'ok', 'recent' (seule l'API command répond), 'auth', 'html', 'vide'."""
        async def handler(request):
            q = request.query
            if mode == "auth" and request.headers.get("Authorization") != aiohttp.BasicAuth("u", "p").encode():
                return web.Response(status=401)
            if mode == "html":
                return web.Response(text="<html>login</html>", content_type="text/html")
            if mode == "vide":
                return web.json_response({"status": "OK"})
            if mode == "recent" and q.get("type") == "devices":
                return web.json_response({"status": "ERR"})
            return web.json_response({"status": "OK", "result": [ONOFF, SELECTEUR]})
        app = web.Application(); app.router.add_get("/json.htm", handler)
        server = TestServer(app); await server.start_server()
        self.addAsyncCleanup(server.close)
        return f"127.0.0.1:{server.port}"   # sans schéma : testé aussi

    async def test_ok_et_url_sans_schema(self):
        url = await self._serve("ok")
        async with aiohttp.ClientSession() as session:
            devices = await api.async_fetch_devices(session, url + "/")
        self.assertEqual([d["idx"] for d in devices], ["123", "443"])

    async def test_api_recente_en_repli(self):
        url = await self._serve("recent")
        async with aiohttp.ClientSession() as session:
            self.assertEqual(len(await api.async_fetch_devices(session, url)), 2)

    async def test_authentification(self):
        url = await self._serve("auth")
        async with aiohttp.ClientSession() as session:
            with self.assertRaises(api.DomoticzAuthError):
                await api.async_fetch_devices(session, url)
            self.assertEqual(len(await api.async_fetch_devices(session, url, "u", "p")), 2)

    async def test_reponse_html(self):
        url = await self._serve("html")
        async with aiohttp.ClientSession() as session:
            with self.assertRaises(api.DomoticzResponseError):
                await api.async_fetch_devices(session, url)

    async def test_liste_vide(self):
        url = await self._serve("vide")
        async with aiohttp.ClientSession() as session:
            self.assertEqual(await api.async_fetch_devices(session, url), [])

    async def test_injoignable(self):
        async with aiohttp.ClientSession() as session:
            with self.assertRaises(api.DomoticzConnectionError):
                await api.async_fetch_devices(session, "http://127.0.0.1:1")


if __name__ == "__main__":
    unittest.main()
