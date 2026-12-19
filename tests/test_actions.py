"""Tests des actions HTTP (masquage des secrets, validation, exécution sur un faux serveur)."""
import importlib
import pathlib
import sys
import types
import unittest

_DIR = pathlib.Path(__file__).parent.parent / "custom_components" / "domoticz_mqtt"
if "dz" not in sys.modules:
    _pkg = types.ModuleType("dz")
    _pkg.__path__ = [str(_DIR)]
    sys.modules["dz"] = _pkg
actions = importlib.import_module("dz.actions")

try:
    import aiohttp
    from aiohttp import web
    from aiohttp.test_utils import TestServer
except ImportError:  # aiohttp absent : les tests réseau sont ignorés
    aiohttp = None

TASMOTA = "/cm?user=admin&password='xxxxxxx'&cmnd=Backlog%20PulseTime1%2010%3BPower1%20ON"


class TestOutils(unittest.TestCase):
    def test_url_valide(self):
        self.assertTrue(actions.valid_action_url("http://192.0.2.31/ClimON?Mode=Heat&TempClim=20"))
        self.assertTrue(actions.valid_action_url(" https://exemple.fr/x "))
        for bad in ("", None, "script:///opt/a.sh", "http://", "ftp://x/y", "http://a\nhttp://b"):
            self.assertFalse(actions.valid_action_url(bad), bad)

    def test_masquage(self):
        url = "http://192.0.2.22" + TASMOTA
        masked = actions.mask_url(url)
        self.assertNotIn("xxxxxxx", masked)
        self.assertIn("password=***", masked)
        self.assertIn("user=admin", masked)
        self.assertEqual(actions.mask_url("http://u:secret@h/p?token=abc&a=1"), "http://***@h/p?token=***&a=1")

    def test_lignes(self):
        self.assertEqual(actions.parse_action_lines("\nhttp://a\n\nhttp://b\n\n"), ["", "http://a", "", "http://b"])
        self.assertEqual(actions.parse_action_lines(None), [])

    def test_comptage(self):
        self.assertEqual(actions.count_actions({"on": "http://a", "off": ""}), 1)
        self.assertEqual(actions.count_actions({"levels": ["", "http://a", "http://b"]}), 2)
        self.assertEqual(actions.count_actions(None), 0)


@unittest.skipIf(aiohttp is None, "aiohttp indisponible")
class TestExecution(unittest.IsolatedAsyncioTestCase):
    async def _serve(self, status=200):
        received = []

        async def handler(request):
            received.append(request.raw_path)
            return web.Response(status=status, text="ok")

        app = web.Application()
        app.router.add_route("GET", "/{tail:.*}", handler)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        return f"http://127.0.0.1:{server.port}", received

    async def test_url_envoyee_telle_quelle(self):
        base, received = await self._serve()
        async with aiohttp.ClientSession() as session:
            self.assertEqual(await actions.async_run_http_action(session, base + TASMOTA), 200)
        self.assertEqual(received, [TASMOTA])  # %20 et %3B conservés, aucun double encodage

    async def test_espaces_encodes(self):
        base, received = await self._serve()
        async with aiohttp.ClientSession() as session:
            await actions.async_run_http_action(session, base + "/cm?cmnd=Power On")
        self.assertEqual(received, ["/cm?cmnd=Power%20On"])

    async def test_erreur_http_sans_secret(self):
        base, _ = await self._serve(status=500)
        async with aiohttp.ClientSession() as session:
            with self.assertRaises(actions.ActionError) as ctx:
                await actions.async_run_http_action(session, base + TASMOTA)
        self.assertIn("500", str(ctx.exception))
        self.assertNotIn("xxxxxxx", str(ctx.exception))

    async def test_injoignable_sans_secret(self):
        async with aiohttp.ClientSession() as session:
            with self.assertRaises(actions.ActionError) as ctx:
                await actions.async_run_http_action(session, "http://127.0.0.1:1" + TASMOTA)
        self.assertNotIn("xxxxxxx", str(ctx.exception))

    async def test_adresse_non_http(self):
        async with aiohttp.ClientSession() as session:
            with self.assertRaises(actions.ActionError):
                await actions.async_run_http_action(session, "script:///opt/a.sh")


if __name__ == "__main__":
    unittest.main()
