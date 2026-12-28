const fs=require('fs');
const base=__dirname+'/studio-deps/node/node_modules/';
async function main(){
 const {format,title,text}=JSON.parse(fs.readFileSync(0,'utf8'));
 const lines=text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 if(format==='docx'){
  const {Document,Packer,Paragraph,HeadingLevel}=require(base+'docx');
  const children=[new Paragraph({text:title,heading:HeadingLevel.TITLE}),...lines.slice(0,500).map(s=>new Paragraph({text:s}))];
  process.stdout.write(await Packer.toBuffer(new Document({sections:[{children}]})));
 }else if(format==='pptx'){
  const pptxgen=require(base+'pptxgenjs'),deck=new pptxgen();
  deck.layout='LAYOUT_WIDE';deck.author='OrahAI';deck.title=title;
  const first=deck.addSlide();first.background={color:'101414'};first.addText(title,{x:.8,y:2.4,w:11.7,h:1.4,fontSize:32,bold:true,color:'B5F4C9',fit:'shrink'});first.addText('OrahAI Studio',{x:.8,y:6.5,w:11,h:.3,fontSize:14,color:'FFFFFF'});
  let chunks=[];for(let i=0;i<lines.length&&chunks.length<15;i+=5)chunks.push(lines.slice(i,i+5));
  if(!chunks.length)chunks=[['No content']];
  for(let i=0;i<chunks.length;i++){let s=deck.addSlide();s.background={color:'101414'};s.addText('Section '+(i+1),{x:.7,y:.5,w:12,h:.7,fontSize:25,bold:true,color:'B5F4C9'});s.addText(chunks[i].join('\n\n').slice(0,1600),{x:.8,y:1.5,w:11.8,h:5.4,fontSize:20,color:'FFFFFF',fit:'shrink',valign:'top'});s.addText(String(i+2),{x:12,y:7,w:.5,h:.25,fontSize:11,color:'AAAAAA'})}
  process.stdout.write(Buffer.from(await deck.write({outputType:'nodebuffer'})));
 }else if(format==='pdf'){
  const {PDFDocument,StandardFonts,rgb}=require(base+'pdf-lib');
  const d=await PDFDocument.create(),font=await d.embedFont(StandardFonts.Helvetica),bold=await d.embedFont(StandardFonts.HelveticaBold);
  const safe=s=>s.replace(/[^\x20-\x7E\n]/g,'?');
  let p,y;function page(){p=d.addPage([595,842]);y=790;p.drawText('OrahAI Studio',{x:48,y:812,size:9,font,color:rgb(.3,.3,.3)})}
  page();
  function line(s,f,size){if(y<50)page();p.drawText(s,{x:48,y,font:f,size,color:rgb(.07,.07,.07)});y-=size+6}
  function wrap(s,f,size){let l='';for(let w of safe(s).split(/\s+/)){while(f.widthOfTextAtSize(w,size)>490){if(l){line(l,f,size);l=''}let i=1;while(i<w.length&&f.widthOfTextAtSize(w.slice(0,i+1),size)<490)i++;line(w.slice(0,i),f,size);w=w.slice(i)}if(f.widthOfTextAtSize(l+' '+w,size)>490){line(l,f,size);l=w}else l+=(l?' ':'')+w}if(l)line(l,f,size)}
  wrap(title,bold,23);y-=15;for(let s of lines.slice(0,500)){wrap(s,font,11);y-=6}
  process.stdout.write(Buffer.from(await d.save()));
 }else throw Error('Unsupported format');
}
main().catch(()=>{process.stderr.write('Export failed');process.exit(1)});
