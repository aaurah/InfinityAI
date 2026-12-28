import pathlib,unittest
ROOT=pathlib.Path(__file__).resolve().parent.parent
def read(p): return (ROOT/p).read_text()
class RedesignTest(unittest.TestCase):
 def test_equal_type_scale(self):
  css=read('account.css');setcss=read('termux-live/orahai-accounts/settings.css')
  for t in ['--fs-body:var(--orah-chat-font,15px)','--fs-caption','--fs-title','--fs-h2','--row-h:56px','--ctl-h:48px']:
   self.assertIn(t,css)
  self.assertIn('min-height:64px',setcss)
  self.assertIn('font-size:var(--fs-body)',setcss)
  self.assertIn('.si{width:40px;height:40px',setcss)
 def test_new_layout(self):
  html,css=read('index.html'),read('account.css')
  for t in ['brandnew','rail__nav','rail__search','heroCard','brandnew20261229','settingsNav','data-settings-tab']:
   self.assertIn(t,html)
  for t in ['.rail{','width:308px','border-radius:var(--radius-lg)','.heroCard{','.commandBar{','min-height:72px']:
   self.assertIn(t,css)
 def test_font_default_equal(self):
  html,js=read('index.html'),read('account.js')
  self.assertIn('Font size (all text equal)',html)
  self.assertNotIn('Micro (8 px)',html)
  self.assertIn("const valid=['13','14','15','16','18','20'];let v='15';",js)
 def test_mcp_new_working(self):
  html,js,css=read('index.html'),read('account.js'),read('account.css')
  self.assertIn('id="mcpTest"',html);self.assertIn("$('mcpTest').onclick",js)
  self.assertIn("discover('/account/termux-mcp','')",js)  # owner trusted-device path
  self.assertIn("d.principal!=='owner'",js)  # owner tools locked for guests
  self.assertIn('.mc-actions{display:grid',css)
  self.assertNotIn('mcpToken\').value=tools',js)
 def test_copies(self):
  for f in ['index.html','account.js','account.css','sw.js']:
   self.assertEqual(read(f),read('termux-live/orahai-accounts/'+f),f)
if __name__=='__main__':unittest.main()
