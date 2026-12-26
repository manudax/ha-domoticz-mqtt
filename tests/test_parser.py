"""Tests de l'analyseur de trames (sans Home Assistant) : python -m unittest discover tests"""
import importlib.util
import pathlib
import unittest

# Chargement direct du fichier pour éviter d'importer le paquet (qui dépend de Home Assistant)
_PATH = pathlib.Path(__file__).parent.parent / "custom_components" / "domoticz_mqtt" / "parser.py"
_SPEC = importlib.util.spec_from_file_location("parser_under_test", _PATH)
parser = importlib.util.module_from_spec(_SPEC)
import sys
sys.modules["parser_under_test"] = parser  # nécessaire aux dataclasses
_SPEC.loader.exec_module(parser)


def vals(payload):
    """Liste (indice, nature, valeur) pour comparer simplement."""
    frame = parser.parse_frame(payload)
    return None if frame is None else [(v.sub, v.kind, v.value) for v in frame.values]


class TestUdevice(unittest.TestCase):
    """Découverte MQTT (V0.1.14) : tout en capteur, svalue à partir de l'indice 0, sans changement d'indice."""

    def test_nvalue_0_ou_1_svalue_vide(self):
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":""}'), [(0, "sensor", 0)])
        self.assertEqual(vals('{"idx":10,"nvalue":1,"svalue":""}'), [(0, "sensor", 1)])

    def test_svalue_absent(self):
        self.assertEqual(vals('{"idx":10,"nvalue":1}'), [(0, "sensor", 1)])

    def test_nvalue_2_ou_plus_svalue_vide(self):
        self.assertEqual(vals('{"idx":10,"nvalue":2,"svalue":""}'), [(0, "sensor", 2)])
        self.assertEqual(vals('{"idx":10,"nvalue":3,"svalue":""}'), [(0, "sensor", 3)])

    def test_nvalue_0_ou_1_svalue_zero(self):
        # interrupteur On/Off de Domoticz : svalue « 0 » sert de remplissage, l'état est nvalue
        self.assertEqual(vals('{"idx":12,"nvalue":0,"svalue":"0","Battery":100,"RSSI":7}'), [(0, "sensor", 0)])
        self.assertEqual(vals('{"idx":12,"nvalue":1,"svalue":"0","Battery":100,"RSSI":7}'), [(0, "sensor", 1)])
        self.assertEqual(vals('{"idx":12,"nvalue":1,"svalue":"0.0"}'), [(0, "sensor", 1)])

    def test_une_mesure(self):
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"5.5"}'), [(0, "sensor", 5.5)])

    def test_mesure_0_puis_mesure_meme_indice(self):
        # un capteur découvert à 0 puis à 24.6 reste dans le même indice : plus de bascule _0 / _1
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"0"}'), [(0, "sensor", 0)])
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"24.6"}'), [(0, "sensor", 24.6)])

    def test_multi_valeurs(self):
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"5.5;17.2;25"}'),
                         [(0, "sensor", 5.5), (1, "sensor", 17.2), (2, "sensor", 25)])
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"12.32;47;1;1046;0"}'),
                         [(0, "sensor", 12.32), (1, "sensor", 47), (2, "sensor", 1), (3, "sensor", 1046), (4, "sensor", 0)])

    def test_texte(self):
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"quelque chose"}'), [(0, "sensor", "quelque chose")])

    def test_virgule_decimale_et_champs_vides(self):
        self.assertEqual(vals('{"idx":7,"nvalue":0,"svalue":"21,5;;3"}'), [(0, "sensor", 21.5), (2, "sensor", 3)])

    def test_nan_reste_du_texte(self):
        self.assertEqual(vals('{"idx":7,"nvalue":0,"svalue":"nan"}'), [(0, "sensor", "nan")])

    def test_alerte_texte_puis_niveau(self):
        # nvalue non nul va dans l'indice qui suit les valeurs de svalue : indices stables d'une trame à l'autre
        self.assertEqual(vals('{"idx":10,"nvalue":2,"svalue":"texte"}'), [(0, "sensor", "texte"), (1, "sensor", 2)])
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"texte"}'), [(0, "sensor", "texte")])

    def test_humidite_de_domoticz(self):
        self.assertEqual(vals('{"idx":9,"nvalue":45,"svalue":"1"}'), [(0, "sensor", 1), (1, "sensor", 45)])
        self.assertEqual(vals('{"idx":9,"nvalue":45,"svalue":"0"}'), [(0, "sensor", 0), (1, "sensor", 45)])

    def test_variateur_niveau_puis_etat(self):
        self.assertEqual(vals('{"idx":9,"nvalue":1,"svalue":"50"}'), [(0, "sensor", 50), (1, "sensor", 1)])

    def test_remise_a_zero_de_nvalue(self):
        # nvalue 0 avec des valeurs : l'entité qui porte nvalue (indice suivant) repasse à 0 si elle existe
        self.assertEqual(parser.parse_frame('{"idx":3,"nvalue":0,"svalue":"5.5"}').reset_sub, 1)
        self.assertEqual(parser.parse_frame('{"idx":3,"nvalue":0,"svalue":"5.5;17.2;25"}').reset_sub, 3)
        self.assertEqual(parser.parse_frame('{"idx":3,"nvalue":0,"svalue":"texte"}').reset_sub, 1)
        for payload in ('{"idx":3,"nvalue":2,"svalue":"texte"}', '{"idx":3,"nvalue":0,"svalue":""}',
                        '{"idx":3,"nvalue":0,"svalue":"0"}', '{"idx":3,"nvalue":1,"svalue":"0"}'):
            self.assertIsNone(parser.parse_frame(payload).reset_sub, payload)

    def test_idx_en_texte(self):
        self.assertEqual(parser.parse_frame('{"idx":"16","nvalue":1}').idx, 16)

    def test_batterie_et_rssi(self):
        frame = parser.parse_frame('{"idx":5,"nvalue":0,"svalue":"1","Battery":87,"RSSI":9}')
        self.assertEqual((frame.battery, frame.rssi), (87, 9))
        frame = parser.parse_frame('{"idx":5,"nvalue":0,"svalue":"1","Battery":255}')
        self.assertIsNone(frame.battery)


