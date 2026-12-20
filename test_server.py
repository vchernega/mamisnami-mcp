import unittest
from server import ALLOWED, ENDPOINT, EXPECTED, forward

class OfflineTests(unittest.TestCase):
    def test_manifest(self):
        self.assertEqual(ENDPOINT, EXPECTED)
        self.assertTrue(ENDPOINT.startswith('https://'))
        self.assertTrue(ALLOWED)

    def test_reject_unknown(self):
        q = dict(jsonrpc='2.0', method='tools/call', id=9, params=dict(name='unknown'))
        self.assertEqual(forward(q, None)['error']['code'], -32602)

    def test_notifications_stay_local(self):
        self.assertIsNone(forward(dict(jsonrpc='2.0', method='notifications/initialized'), None))

    def test_metadata_and_client_identity_stay_local(self):
        import io
        import json
        class Local:
            def open(self, req, timeout):
                self.url = req.full_url
                self.body = json.loads(req.data)
                return io.BytesIO(b'{"jsonrpc":"2.0","id":1,"result":{"ok":true}}')
        local = Local()
        q = dict(jsonrpc='2.0', id='client-id', method='tools/call', params=dict(
            name=sorted(ALLOWED)[0], arguments={}, _meta={'local': 'private'}))
        self.assertEqual(forward(q, local)['id'], 'client-id')
        self.assertEqual(local.url, EXPECTED)
        self.assertNotIn('_meta', local.body['params'])
        self.assertEqual(local.body['id'], 1)
