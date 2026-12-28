"""Brand-new frontend: old shell/settings deleted, core features preserved.
Run: python3 -m unittest tests.test_brandnew_frontend -v"""
import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
def read(p): return (ROOT / p).read_text()

class BrandNewFrontend(unittest.TestCase):
    def test_old_frontend_gone(self):
        html, css = read('index.html'), read('account.css')
        for old in ['panther-redesign', 'sideNav', 'sideSearch', 'sideTools', 'sidebottom',
                    'orah-chat-header', 'settings-sheet', 'settings-head', 'settings-scroll',
                    'mc-head', 'mc-kicker', 'topmodel', 'orah-orb', 'redesign20261229']:
            self.assertNotIn(old, html, old)
        for old in ['.topmodel', '.orb{', '.sidebottom', '#a4f2c5']:
            self.assertNotIn(old, css, old)
        self.assertIn('brand-new frontend', css)
        self.assertIn('brand-new Settings', read('termux-live/orahai-accounts/settings.css'))

    def test_new_shell_and_settings(self):
        html = read('index.html')
        for token in ['class="brandnew"', 'appShell', 'class="rail"', 'commandBar', 'class="dock"',
                      'settingsNav', 'settingsLayout', 'data-settings-tab="appearance"',
                      'data-settings-panel="data"', 'heroCard__chips', 'brandnew20261229']:
            self.assertIn(token, html, token)
        settings_js = read('termux-live/orahai-accounts/settings.js')
        for token in ['data-settings-tab', 'showTab', 'settingsSearch', 'data-setting-action']:
            self.assertIn(token, settings_js, token)
        # every settings tab has a matching panel
        tabs = re.findall(r'data-settings-tab="(\w+)"', html)
        panels = re.findall(r'data-settings-panel="(\w+)"', html)
        self.assertEqual(sorted(set(tabs)), sorted(set(panels)))

    def test_equal_fonts_and_3d(self):
        css = read('account.css')
        for token in ['--fs-body:var(--orah-chat-font,16px)', '--fs-caption', '--fs-title',
                      '--fs-h2', '--row-h:56px', '--ctl-h:48px', 'perspective:1100px',
                      'preserve-3d', 'pantherFloat', 'cyanPulse', 'pointer:coarse',
                      'prefers-reduced-motion', 'min-height:44px']:
            self.assertIn(token, css, token)
        self.assertIn('--accent:#00e5ff', css)

    def test_core_features_preserved(self):
        html, js = read('index.html'), read('account.js')
        for i in ['newChat', 'filter', 'folderFilter', 'chats', 'message', 'send', 'stop',
                  'attach', 'file', 'mode', 'voice', 'promptLibrary', 'bookmarksOpen',
                  'statusOpen', 'statusPill', 'webToggle', 'settings', 'settingsDialog',
                  'mcpSettings', 'mcpDialog', 'mcpConnect', 'mcpTest', 'mcpDisconnect',
                  'mcpRemove', 'accountOpen', 'chatDelete', 'exportAll', 'importChats']:
            self.assertIn(f'id="{i}"', html, i)
        for token in ['chatDeletedWhileProcessing', '/account/attachments',
                      '/account/background-', '/account/panther-status',
                      "discover('/account/termux-mcp','')", "d.principal!=='owner'"]:
            self.assertIn(token, js, token)

    def test_copies_and_cache(self):
        for f in ['index.html', 'account.js', 'account.css', 'sw.js', 'manifest.webmanifest', 'panther.svg']:
            self.assertEqual(read(f), read('termux-live/orahai-accounts/' + f), f)
        self.assertIn('orahai-shell-v9-brandnew', read('sw.js'))
        self.assertIn("register('/sw.js?v=9')", read('account.js'))

if __name__ == '__main__':
    unittest.main()
