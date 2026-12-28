import pathlib,unittest
R=pathlib.Path(__file__).parent.parent
def read(p):return (R/p).read_text()
class ComposerAlignment(unittest.TestCase):
 def test_order_left_spacer_right(self):
  h=read('index.html')
  ids=['id="attach"','id="fastPill"','id="toolsBtn"','class="composerSpacer"','id="voice"','id="stop"','class="primary sendButton"']
  pos=[h.index(i) for i in ids]
  self.assertEqual(pos,sorted(pos),ids)  # + Auto tools | spacer | mic stop send far right
 def test_css_alignment(self):
  c=read('account.css')
  self.assertIn('body.grok .composerSpacer{flex:1 1 auto',c)
  self.assertIn('body.grok #message{order:-1;flex:1 1 100%;width:100%',c)
  self.assertIn('body.grok .composerRow>button{width:40px;height:40px',c)  # equal circles
  self.assertIn('flex:0 0 40px',c);self.assertIn('align-items:center;justify-content:center',c)
  self.assertIn('body.grok #fastPill{width:auto;flex:0 0 auto',c)  # pill not clipped to 40px circle
  self.assertIn('white-space:nowrap',c)
  self.assertIn('@media(max-width:430px)',c)
 def test_copies_cache(self):
  for f in ['index.html','account.css','sw.js']:
   self.assertEqual(read(f),read('termux-live/orahai-accounts/'+f),f)
  self.assertIn('composer20261229',read('index.html'))
  self.assertIn('orahai-shell-v13-composer',read('sw.js'))
if __name__=='__main__':unittest.main()
