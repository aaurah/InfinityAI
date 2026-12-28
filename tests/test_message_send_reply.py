import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
class SendReply(unittest.TestCase):
    def test_no_unguarded_missing_ids(self):
        html = (ROOT/'index.html').read_text()
        ids = set(re.findall(r'id="([^"]+)"', html))
        js = (ROOT/'account.js').read_text()
        missing = sorted(set(m for m in re.findall(r"\$\('([^']+)'\)", js) if m not in ids))
        # Legacy model/online elements were removed in brand-new frontend;
        # every reference must be null-guarded or script dies before onsubmit.
        self.assertEqual(missing, ['imageGen', 'model', 'onboarding', 'online'])
        self.assertIn("const modelSelect=$('model');if(modelSelect)", js)
        self.assertIn("requestedModel=$('model')?.value||'auto'", js)
        self.assertIn("const connection=$('online');if(connection)", js)
        self.assertNotIn("$('model').replaceChildren", js)
        self.assertNotIn("$('model').value", js)
    def test_send_path_present(self):
        html = (ROOT/'index.html').read_text(); js = (ROOT/'account.js').read_text()
        self.assertIn('<form id="send"', html)
        self.assertIn('type="submit"', html)
        self.assertIn("$('send').onsubmit", js)
        self.assertIn("requestSubmit()", js)  # Enter-to-send
        self.assertIn("background-'+action", js)
        self.assertIn("Response interrupted", js)  # visible error + retry path
    def test_cache_bumped_and_copies_match(self):
        for a, b in [('account.js','termux-live/orahai-accounts/account.js'),
                     ('index.html','termux-live/orahai-accounts/index.html'),
                     ('sw.js','termux-live/orahai-accounts/sw.js')]:
            self.assertEqual((ROOT/a).read_bytes(), (ROOT/b).read_bytes(), a)
        self.assertIn('composer20261229', (ROOT/'index.html').read_text())
        self.assertIn('v13-composer', (ROOT/'sw.js').read_text())
if __name__ == '__main__':
    unittest.main()
