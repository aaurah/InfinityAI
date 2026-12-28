"""Simple AMOLED theme: true black, one-row composer, every button wired."""
import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
def read(p): return (ROOT / p).read_text()

class SimpleTheme(unittest.TestCase):
    def test_amoled_and_no_clutter(self):
        html, css = read('index.html'), read('account.css')
        self.assertIn('--bg:#000', css); self.assertIn('background:#000', css)
        self.assertIn('content="#000000"', html)
        for gone in ['ambient', 'heroCard__chips', 'onboarding', 'imageGen',
                     'Web search: off by default', 'No hourly message quota']:
            self.assertNotIn(gone, html, gone)
        for gone in ['preserve-3d', 'backdrop-filter', 'pantherFloat', 'box-shadow']:
            self.assertNotIn(gone, css, gone)
    def test_one_row_composer(self):
        html = read('index.html')
        row = html[html.index('class="composerRow"'):html.index('</form>')]
        for i in ['attach', 'toolsBtn', 'message', 'voice', 'stop']:
            self.assertIn(f'id="{i}"', row, i)
        self.assertIn('type="submit"', row)
        self.assertIn('placeholder="Ask Anything"', row)
        menu = html[html.index('id="toolsMenu"'):html.index('class="composer"')]
        for i in ['promptBtn', 'webToggle', 'mode', 'continuous']:
            self.assertIn(f'id="{i}"', menu, i)
    def test_every_button_wired(self):
        html = read('index.html')
        js = ''.join(read(f) for f in ['account.js',
            'termux-live/orahai-accounts/auth.js',
            'termux-live/orahai-accounts/connect.js',
            'termux-live/orahai-accounts/settings.js'])
        for m in re.finditer(r'<button[^>]*>', html):
            tag = m.group(0)
            self.assertNotIn('disabled', tag, tag)
            bid = re.search(r'id="([^"]+)"', tag)
            wired = (bid and bid.group(1) in js) or 'type="submit"' in tag \
                or 'data-prompt' in tag or 'data-settings-tab' in tag \
                or 'data-setting-action' in tag
            self.assertTrue(wired, tag)
    def test_send_and_actions_visible(self):
        js, css = read('account.js'), read('account.css')
        self.assertIn("$('send').onsubmit", js)
        self.assertIn('.actions button svg{width:16px;height:16px', css)
        self.assertIn("on('toolsBtn'", js) if False else self.assertIn("$('toolsBtn')", js)
    def test_copies_and_cache(self):
        for f in ['index.html', 'account.js', 'account.css', 'sw.js']:
            self.assertEqual(read(f), read('termux-live/orahai-accounts/' + f), f)
        self.assertIn('composer20261229', read('index.html'))
        self.assertIn('v13-composer', read('sw.js'))

if __name__ == '__main__':
    unittest.main()