class TestSwitchlight(unittest.TestCase):
    def test_set_level(self):
        self.assertEqual(
            vals('{"idx":16,"command":"switchlight","switchcmd":"Set Level","level":"10"}'), [(1, "sensor", 10)])
        self.assertEqual(
            vals('{"idx":16,"command":"switchlight","switchcmd":"Set Level","level":50}'), [(1, "sensor", 50)])

    def test_on_off(self):
        self.assertEqual(vals('{"idx":16,"command":"switchlight","switchcmd":"On"}'), [(0, "binary", 1)])
        self.assertEqual(vals('{"idx":16,"command":"switchlight","switchcmd":"Off"}'), [(0, "binary", 0)])

    def test_toggle(self):
        frame = parser.parse_frame('{"idx":16,"command":"switchlight","switchcmd":"Toggle"}')
        self.assertTrue(frame.toggle)
        self.assertEqual(frame.values, [])

    def test_stop_ignore(self):
        self.assertIsNone(parser.parse_frame('{"idx":16,"command":"switchlight","switchcmd":"Stop"}'))

    def test_level_invalide(self):
        self.assertIsNone(vals('{"idx":16,"command":"switchlight","switchcmd":"Set Level","level":"x"}'))


class TestCouleur(unittest.TestCase):
    """Trames setcolbrightnessvalue : luminosité en indice 1, couleur (texte) en indice 2."""

    def test_hex_et_luminosite(self):
        self.assertEqual(vals('{"command":"setcolbrightnessvalue","idx":12,"hex":"ff0000","brightness":50,"iswhite":false}'),
                         [(1, "sensor", 50), (2, "sensor", "#FF0000")])

    def test_couleur_rgb(self):
        self.assertEqual(vals('{"command":"setcolbrightnessvalue","idx":12,"color":{"m":3,"t":0,"r":0,"g":0,"b":50},"brightness":100}'),
                         [(1, "sensor", 100), (2, "sensor", "#000032")])

    def test_teinte(self):
        self.assertEqual(vals('{"command":"setcolbrightnessvalue","idx":12,"hue":274,"brightness":10}'),
                         [(1, "sensor", 10), (2, "sensor", "hue 274")])

    def test_luminosite_seule(self):
        self.assertEqual(vals('{"command":"setcolbrightnessvalue","idx":12,"brightness":"30"}'), [(1, "sensor", 30)])

    def test_sans_donnee(self):
        self.assertIsNone(vals('{"command":"setcolbrightnessvalue","idx":12}'))


