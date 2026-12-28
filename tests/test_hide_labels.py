"""Regression: raw model ids / device names must not reach guest UI/API.

Run: python3 tests/test_hide_labels.py
"""
import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
BAD = re.compile(r'iphone|qwen|android', re.I)
FRONTEND = [
 'account.js','growth.js','index.html','growth.html','sw.js',
 'termux-live/orahai-accounts/account.js','termux-live/orahai-accounts/auth.js',
 'termux-live/orahai-accounts/connect.js','termux-live/orahai-accounts/settings.js',
 'termux-live/orahai-accounts/growth.js','termux-live/orahai-accounts/index.html',
 'termux-live/orahai-accounts/admin.html','termux-live/orahai-accounts/admin.js',
 'termux-live/orahai-accounts/developer.html','termux-live/orahai-accounts/developer.js',
 'termux-live/orahai-accounts/sw.js',
 'termux-live/orahai-auto/pwa-v4/app.js','termux-live/orahai-auto/pwa-v4/studio.js',
 'termux-live/orahai-auto/pwa-v4/index.html',
]
class HideLabels(unittest.TestCase):
    def test_frontend_assets_clean(self):
        for rel in FRONTEND:
            text=(ROOT/rel).read_text(errors='ignore')
            self.assertIsNone(BAD.search(text), f'{rel} leaks device/model string')
    def test_cache_bust_and_sw_v9(self):
        for rel in ('index.html','termux-live/orahai-accounts/index.html'):
            self.assertIn('composer20261229',(ROOT/rel).read_text())
        for rel in ('sw.js','termux-live/orahai-accounts/sw.js'):
            self.assertIn('orahai-shell-v13-composer',(ROOT/rel).read_text())
        js=(ROOT/'account.js').read_text()
        self.assertIn("register('/sw.js?v=11')",js)
        self.assertIn('controllerchange',js)
    def test_server_branding(self):
        src=(ROOT/'termux-live/orahai-accounts/server.py').read_text()
        for leak in ("'iPhone generating'","'Android fallback generating'",
                     "'Incomplete iPhone response'","not configured for iPhone",
                     "'iphone_online':bool","'iphone_models':list"):
            self.assertNotIn(leak,src)
        for ok in ("'OrahAI generating'","branded_model(actual)",
                   "'online':bool","public_model_map","resolve_model"):
            self.assertIn(ok,src)
    def test_stored_history_and_status_render(self):
        js=(ROOT/'account.js').read_text()
        # stored history + fresh stream both go through brandedModel
        self.assertIn("brandedModel(model)",js)
        self.assertIn("status(p.online&&p.model_count?'OrahAI connected'",js)
        self.assertIn("publicLabel(z.phase)",js)
        # status text + tooltip/aria are sanitised even if a stale backend
        # or cached script supplies the old offline wording
        self.assertIn("const clean=publicLabel(t)",js)
        self.assertIn("el.title=clean",js)
        self.assertIn("model:brandedModel(rest.model)",js)
        for rel in ('termux-live/orahai-auto/pwa-v4/iphone_worker.py',
                    'termux-live/orahai-auto/pwa-v4/hybrid_router.py',
                    'termux-live/orahai-auto/pwa-v4/server.py'):
            text=(ROOT/rel).read_text()
            for leak in ('open the iPhone','iPhone unavailable','iPhone inference',
                         'iPhone worker','Android fallback','Android inference'):
                self.assertNotIn(leak,text,f'{rel} leaks {leak}')
if __name__=='__main__':
    unittest.main(verbosity=2)
