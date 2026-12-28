import pathlib,re,unittest
R=pathlib.Path(__file__).parent.parent
def read(p):return (R/p).read_text()
class Grok(unittest.TestCase):
 def test_layout(self):
  h,c,j=read('index.html'),read('account.css'),read('account.js')
  self.assertIn('class="simple grok"',h);self.assertIn('pantherGhost',h)
  self.assertIn('placeholder="Ask Anything"',h);self.assertIn('id="fastPill"',h)
  self.assertIn('⚡ Fast',h);self.assertIn('body.grok{background:#000',c)
  self.assertNotIn('>Grok<',h)
 def test_plus_menu(self):
  h,j=read('index.html'),read('account.js')
  for t in ['Camera','Photo or Video','Files','Connectors','Skills']:self.assertIn(t,h)
  self.assertIn('capture="environment"',h);self.assertIn('accept="image/*,video/*"',h)
  for i in ['plusCamera','plusMedia','plusFiles','plusConnectors','plusSkills','cameraFile','mediaFile']:
   self.assertIn(i,j,i)
  self.assertIn('addFiles([...input.files])',j)
 def test_private(self):
  h,j=read('index.html'),read('account.js')
  self.assertIn('Private Chat',h);self.assertIn("won't appear in history",h)
  self.assertIn('chats.filter(c=>!c.private)',j)
  self.assertIn("current?.private?'':current?.id",j)
 def test_connectors_honest(self):
  j=read('account.js')
  for t in ['Termux MCP','GitHub','Gmail','Google Calendar','Custom MCP','no OAuth connector configured']:
   self.assertIn(t,j)
 def test_copies_cache(self):
  for f in ['index.html','account.js','account.css','sw.js']:
   self.assertEqual(read(f),read('termux-live/orahai-accounts/'+f),f)
  self.assertIn('composer20261229',read('index.html'));self.assertIn('v13-composer',read('sw.js'))
if __name__=='__main__':unittest.main()