class TestCommandesSansEntite(unittest.TestCase):
    """Scènes, variables, événements, notifications, journal : transmis comme événement Home Assistant."""

    def test_switchscene(self):
        self.assertEqual(parser.parse_command('{"command":"switchscene","idx":24,"switchcmd":"On"}'),
                         {"command": "switchscene", "idx": 24, "switchcmd": "On"})
        self.assertIsNone(parser.parse_frame('{"command":"switchscene","idx":24,"switchcmd":"On"}'))

    def test_setuservariable(self):
        self.assertEqual(parser.parse_command('{"command":"setuservariable","idx":3,"value":"12.5"}'),
                         {"command": "setuservariable", "idx": 3, "value": "12.5"})

    def test_customevent_notification_journal(self):
        self.assertEqual(parser.parse_command('{"command":"customevent","event":"MYEVENT","data":"x"}'),
                         {"command": "customevent", "event": "MYEVENT", "data": "x"})
        self.assertEqual(parser.parse_command('{"command":"addlogmessage","message":"hello","level":1}'),
                         {"command": "addlogmessage", "message": "hello"})
        note = parser.parse_command('{"command":"sendnotification","subject":"Alarme","body":"Porte ouverte","priority":1}')
        self.assertEqual((note["subject"], note["body"], note["priority"]), ("Alarme", "Porte ouverte", 1))

    def test_champs_non_scalaires_ecartes(self):
        data = parser.parse_command('{"command":"customevent","event":"E","data":{"a":1}}')
        self.assertEqual(data, {"command": "customevent", "event": "E"})

    def test_autres_commandes_ignorees(self):
        for payload in ('{"command":"getdeviceinfo","idx":1}', '{"command":"getsceneinfo","idx":1}',
                        '{"idx":1,"nvalue":1}', "pas du json"):
            self.assertIsNone(parser.parse_command(payload), payload)


class TestRobustesse(unittest.TestCase):
    def test_json_invalide(self):
        self.assertIsNone(parser.parse_frame("pas du json"))
        self.assertIsNone(parser.parse_frame("[1,2]"))

    def test_sans_idx(self):
        self.assertIsNone(parser.parse_frame('{"nvalue":1}'))

    def test_commande_non_geree(self):
        self.assertIsNone(parser.parse_frame('{"idx":1,"command":"getdeviceinfo"}'))

    def test_octets(self):
        self.assertEqual(vals(b'{"idx":1,"nvalue":1}'), [(0, "sensor", 1)])

    def test_noms_et_cles(self):
        self.assertEqual(parser.default_name(10, 2), "IDX_10_2")
        self.assertEqual(parser.make_key(10, 2), "10_2")


class TestTramesDeCommande(unittest.TestCase):
    def test_switch(self):
        self.assertEqual(parser.build_switch_frame(106, True), {"idx": 106, "nvalue": 1})
        self.assertEqual(parser.build_switch_frame(106, False), {"idx": 106, "nvalue": 0})

    def test_niveau(self):
        self.assertEqual(parser.build_level_frame(435, 20), {"idx": 435, "nvalue": 2, "svalue1": "20"})
        self.assertEqual(parser.build_level_frame(435, 0), {"idx": 435, "nvalue": 0, "svalue1": "0"})


class TestNiveauxSelecteur(unittest.TestCase):
    def test_parse_levels_valide(self):
        self.assertEqual(parser.parse_levels("Off|Level1| Level2 |Level3"), ["Off", "Level1", "Level2", "Level3"])

    def test_parse_levels_invalide(self):
        for bad in (None, "", "Off", "Off||Niv", "A|A", "|".join(f"n{i}" for i in range(101))):
            self.assertIsNone(parser.parse_levels(bad), bad)

    def test_parse_levels_plus_de_11_niveaux(self):
        """Domoticz n'impose pas de nombre fixe de niveaux (ex. une télécommande à 17 niveaux)."""
        names = [f"n{i}" for i in range(17)]
        self.assertEqual(parser.parse_levels("|".join(names)), names)
        self.assertEqual(parser.level_to_option(names, 160), "n16")
        self.assertEqual(parser.option_to_level(names, "n16"), 160)

    def test_niveau_vers_option(self):
        levels = ["Off", "Level1", "Level2", "Level3"]
        self.assertEqual(parser.level_to_option(levels, 0), "Off")
        self.assertEqual(parser.level_to_option(levels, 20), "Level2")
        self.assertEqual(parser.level_to_option(levels, 20.0), "Level2")
        self.assertIsNone(parser.level_to_option(levels, 25))   # pas multiple de 10
        self.assertIsNone(parser.level_to_option(levels, 40))   # hors liste
        self.assertIsNone(parser.level_to_option(levels, None))

    def test_option_vers_niveau(self):
        self.assertEqual(parser.option_to_level(["Off", "Level1", "Level2"], "Level2"), 20)


if __name__ == "__main__":
    unittest.main()
