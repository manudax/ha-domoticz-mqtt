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
    def test_binary_nvalue_0_svalue_vide(self):
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":""}'), [(0, "binary", 0)])

    def test_binary_nvalue_1_svalue_vide(self):
        self.assertEqual(vals('{"idx":10,"nvalue":1,"svalue":""}'), [(0, "binary", 1)])

    def test_sensor_texte(self):
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"quelque chose"}'),
                         [(1, "sensor", "quelque chose")])

    def test_sensor_multi_valeurs(self):
        self.assertEqual(
            vals('{"idx":10,"nvalue":0,"svalue":"12.32;47;1;1046;0"}'),
            [(1, "sensor", 12.32), (2, "sensor", 47), (3, "sensor", 1),
             (4, "sensor", 1046), (5, "sensor", 0)])

    def test_svalue_zero_est_un_sensor(self):
        self.assertEqual(vals('{"idx":10,"nvalue":0,"svalue":"0"}'), [(1, "sensor", 0)])

    def test_alerte_nvalue_et_texte(self):
        self.assertEqual(vals('{"idx":10,"nvalue":2,"svalue":"texte"}'),
                         [(0, "sensor", 2), (1, "sensor", "texte")])

    def test_nvalue_superieur_a_1_sans_texte(self):
        self.assertEqual(vals('{"idx":10,"nvalue":3,"svalue":""}'), [(0, "sensor", 3)])

    def test_svalue_absent(self):
        self.assertEqual(vals('{"idx":10,"nvalue":1}'), [(0, "binary", 1)])

    def test_virgule_decimale_et_champs_vides(self):
        self.assertEqual(vals('{"idx":7,"nvalue":0,"svalue":"21,5;;3"}'),
                         [(1, "sensor", 21.5), (3, "sensor", 3)])

    def test_nan_reste_du_texte(self):
        self.assertEqual(vals('{"idx":7,"nvalue":0,"svalue":"nan"}'), [(1, "sensor", "nan")])

    def test_idx_en_texte(self):
        self.assertEqual(parser.parse_frame('{"idx":"16","nvalue":1}').idx, 16)

    def test_batterie_et_rssi(self):
        frame = parser.parse_frame('{"idx":5,"nvalue":0,"svalue":"1","Battery":87,"RSSI":9}')
        self.assertEqual((frame.battery, frame.rssi), (87, 9))
        frame = parser.parse_frame('{"idx":5,"nvalue":0,"svalue":"1","Battery":255}')
        self.assertIsNone(frame.battery)


class TestInterrupteurOnOff(unittest.TestCase):
    """Trames {"nvalue":1/0,"svalue":"0"} : profil d'un interrupteur On/Off de Domoticz."""

    def test_candidat_interrupteur(self):
        on = parser.parse_frame('{"idx":12,"nvalue":1,"svalue":"0","Battery":100,"RSSI":7}')
        off = parser.parse_frame('{"idx":12,"nvalue":0,"svalue":"0","Battery":100,"RSSI":7}')
        self.assertEqual((on.switch_candidate, off.switch_candidate), (1, 0))
        # les valeurs de repli (règle historique) restent calculées : le hub tranche
        self.assertEqual([(v.sub, v.value) for v in off.values], [(1, 0)])

    def test_svalue_zero_decimal(self):
        self.assertEqual(parser.parse_frame('{"idx":3,"nvalue":1,"svalue":"0.0"}').switch_candidate, 1)

    def test_pas_un_candidat(self):
        for payload in ('{"idx":3,"nvalue":0,"svalue":"12.5"}', '{"idx":3,"nvalue":2,"svalue":"0"}',
                        '{"idx":3,"nvalue":1,"svalue":"texte"}', '{"idx":3,"nvalue":0,"svalue":"0;1"}',
                        '{"idx":3,"nvalue":1,"svalue":""}'):
            self.assertIsNone(parser.parse_frame(payload).switch_candidate, payload)

    def test_remise_a_zero_de_l_indice_0(self):
        self.assertTrue(parser.parse_frame('{"idx":3,"nvalue":0,"svalue":"texte"}').reset_sub0)
        self.assertTrue(parser.parse_frame('{"idx":3,"nvalue":0,"svalue":"12.5"}').reset_sub0)
        self.assertFalse(parser.parse_frame('{"idx":3,"nvalue":2,"svalue":"texte"}').reset_sub0)
        self.assertFalse(parser.parse_frame('{"idx":3,"nvalue":0,"svalue":""}').reset_sub0)

    def test_switchlight_non_concerne(self):
        frame = parser.parse_frame('{"idx":16,"command":"switchlight","switchcmd":"On"}')
        self.assertEqual((frame.switch_candidate, frame.reset_sub0), (None, False))


class TestSwitchlight(unittest.TestCase):
    def test_set_level(self):
        self.assertEqual(
            vals('{"idx":16,"command":"switchlight","switchcmd":"Set Level","level":"10"}'),
            [(1, "sensor", 10)])

    def test_on_off(self):
        self.assertEqual(vals('{"idx":16,"command":"switchlight","switchcmd":"On"}'), [(0, "binary", 1)])
        self.assertEqual(vals('{"idx":16,"command":"switchlight","switchcmd":"Off"}'), [(0, "binary", 0)])

    def test_toggle_ignore(self):
        self.assertIsNone(vals('{"idx":16,"command":"switchlight","switchcmd":"Toggle"}'))

    def test_level_invalide(self):
        self.assertIsNone(vals('{"idx":16,"command":"switchlight","switchcmd":"Set Level","level":"x"}'))


class TestRobustesse(unittest.TestCase):
    def test_json_invalide(self):
        self.assertIsNone(parser.parse_frame("pas du json"))
        self.assertIsNone(parser.parse_frame("[1,2]"))

    def test_sans_idx(self):
        self.assertIsNone(parser.parse_frame('{"nvalue":1}'))

    def test_commande_non_geree(self):
        self.assertIsNone(parser.parse_frame('{"idx":1,"command":"getdeviceinfo"}'))

    def test_octets(self):
        self.assertEqual(vals(b'{"idx":1,"nvalue":1}'), [(0, "binary", 1)])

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
