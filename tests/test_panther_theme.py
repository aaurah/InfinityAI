"""Cyan Panther theme + advanced features tests.
Run: python3 -m unittest tests.test_panther_theme -v"""
import pathlib, re, unittest
ROOT=pathlib.Path(__file__).resolve().parent.parent
def read(p): return (ROOT/p).read_text()
class PantherTest(unittest.TestCase):
    def test_copies_identical(self):
        for f in ['index.html','account.js','account.css','sw.js','manifest.webmanifest','panther.svg']:
            self.assertEqual(read(f),read('termux-live/orahai-accounts/'+f),f)
    def test_theme(self):
        css,html=read('account.css'),read('index.html')
        self.assertIn('--accent:#00e5ff',css); self.assertIn('Cyan Panther',css)
        self.assertIn('panther.svg',html); self.assertIn('brandnew20261229',html)
        self.assertNotIn('#a4f2c5',css)  # old green accent removed
        self.assertIn('prefers-reduced-motion',css)
        self.assertIn('orahai-shell-v9-brandnew',read('sw.js'))
    def test_advanced_features_wired(self):
        js,html=read('account.js'),read('index.html')
        for i in ['promptLibrary','promptDialog','bookmarksOpen','statusOpen','statusPill','folderFilter','webToggle','accentPicker','onboarding','slashMenu','chatTags','shareChat']:
            self.assertIn(f'id="{i}"',html,i); self.assertIn(i,js,i)
        for fn in ['PANTHER_TEMPLATES','PANTHER_COMMANDS','openPrompts','openBookmarks','runSlash','toggleWeb','pantherStatus','shareCurrent']:
            self.assertIn(fn,js,fn)
        self.assertIn('bookmarked',js); self.assertIn('reaction',js)
        # image generation honest disabled, no fake backend call
        self.assertIn('id="imageGen" type="button" class="toolBtn" disabled',html)
        self.assertNotIn('/account/image',js)
    def test_mcp_owner_gating(self):
        js,srv=read('account.js'),read('termux-live/orahai-accounts/server.py')
        self.assertIn("d.principal!=='owner'",js)
        self.assertIn('Owner MCP tools are locked',js)
        self.assertIn("discover('/account/termux-mcp','')",js)
        # only allowlisted read-only actions runnable from panel
        self.assertIn("const allowed=['ping','server_status','get_battery_status','get_storage_info']",js)
        self.assertIn('/account/panther-status',srv)
        self.assertIn('panther_status_payload',srv)
        self.assertIn("who=='owner' and not device_revalidated",srv)
        # status payload never carries tool names / raw model ids
        payload=srv[srv.index('def panther_status_payload'):srv.index('class H(')]
        self.assertNotIn('tools',payload.replace('owner_mcp',''))
        self.assertNotIn('qwen',payload.lower())
    def test_no_xss_or_device_labels(self):
        js,html=read('account.js'),read('index.html')
        for bad in ['innerHTML','insertAdjacentHTML','document.write','eval(']:
            self.assertNotIn(bad,js)
        self.assertNotIn('iPhone',js); self.assertNotIn('iPhone',html)
    def test_old_ui_removed(self):
        html=read('index.html')
        self.assertNotIn('topmodel',html)  # legacy hidden model bar removed
        self.assertNotIn('orah-orb',html)  # old orb logo removed
    def test_3d_layer(self):
        css,js=read('account.css'),read('account.js')
        for token in ['perspective:1100px','preserve-3d','pantherFloat','cyanPulse','pointer:coarse']:
            self.assertIn(token,css,token)
        self.assertIn('pantherTilt',js)
        self.assertIn('prefers-reduced-motion: reduce',js)
        self.assertNotIn('WebGL',js)
if __name__=='__main__': unittest.main()
