import pathlib,unittest
ROOT=pathlib.Path(__file__).resolve().parent.parent
def read(p): return (ROOT/p).read_text()
class RedesignTest(unittest.TestCase):
 def test_equal_type_scale(self):
  css=read('account.css');setcss=read('termux-live/orahai-accounts/settings.css')
  for t in ['--fs-body:var(--orah-chat-font,16px)','--fs-caption','--fs-title','--fs-h2','--row-h:56px','--ctl-h:48px']:
   self.assertIn(t,css)
  self.assertIn('.setting-row summary,.setting-link{min-height:64px',setcss)
  self.assertIn('font-size:var(--fs-body,16px)!important',setcss)
  self.assertIn('.si{width:40px;height:40px',setcss)
 def test_new_layout(self):
  html,css=read('index.html'),read('account.css')
  for t in ['panther-redesign','sideNav','sideSearch','heroCard','redesign20261229']:
   self.assertIn(t,html)
  for t in ['aside{width:300px','border-radius:28px','.heroCard{','header.orah-chat-header{min-height:72px']:
   self.assertIn(t,css)
 def test_font_default_equal(self):
  html,js=read('index.html'),read('account.js')
  self.assertIn('Font size (all text equal)',html)
  self.assertNotIn('Micro (8 px)',html)
  self.assertIn("const valid=['14','16','18','20'];let v='16';",js)
 def test_mcp_new_working(self):
  html,js,css=read('index.html'),read('account.js'),read('account.css')
  self.assertIn('id="mcpTest"',html);self.assertIn("$('mcpTest').onclick",js)
  self.assertIn("discover('/account/termux-mcp','')",js)  # owner trusted-device path
  self.assertIn("d.principal!=='owner'",js)  # owner tools locked for guests
  self.assertIn('#mcpDialog .mc-actions{display:grid',css)
  self.assertNotIn('mcpToken\').value=tools',js)
 def test_copies(self):
  for f in ['index.html','account.js','account.css','sw.js']:
   self.assertEqual(read(f),read('termux-live/orahai-accounts/'+f),f)
if __name__=='__main__':unittest.main()
