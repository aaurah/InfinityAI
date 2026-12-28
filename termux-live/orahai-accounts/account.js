if(!Array.prototype.at)Object.defineProperty(Array.prototype,'at',{value:function(i){i=Math.trunc(i)||0;return this[i<0?this.length+i:i]},configurable:true,writable:true});
const $=id=>document.getElementById(id);let chats=[],current=null,controller=null,files=[],remember=false,saveTimer=null,images=[],chatDeletedWhileProcessing=false,legacySavedChats=false;
const orahHeaders=(extra={})=>({...extra,'X-Orah-Request':'1'});
// Persisted copies never contain images or background-generation capability
// data (key/payload/base), even when the user opts in to saving chat text.
function persistedChats(keepImages=false){return chats.filter(c=>!c.private).map(c=>({...c,messages:(c.messages||[]).map(m=>{const{images:storedImages,backgroundKey,backgroundPayload,backgroundBase,...rest}=m;const clean=rest.model?{...rest,model:brandedModel(rest.model)}:rest;return keepImages&&storedImages?{...clean,images:storedImages}:clean})}))}
function purgeStoredBackground(){try{const raw=localStorage.getItem('orah-chats');if(!raw)return;const stored=JSON.parse(raw);if(!Array.isArray(stored))return;let changed=false;for(const c of stored)for(const m of c?.messages||[])for(const k of['backgroundKey','backgroundPayload','backgroundBase'])if(k in m){delete m[k];m.interrupted=true;changed=true}if(changed)localStorage.setItem('orah-chats',JSON.stringify(stored))}catch{}}
// Saving is opt-in for new users (remember only when explicitly '1').
// Existing users' saved chats are kept and loaded, but new messages are not
// persisted until they opt in; an explicit legacy '0' clears the saved copy.
try{const pref=localStorage.getItem('orah-remember');remember=pref==='1';purgeStoredBackground();if(pref==='0'){localStorage.removeItem('orah-chats');localStorage.removeItem('orah-active')}else{let stored=JSON.parse(localStorage.getItem('orah-chats')||'[]');if(Array.isArray(stored))chats=stored.filter(c=>c&&typeof c.title==='string'&&Array.isArray(c.messages)).map(c=>({...c,messages:c.messages.map(m=>{const{backgroundKey,backgroundPayload,backgroundBase,...rest}=m;const clean=rest.model?{...rest,model:brandedModel(rest.model)}:rest;return backgroundKey?{...clean,interrupted:true}:clean})}));legacySavedChats=pref===null&&chats.length>0;current=chats.find(c=>c.id===localStorage.getItem('orah-active'))||null}}catch{}
// Web search consent: null = never chosen (off, except an explicit
// "Search on web:" request), true = opted in, false = explicitly disabled.
let webSearchPref=null;try{const w=localStorage.getItem('orah-web-search');webSearchPref=w==='1'?true:w==='0'?false:null}catch{}
function webSearchAllowedFor(text){const explicit=/^\s*(?:search\s+(?:on\s+)?(?:the\s+)?web|web\s+search|look\s+up\s+online|search\s+online)\b/i.test(text||'');if(webSearchPref===false)return{allowed:false,explicit,blocked:explicit};return{allowed:webSearchPref===true||explicit,explicit,blocked:false}}
function updateWebIndicator(){const el=$('webSearchIndicator');if(!el)return;el.textContent=webSearchPref===true?'Web search: on — factual prompts may send a query to public web sources. Turn it off in Settings → Data controls.':webSearchPref===false?'Web search: off — prompts are not sent to web search.':'Web search: off by default — only an explicit “Search on web:” request uses public web sources.';el.dataset.state=webSearchPref===true?'on':'off'}
function growthIntent(text){const q=text.trim();if(q.length>180||/[\r\n]/.test(q))return false;return /^(?:please\s+)?(?:(?:check|show|report|get)\s+(?:(?:me|your|the|current)\s+)*(?:self[- ]growth|growth engine|growth|learning engine|chat learning|coding learning|automatic release)(?:\s+(?:status|progress))?|(?:self[- ]growth|growth engine|growth|learning engine|chat learning|coding learning|automatic release)\s+(?:status|progress))[.!?]*$/i.test(q);}
async function showGrowthStatus(prompt){
 if(controller)return;
 if(!current){current={id:crypto.randomUUID(),title:'OrahAI development',messages:[]};chats.unshift(current)}
 $('message').value='';add('user',prompt);const entry={role:'assistant',content:'Checking Growth Engine…',model:'Growth Engine'};current.messages.push({role:'user',content:prompt},entry);const a=add('assistant',entry.content,entry.model);save();
 try{const r=await fetch('/account/growth',{cache:'no-store'});if(!r.ok)throw Error('Unavailable');const g=await r.json();entry.content='Growth Engine v'+g.version+' is running. Current phase: '+g.phase+'. Monitoring cycles: '+g.cycles+'. Staged proposals: '+g.proposals+'. Released improvements: '+g.releases+'. '+(g.learning?'Chat and coding knowledge evaluation: '+g.learning.evaluations+' completed; '+g.learning.knowledge+' stored lessons; baseline passes '+g.learning.baseline_pass+'; assisted passes '+g.learning.assisted_pass+'. Model weights unchanged.':'Learning statistics unavailable.')+' Release policy: '+(g.policy||'Unknown')+'.'}catch{entry.content='Growth Engine status is temporarily unavailable. No development action was confirmed.'}
 a.content.textContent=entry.content;const link=document.createElement('a');link.href='/growth';link.target='_blank';link.rel='noopener';link.textContent='Open Growth Dashboard';a.row.append(link);actions(a);save();list();status('Development status checked');
}
function chatCommand(text){
 const q=text.trim().toLowerCase().replace(/[.!]+$/,'').trim();
 if(/^(?:please )?clear (?:this |current |the )?chat$/.test(q))return 'clear';
 if(/^(?:please )?delete (?:this |current |the )?chat$/.test(q))return 'delete';
 if(/^(?:please )?(?:new chat|start a new chat)$/.test(q))return 'new';
 return null;
}
function handleChatCommand(cmd){
 if(controller)return;
 if(cmd==='new'){newChat();return}
 if(!current){$('message').value='';status('No active conversation');return}
 if(!confirm(cmd==='clear'?'Clear all messages in this conversation?':'Delete this conversation permanently?'))return;
 // Only the current browser-local conversation is affected.
 if(cmd==='clear')current.messages=[];
 else{chats=chats.filter(c=>c!==current);current=null}
 $('message').value='';files=[];images=[];$('attachment').hidden=true;
 // Persist the explicit deletion even when automatic saving is paused.
 try{persistDeletion()}catch{status('Storage unavailable; change may not survive refresh');render();return}
 render();status(cmd==='clear'?'Chat cleared':'Chat deleted');
}
function shouldContinue(prompt){
 const q=prompt.toLowerCase();
 if (/^\s*(hi|hello|hey|thanks|thank you|bye|ok|okay)[!.?\s]*$/.test(q))return false;
 return /(?:until|till|unless)\s+i\s+(?:say\s+)?stop|(?:never|don't|do not)\s+stop|keep\s+(?:writing|generating|going)|continue\s+(?:forever|indefinitely)|\b(?:[1-9]\d{2,}|[1-9][\d,]*000)\s*[- ]?\s*(?:pages?|chapters?|words?)\b/.test(q)||$('continuous').checked;
}
function status(t){const clean=publicLabel(t);const el=$('status');el.textContent=clean;el.title=clean;el.setAttribute('aria-label',clean)}
function save(){if(current)current.updatedAt=Date.now();if(!remember)return;try{localStorage.setItem('orah-chats',JSON.stringify(persistedChats()));localStorage.setItem('orah-active',current?.private?'':current?.id||'')}catch{status('Browser storage full or unavailable — export chats to preserve them')}}
// Deletions must reach storage even when saving is off, or a legacy saved
// copy would resurrect the deleted chat. Remaining legacy images are kept
// only in that deletion-sync case; opt-in saves exclude images.
function persistDeletion(){if(remember||localStorage.getItem('orah-chats')!==null){localStorage.setItem('orah-chats',JSON.stringify(persistedChats(!remember)));localStorage.setItem('orah-active',current?.private?'':current?.id||'')}else localStorage.removeItem('orah-active')}
function clearSensitiveLocalData(){if(controller)controller.abort();chats=[];current=null;files=[];images=[];try{localStorage.removeItem('orah-chats');localStorage.removeItem('orah-active');localStorage.removeItem('orah-mcp-connections-v1');localStorage.removeItem('orah-custom-mcp');sessionStorage.removeItem('orah-connect');sessionStorage.removeItem('orah-termux-session');for(const st of [localStorage,sessionStorage])for(const k of Object.keys(st))if(k.startsWith('orah-draft-'))st.removeItem(k)}catch{}try{savedMcp=[];mcpSessions.clear();termuxTrusted=false;renderMcpList('custom');loadMcp()}catch{}const tokenField=$('mcpToken');if(tokenField)tokenField.value='';const pw=$('authPassword');if(pw)pw.value='';const full=$('fullImage');if(full)full.removeAttribute('src');$('message').value='';$('attachment').hidden=true;render();status('Signed out · local chats, images and sensitive browser data cleared')}
window.orahClearSensitiveLocalData=clearSensitiveLocalData;window.addEventListener('orah:logout',clearSensitiveLocalData);
function scheduleSave(){if(!saveTimer)saveTimer=setTimeout(()=>{saveTimer=null;save()},300)}
window.addEventListener('pagehide',save);document.addEventListener('visibilitychange',()=>{if(document.hidden)save()});
function chatMenu(c){
 const dlg=$('chatMenuDialog');for(const b of dlg.querySelectorAll('button')){b.hidden=false;b.disabled=false;}$('chatMenuTitle').textContent=c.title;
 // Deleting a chat stays available while a response is processing (it stops
 // that response first). Only actions that would switch/reset the active
 // conversation are paused until generation ends.
 if(controller){$('chatNew').disabled=true;$('chatFind').disabled=true;if(c===current)$('chatArchive').disabled=true}
 $('chatNew').onclick=()=>{dlg.close();newChat()};
 $('chatShare').onclick=async()=>{if(!confirm('Share this conversation text with another app?'))return;const text=c.messages.map(m=>m.role+': '+m.content+((m.attachments||[]).length?'\n[Attachments: '+m.attachments.map(a=>a.name+' ('+a.kind+', '+a.size+' bytes, '+a.status+')').join('; ')+']':'')).join('\n\n');try{if(navigator.share)await navigator.share({title:c.title,text});else{await navigator.clipboard.writeText(text);status('Conversation copied')}}catch(e){if(e.name!=='AbortError')status('Sharing unavailable; use Export')}dlg.close()};
 $('chatPin').textContent=c.pinned?'Unpin chat':'Pin chat';$('chatPin').onclick=()=>{c.pinned=!c.pinned;save();list();dlg.close()};
 $('chatProject').onclick=()=>{const name=prompt('Project name (empty removes project)',c.project||'');if(name!==null){c.project=name.trim().slice(0,80);save();list()}dlg.close()};
 $('chatTags').onclick=()=>{const v=prompt('Tags, comma separated (empty clears)',(c.tags||[]).join(', '));if(v!==null){c.tags=v.split(',').map(x=>x.trim().replace(/^#/,'').slice(0,32)).filter(Boolean).slice(0,8);save();list();status('Tags saved')}dlg.close()};
 $('chatArchive').textContent=c.archived?'Restore from archive':'Archive';$('chatArchive').onclick=()=>{c.archived=!c.archived;if(c.archived&&current===c)current=null;save();dlg.close();render()};
 $('chatFiles').onclick=()=>{dlg.close();const d=document.createElement('dialog');const title=document.createElement('h3');title.textContent='Chat attachments';d.append(title);let count=0;for(const m of c.messages){for(const src of m.images||[]){d.append(imageThumb(src));count++}for(const a of m.attachments||[]){d.append(attChip(a,false));count++}}if(!count)d.append('No attachments in this chat.');const b=document.createElement('button');b.textContent='Close';b.onclick=()=>d.close();d.append(b);document.body.append(d);d.addEventListener('close',()=>d.remove(),{once:true});d.showModal()};
 $('chatFind').onclick=()=>{dlg.close();const q=prompt('Find in conversation');if(!q)return;current=c;render();closeSidebar();const matches=[...$('messages').children].filter(e=>e.textContent.toLowerCase().includes(q.toLowerCase()));if(matches.length){matches[0].scrollIntoView({block:'center'});matches[0].animate([{outline:'2px solid #a6edbd'},{outline:'2px solid transparent'}],{duration:2500});status(matches.length+' matching messages')}else status('No matching messages')};
 $('chatRename').onclick=()=>{const row=$('chatRenameRow'),input=$('chatRenameInput');if(!row||!input){const name=prompt('Conversation name',c.title);if(name&&name.trim()){c.title=name.trim().slice(0,120);save();list()}dlg.close();return}row.hidden=false;input.value=c.title;input.focus();input.select();const apply=()=>{const name=input.value.trim();if(name){c.title=name.slice(0,120);c.updatedAt=Date.now();save();list();status('Chat renamed')}row.hidden=true;dlg.close()};$('chatRenameSave').onclick=apply;input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();apply()}if(e.key==='Escape'){row.hidden=true}}};
 $('chatExport').onclick=()=>{downloadChat(c,'md');dlg.close()};const ej=$('chatExportJson');if(ej)ej.onclick=()=>{downloadChat(c,'json');dlg.close()};
 $('chatDelete').onclick=()=>{const processing=!!controller&&c===current;if(!confirm(processing?'Stop the active response and permanently delete this conversation?':'Permanently delete this conversation?'))return;if(processing){chatDeletedWhileProcessing=true;controller.abort()}chats=chats.filter(x=>x!==c);if(current===c)current=chats.find(x=>!x.archived)||null;let stored=true;try{persistDeletion()}catch{stored=false}dlg.close();render();status(stored?'Chat deleted':'Chat deleted here; browser storage unavailable, it may reappear after refresh')};
 $('chatMenuCancel').onclick=()=>dlg.close();dlg.showModal();
}
function list(){const q=$('filter').value.trim().toLowerCase();const box=$('chats');box.replaceChildren();const rows=sortChats(searchChats(chats.filter(c=>!c.private),q));if(!rows.length){const e=document.createElement('p');e.className='chatEmpty';e.textContent=q?'No chats match “'+$('filter').value.trim()+'”':'No conversations yet — start a new chat.';box.append(e);return}for(const c of rows){const b=document.createElement('button');b.type='button';if(c===current)b.setAttribute('aria-current','true');const t=document.createElement('span');t.className='chatTitle';t.textContent=(c.pinned?'📌 ':'')+(c.project?'['+c.project+'] ':'')+c.title+((c.tags||[]).length?'  #'+c.tags.join(' #'):'');b.append(t);const sn=q?chatSnippet(c,q):'';if(sn){const sm=document.createElement('small');sm.className='chatSnippet';appendHighlighted(sm,sn,q);b.append(sm)}else if(c.updatedAt){const sm=document.createElement('small');sm.className='chatSnippet';sm.textContent=new Date(c.updatedAt).toLocaleDateString(undefined,{day:'numeric',month:'short'});b.append(sm)}b.className=c===current?'active':'';b.title=c.title;let timer,held=false,x,y;const cancel=()=>clearTimeout(timer);b.onpointerdown=e=>{held=false;x=e.clientX;y=e.clientY;if(e.button===0)timer=setTimeout(()=>{held=true;chatMenu(c)},550)};b.onpointermove=e=>{if(Math.hypot(e.clientX-x,e.clientY-y)>10)cancel()};b.onpointerup=cancel;b.onpointercancel=cancel;b.onpointerleave=cancel;b.oncontextmenu=e=>{e.preventDefault();cancel();held=true;if(!$('chatMenuDialog').open)chatMenu(c)};b.onclick=()=>{if(held){held=false;return}if(!controller){current=c;save();render();closeSidebar()}};const row=document.createElement('div');row.className='chatMenuRow';row.dataset.folder=c.project||'';row.dataset.tags=(c.tags||[]).join(',');const more=document.createElement('button');more.type='button';more.textContent='⋯';more.setAttribute('aria-label','Options for '+c.title);more.onclick=()=>chatMenu(c);row.append(b,more);box.append(row)}}

function newChat(){if(controller)return;current=null;save();files=[];images=[];$('attachment').hidden=true;$('message').value='';render();closeSidebar()}
function safeImageSrc(src){if(typeof src!=='string')return'';if(/^data:image\/(?:jpeg|png|webp|gif);base64,[a-z0-9+/=\s]+$/i.test(src))return src;try{const u=new URL(src);if(u.protocol==='https:'&&!u.username&&!u.password)return u.href}catch{}return''}
function imageThumb(src){const safe=safeImageSrc(src);const b=document.createElement('button');b.className='imageThumb';b.type='button';if(!safe){b.textContent='Image blocked';b.disabled=true;b.title='Stored image source is not allowed';return b}const img=document.createElement('img');img.src=safe;img.alt='Attached image';img.referrerPolicy='no-referrer';img.loading='lazy';b.append(img);b.onclick=()=>{$('fullImage').src=safe;$('imageViewer').showModal()};return b}
$('closeImage').onclick=()=>{$('imageViewer').close();$('fullImage').removeAttribute('src')};
function add(role,body,model='',pics=[],ts=0,atts=[]){let row=document.createElement('article');row.className='msg '+role;let label=document.createElement('small');label.textContent=(role==='user'?'You':'OrahAI'+(model?' · '+brandedModel(model):''))+(ts?' · '+new Date(ts).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}):'');let content=document.createElement('div');content.textContent=body;row.append(label,content);if(pics.length){const gallery=document.createElement('div');gallery.className='imageGallery';for(const src of pics)if(safeImageSrc(src))gallery.append(imageThumb(src));row.append(gallery)}if(atts&&atts.length){const wrap=document.createElement('div');wrap.className='attChips';for(const a of atts)wrap.append(attChip(a,false));row.append(wrap)}$('messages').append(row);$('welcome').hidden=true;return{row,label,content}}
function actions(a){let wrap=document.createElement('div');wrap.className='actions';for(let [name,fn] of [['Copy',()=>navigator.clipboard.writeText(a.content.dataset.raw??a.content.textContent).then(()=>status('Copied')).catch(()=>status('Copy unavailable'))],['Read aloud',()=>{if('speechSynthesis'in window){speechSynthesis.cancel();speechSynthesis.speak(new SpeechSynthesisUtterance(a.content.textContent))}}]]){let b=document.createElement('button');b.type='button';b.setAttribute('aria-label',name);b.title=name;b.className='responseIcon';const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');const paths=name==='Copy'?['M8 8h12v12H8z','M16 8V4H4v12h4']:['M3 9v6h4l5 4V5L7 9H3z','M16 8a6 6 0 0 1 0 8','M19 5a10 10 0 0 1 0 14'];for(const d of paths){const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',d);svg.append(path)}b.append(svg);b.onclick=fn;wrap.append(b)}a.row.append(wrap)}
function explicitGraph(text){
 if(!/\b(?:graph|chart|plot)\b/i.test(text)||!text.includes(':'))return null;
 const tail=text.slice(text.indexOf(':')+1).trim().replace(/\.$/,'');
 const parts=tail.split(/[,;\n]/);if(parts.length<2||parts.length>40)return null;
 const rows=parts.map(x=>x.trim().match(/^([\p{L}][\p{L}\p{N} _-]{0,60}?)\s*[:=]?\s+(\d+(?:\.\d+)?)$/u));
 if(rows.some(x=>!x))return null;
 return rows.map(x=>[x[1].trim(),Number(x[2])]);
}
function directGraph(text,data){
 if(!current){current={id:crypto.randomUUID(),title:text.slice(0,45),messages:[]};chats.unshift(current)}
 const body='### '+(/\bpie\b/i.test(text)?'Pie chart':'Chart')+' from your supplied values\n\n| Category | Value |\n| --- | --- |\n'+data.map(x=>'| '+x[0]+' | '+x[1]+' |').join('\n');
 current.messages.push({role:'user',content:text},{role:'assistant',content:body,model:'Graph Engine',interrupted:false});$('message').value='';save();render();status('Ready');
}
async function marketChart(text){
 if(!current){current={id:crypto.randomUUID(),title:text.slice(0,45),messages:[]};chats.unshift(current)}
 const chat=current;chat.messages.push({role:'user',content:text});$('message').value='';save();render();status('Fetching market data…');
 controller=new AbortController();const timer=setTimeout(()=>controller?.abort(),15000);
 try{
 const n=Math.min(50,Math.max(2,Number(text.match(/\btop\s+(\d+)/i)?.[1]||20)));
 const r=await fetch('https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page='+n+'&page=1',{signal:controller.signal});if(!r.ok)throw Error('Market feed unavailable');
 const raw=await r.json();if(!Array.isArray(raw))throw Error('Invalid feed');
 const seen=new Set();const data=raw.filter(x=>typeof x.id==='string'&&!seen.has(x.id)&&Number.isFinite(x.current_price)&&Number.isFinite(x.market_cap)&&x.market_cap>0&&Math.abs(Date.now()-Date.parse(x.last_updated))<900000&&seen.add(x.id));
 if(data.length!==n)throw Error('Incomplete or stale market feed');
 const clean=x=>String(x).replace(/[|\r\n]/g,' ');
 const body='### '+(/\bpie\b/i.test(text)?'Pie chart':'Market chart')+' — top '+n+' cryptocurrencies by market cap\nSource: CoinGecko · USD · oldest update '+data.map(x=>x.last_updated).sort()[0]+'\nShares are relative to these '+n+' assets, not the entire market.\n\n| Asset | Market cap USD | Price USD |\n| --- | --- | --- |\n'+data.map(x=>'| '+clean(x.name)+' ('+clean(x.symbol.toUpperCase())+') | '+x.market_cap+' | $'+x.current_price+' |').join('\n');
 chat.messages.push({role:'assistant',content:body,model:'Market Data Engine'});
 }catch(e){chat.messages.push({role:'assistant',content:'Market data unavailable or stale. Please retry. No estimated prices were generated.',model:'Market Data Engine'})}finally{clearTimeout(timer);controller=null;save();render();status('Ready')}
}
function numericChart(table,pie=false){
 const rows=Array.from(table.rows).slice(1);
 const data=rows.map(r=>{const c=Array.from(r.cells);const v=(c[1]?.textContent||'').trim().replace(/,/g,'');const match=v.match(/^(-?\d+(?:\.\d+)?)(?:\s*(?:%|million|billion|thousand|people|[MBK]))?$/i);return [c[0]?.textContent,match?Number(match[1])*({billion:1e9,b:1e9,million:1e6,m:1e6,thousand:1e3,k:1e3}[(v.match(/[a-z]+$/i)||[""])[0].toLowerCase()]||1):NaN]}).filter(x=>x[0]&&Number.isFinite(x[1])&&x[1]>=0);
 if(data.length<2||data.length!==rows.length||new Set(data.map(x=>x[0])).size!==data.length)return null;
 const max=Math.max(...data.map(x=>x[1]));if(!max)return null;
 const card=document.createElement('section');card.className='orahGraph';const title=document.createElement('strong');title.textContent=table.rows[0].cells[1]?.textContent||'Data chart';card.append(title);
 const note=document.createElement('small');note.textContent='Chart from response data · not independently verified'+(data.length<rows.length?' · non-numeric rows omitted':'');card.append(note);
 if(pie){const total=data.reduce((a,x)=>a+x[1],0);let pos=0;const colors=['#22c55e','#f59e0b','#38bdf8','#a78bfa','#f472b6','#14b8a6','#ef4444','#84cc16'];const stops=[];const legend=document.createElement('div');data.forEach(([label,v],i)=>{const end=pos+v/total*100;const color=colors[i%colors.length];stops.push(color+' '+pos+'% '+end+'%');pos=end;const row=document.createElement('div');row.textContent=label+' — '+(v/total*100).toFixed(2)+'%';row.style.borderLeft='8px solid '+color;row.style.padding='4px 8px';legend.append(row)});const disk=document.createElement('div');disk.setAttribute('role','img');disk.setAttribute('aria-label','Pie chart; values in legend');disk.style.cssText='width:min(240px,90%);aspect-ratio:1;border-radius:50%;margin:16px auto;box-shadow:0 7px 0 #5555;background:conic-gradient('+stops.join(',')+')';const detail=document.createElement('div');detail.setAttribute('aria-live','polite');detail.style.cssText='padding:12px;margin:8px 0;border:1px solid #42614e;border-radius:10px';detail.textContent='Tap a slice or its legend to inspect it';function select(i){const [label,v]=data[i];const price=Array.from(table.rows).slice(1).find(r=>r.cells[0]?.textContent===label)?.cells[2]?.textContent;detail.textContent=label+' · '+(v/total*100).toFixed(2)+'% · '+v.toLocaleString()+(price?' · '+(table.rows[0].cells[2]?.textContent||'Detail')+' '+price:'');Array.from(legend.children).forEach((r,j)=>{r.style.background=i===j?'#80808030':'transparent';r.setAttribute('aria-pressed',String(i===j))})}disk.style.cursor='pointer';disk.addEventListener('click',e=>{const r=disk.getBoundingClientRect(),x=e.clientX-r.left-r.width/2,y=e.clientY-r.top-r.height/2;if(Math.hypot(x,y)>r.width/2)return;const fraction=((Math.atan2(x,-y)/(2*Math.PI))+1)%1;let sum=0;const i=data.findIndex(d=>(sum+=d[1]/total)>fraction);if(i>=0)select(i)});Array.from(legend.children).forEach((r,i)=>{r.setAttribute('role','button');r.tabIndex=0;r.setAttribute('aria-pressed','false');r.style.cursor='pointer';r.onclick=()=>select(i);r.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(i)}}});card.append(disk,detail,legend);return card}
 let colorIndex=0;const palette=['#22c55e','#f59e0b','#38bdf8','#a78bfa','#f472b6','#14b8a6'];for(const [label,value] of data){const row=document.createElement('div');row.className='orahGraphRow';const caption=document.createElement('div');caption.textContent=label+' · '+value;const track=document.createElement('div');track.className='orahGraphTrack';const bar=document.createElement('div');bar.className='orahGraphBar';bar.style.width=(value/max*100)+'%';bar.title=label+': '+value;const color=palette[colorIndex++%palette.length];bar.style.background=color;bar.style.boxShadow='3px 4px 0 '+color+'66';track.append(bar);row.append(caption,track);card.append(row)}return card
}
function formatAnswer(a){
 const raw=a.content.textContent;a.content.dataset.raw=raw;if(a.label?.textContent?.includes('MCP connection diagnostic') && renderMcpStatus(a,raw))return;const out=document.createDocumentFragment();const sources=new Map();const webAnswer=/^(Public source evidence|Web search):?/i.test(raw);const display=webAnswer?raw.replace(/https:\/\/[^\s<>]+/g,u=>{try{const url=new URL(u.replace(/[.,;)]+$/,''));if(url.protocol==='https:'&&!url.username&&!url.password)sources.set(url.href,url);return ''}catch{return u}}):raw;const lines=display.split('\n').filter(l=>!webAnswer||l.trim());
 function inline(el,v){for(const part of v.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)){const tag=part.startsWith('**')&&part.endsWith('**')?'strong':part.startsWith('`')&&part.endsWith('`')?'code':'';if(tag){const n=document.createElement(tag);n.textContent=tag==='strong'?part.slice(2,-2):part.slice(1,-1);el.append(n)}else el.append(document.createTextNode(part))}}
 const cells=l=>l.trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());
 for(let i=0;i<lines.length;i++){const line=lines[i];
 if(/^\s*`{3,}/.test(line)){const pre=document.createElement('pre');pre.className='orahCode';const code=document.createElement('code');const body=[];while(i+1<lines.length&&!/^\s*`{3,}\s*$/.test(lines[i+1]))body.push(lines[++i]);if(i+1<lines.length)i++;code.textContent=body.join('\n');const wrap=document.createElement('div');wrap.className='codeWrap';const cp=document.createElement('button');cp.type='button';cp.className='codeCopy';cp.textContent='Copy code';cp.setAttribute('aria-label','Copy code block');cp.onclick=()=>navigator.clipboard.writeText(code.textContent).then(()=>status('Code copied')).catch(()=>status('Copy unavailable'));wrap.append(cp,pre);out.append(wrap);continue}

 if(line.includes('|')&&i+1<lines.length&&/^\s*\|?\s*:?-{3,}/.test(lines[i+1])&&lines[i+1].includes('|')){const wrap=document.createElement('div');wrap.className='richTable';const table=document.createElement('table');const addRow=(v,tag)=>{const tr=document.createElement('tr');for(const x of cells(v)){const td=document.createElement(tag);inline(td,x);tr.append(td)}table.append(tr)};addRow(line,'th');i++;while(i+1<lines.length&&lines[i+1].includes('|')&&lines[i+1].trim()){addRow(lines[++i],'td')}wrap.append(table);const graph=numericChart(table,/^### Pie chart/im.test(raw)||/\b(distribution|market share|percentage breakdown)\b/i.test(raw));if(graph)out.append(graph);out.append(wrap);continue}
 const check=line.match(/^\s*(?:[-*]\s*)?\[([ xX])\]\s+(.+)$/);if(check){const el=document.createElement('div');el.className='richCheck';const icon=document.createElement('span');icon.className=check[1]===' '?'richPending':'richTick';icon.textContent=check[1]===' '?'○':'✓';icon.setAttribute('aria-label',check[1]===' '?'Unchecked':'Checked');el.append(icon);const t=document.createElement('span');inline(t,check[2]);el.append(t);out.append(el);continue}
 const heading=line.match(/^(#{1,6})\s+(.+)$/);const el=document.createElement(heading?'h'+Math.min(heading[1].length+2,6):'div');inline(el,heading?heading[2]:line);out.append(el)
 }if(sources.size){const details=document.createElement('details');details.className='orahSources';const summary=document.createElement('summary');const thumb=document.createElement('span');thumb.className='sourceThumb';thumb.textContent='🌐';summary.append(thumb,document.createTextNode(' Sources · '+sources.size));details.append(summary);for(const url of sources.values()){const link=document.createElement('a');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';const tile=document.createElement('span');tile.className='sourceThumb';tile.textContent=url.hostname.replace(/^www\./,'').slice(0,1).toUpperCase();const label=document.createElement('span');label.textContent=url.hostname;link.append(tile,label);details.append(link)}out.append(details)}a.content.replaceChildren(out)
}
function resumeActions(a,m,prompt){const wrap=document.createElement('div');wrap.className='actions';for(const name of (m.content?['Continue','Retry']:['Retry'])){const b=document.createElement('button');b.type='button';b.textContent=name;b.onclick=()=>{if(controller)return;$('message').value=name==='Retry'?prompt:('Continue the previous answer without repeating it. Original request: '+prompt.slice(0,700)+'\nLast generated text: '+m.content.slice(-900)).slice(0,2000);$('send').requestSubmit()};wrap.append(b)}a.row.append(wrap)}
function render(){$('messages').replaceChildren();$('welcome').hidden=!!current?.messages.length;for(let i=0;i<(current?.messages.length||0);i++){const m=current.messages[i];let a=add(m.role,m.content,m.model,m.images||[],m.ts,m.attachments||[]);if(m.setup)renderSetup(a,m);messageActions(a,m,i);if(m.role==='assistant'){formatAnswer(a);actions(a);if(m.interrupted){const i=current.messages.indexOf(m);resumeActions(a,m,current.messages.slice(0,i).reverse().find(x=>x.role==='user')?.content||'Continue')}}}list();requestAnimationFrame(()=>{const pane=$('chat');pane.scrollTop=pane.scrollHeight})}
$('newChat').onclick=newChat;function closeSidebar(){$('sidebar').classList.remove('open');$('sidebarBackdrop').hidden=true;$('menu').setAttribute('aria-expanded','false')}
$('menu').onclick=()=>{if($('sidebar').classList.contains('open'))closeSidebar();else{$('sidebar').classList.add('open');$('sidebarBackdrop').hidden=false;$('menu').setAttribute('aria-expanded','true')}};
$('sidebarBackdrop').onclick=closeSidebar;$('closeSidebar').onclick=closeSidebar;document.addEventListener('keydown',e=>{if(e.key==='Escape')closeSidebar()});
$('filter').oninput=list;
$('settings').onclick=()=>{closeSidebar();$('settingsDialog').showModal()};$('closeSettings').onclick=()=>$('settingsDialog').close();
$('remember').checked=remember;if(legacySavedChats&&$('rememberNote'))$('rememberNote').textContent='Your previously saved chats were kept and loaded. Automatic saving is now opt-in and currently off, so new messages will not be saved until you turn it on. Turning saving on saves chat text only and removes previously saved images from the saved copy; turning saving off deletes the saved browser copy.';
$('remember').onchange=()=>{remember=$('remember').checked;try{localStorage.setItem('orah-remember',remember?'1':'0');if(!remember){localStorage.removeItem('orah-chats');localStorage.removeItem('orah-active');for(const k of Object.keys(localStorage))if(k.startsWith('orah-draft-'))localStorage.removeItem(k);status('Automatic saving off · saved browser copy deleted; chats remain in this tab until refresh')}}catch{}if(remember){save();status('Automatic saving on · chat text saved in this browser; images and background data are not saved')}};
const webSearchToggle=$('webSearch');if(webSearchToggle){webSearchToggle.checked=webSearchPref===true;webSearchToggle.onchange=()=>{webSearchPref=webSearchToggle.checked;try{localStorage.setItem('orah-web-search',webSearchPref?'1':'0')}catch{}updateWebIndicator();status(webSearchPref?'Web search on · factual prompts may query public web sources':'Web search off · prompts will not be sent to web search')}}updateWebIndicator();
$('clear').onclick=()=>{if(controller)return;if(confirm('Clear all local conversations?')){chats=[];current=null;try{localStorage.removeItem('orah-chats');localStorage.removeItem('orah-active')}catch{}save();render()}};
$('theme').onchange=()=>document.body.classList.toggle('light',$('theme').value==='light');
$('export').onclick=()=>{if(!current)return status('No conversation to export');downloadChat(current,'md')};
document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{$('message').value=b.dataset.prompt;$('message').focus()});
const attIcons={image:'🖼️',svg:'🖼️',audio:'🎵',video:'🎬',pdf:'📕',docx:'📘',doc:'📘',xlsx:'📗',xls:'📗',csv:'📗',pptx:'📙',ppt:'📙',zip:'🗜️',tar:'🗜️',gzip:'🗜️',eml:'✉️',html:'🌐',text:'📄'};
function fmtSize(n){return n<1024?n+' B':n<1048576?Math.round(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'}
function attChip(a,removable){
 const chip=document.createElement('div');chip.className='attChip';
 const icon=document.createElement('span');icon.textContent=attIcons[a.kind]||'📎';chip.append(icon);
 const meta=document.createElement('span');meta.className='attMeta';
 const nm=document.createElement('strong');nm.textContent=a.name;meta.append(nm);
 const sub=document.createElement('small');
 sub.textContent=fmtSize(a.size||0)+' · '+(a.status==='extracted'?'AI can read it ✓':a.status==='preview-only'?'preview only':a.status==='failed'?'failed':'stored')+(a.note?' · '+a.note:'');
 meta.append(sub);chip.append(meta);
 const src=a.localUrl||a.preview;
 if(src&&a.kind==='image'){const img=document.createElement('img');img.src=src;img.alt=a.name;img.className='attThumb';chip.prepend(img)}
 if(src&&(a.kind==='video'||a.kind==='audio')){const v=document.createElement(a.kind);v.src=src;v.controls=true;v.preload='metadata';v.className='attMedia';chip.append(v)}
 if(a.preview){const link=document.createElement('a');link.href=a.preview;link.target='_blank';link.rel='noopener';link.textContent='Open';chip.append(link)}
 if(removable){const x=document.createElement('button');x.type='button';x.textContent='✕';x.setAttribute('aria-label','Remove '+a.name);x.onclick=()=>{files=files.filter(f=>f!==a);if(a.localUrl)URL.revokeObjectURL(a.localUrl);showAttachments()};chip.append(x)}
 return chip;
}
function showAttachments(){
 const out=$('attachment');out.replaceChildren();out.hidden=!images.length&&!files.length;
 for(const f of files){
  const chip=attChip(f,true);
  if(f.uploading){const bar=document.createElement('progress');bar.max=100;bar.value=f.progress||0;chip.append(bar)}
  out.append(chip);
 }
 if(images.length){const note=document.createElement('small');note.textContent=images.length+' image(s) also sent to vision';out.append(note)}
}
async function compress(file){if(file.size>25000000)throw Error('Image exceeds 25 MB');const url=URL.createObjectURL(file);try{const img=new Image();img.src=url;await img.decode();const scale=Math.min(1,1024/Math.max(img.width,img.height));const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale));const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);return canvas.toDataURL('image/jpeg',.72)}finally{URL.revokeObjectURL(url)}}
function uploadOne(file,entry){
 return new Promise((resolve,reject)=>{
  const xhr=new XMLHttpRequest();xhr.open('POST','/account/attachments');
  xhr.setRequestHeader('X-Filename',encodeURIComponent(file.name));
  xhr.setRequestHeader('X-Orah-Request','1');
  xhr.setRequestHeader('Content-Type',file.type||'application/octet-stream');
  xhr.upload.onprogress=e=>{if(e.lengthComputable){entry.progress=Math.round(e.loaded/e.total*100);showAttachments()}};
  xhr.onload=()=>{try{const d=JSON.parse(xhr.responseText);if(xhr.status>=200&&xhr.status<300)resolve(d);else reject(Error(d.error||('Upload failed '+xhr.status)))}catch{reject(Error('Upload failed'))}};
  xhr.onerror=()=>reject(Error('Upload network error'));
  xhr.send(file);
 });
}
async function addFiles(list){
 if(controller)return;
 for(const f of list){
  if(files.length>=20){status('Maximum 20 attachments per message');break}
  const entry={name:f.name,size:f.size,kind:'binary',status:'uploading',note:'',uploading:true,progress:0,localUrl:URL.createObjectURL(f)};
  files.push(entry);showAttachments();
  try{
   if(f.type.startsWith('image/')&&images.length<2){
    try{const src=await compress(f);if(src.length<=1000023)images.push(src)}catch{}
   }
   const d=await uploadOne(f,entry);
   Object.assign(entry,d,{uploading:false});
   status(d.status==='extracted'?('Attached: '+d.name+' — '+(d.note||'AI can read it')):('Attached: '+d.name+' ('+d.status+(d.note?': '+d.note:'')+')'));
  }catch(e){
   entry.status='failed';entry.note=e.message;entry.uploading=false;status(e.message);
  }
  showAttachments();
 }
}
$('attach').onclick=()=>$('file').click();
$('file').onchange=async()=>{await addFiles([...$('file').files]);$('file').value=''};
document.addEventListener('dragover',e=>{if(e.dataTransfer?.types?.includes('Files')){e.preventDefault();document.body.classList.add('dropping')}});
document.addEventListener('dragleave',e=>{if(!e.relatedTarget)document.body.classList.remove('dropping')});
document.addEventListener('drop',e=>{document.body.classList.remove('dropping');if(e.dataTransfer?.files?.length){e.preventDefault();addFiles([...e.dataTransfer.files])}});
document.addEventListener('paste',e=>{const fs=[...(e.clipboardData?.files||[])];if(fs.length){e.preventDefault();addFiles(fs)}});

let Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;let voiceRec=null;if(Recognition){$('voice').hidden=false;$('voice').onclick=()=>{if(voiceRec){voiceRec.stop();return}let r=new Recognition();voiceRec=r;r.lang=navigator.language||'en-AU';r.interimResults=true;r.continuous=false;const base=$('message').value;r.onresult=e=>{let t='';for(const res of e.results)t+=res[0].transcript;$('message').value=(base?base+' ':'')+t;updateComposer()};r.onerror=()=>status('Voice unavailable — check microphone permission');r.onend=()=>{voiceRec=null;$('voice').classList.remove('reactionOn');status('Voice input ready')};$('voice').classList.add('reactionOn');status('Listening… tap microphone to stop');r.start()}};
const orahModes={auto:'Automatic'};
function orahTimeout(ms){const c=new AbortController();setTimeout(()=>c.abort(),ms);return c.signal}
async function refreshModels(){
 try{
  const r=await fetch('/account/models',{cache:'no-store',signal:orahTimeout(8000)});if(!r.ok)throw Error();
  const j=await r.json(),p=j.providers||{},select=$('model'),prev=select?.value||'auto';
  const label=(p.online&&p.model_count)||p.fallback_ready?'Automatic · Ready':p.fallback_installed?'Automatic · Memory guard':'Automatic · AI offline';
  const options=[new Option(label,'auto')].concat((j.installed||[]).map(m=>new Option(brandedModel(m),m)));
  if(select){select.replaceChildren(...options);if(options.some(o=>o.value===prev))select.value=prev}
  const connection=$('online');if(connection){connection.title=(p.online||p.fallback_ready)?'OrahAI connected':p.fallback_installed?'Memory guard active':'AI engines offline';connection.setAttribute('aria-label',connection.title);}
  if(!controller)status(p.online&&p.model_count?'OrahAI connected':p.fallback_ready?'OrahAI connected · fallback ready':p.fallback_installed?'OrahAI paused to protect OrahDEX':'AI offline');
 }catch(e){if(!controller)status('AI connection unavailable · retrying');}
}
const modelSelect=$('model');if(modelSelect){modelSelect.replaceChildren(new Option('Automatic · Checking AI','auto'));modelSelect.onchange=()=>{$('mode').value='auto'}}
$('mode').onchange=()=>{$('mode').value='auto'};
setTimeout(refreshModels,0);setInterval(refreshModels,10000);
$('stop').onclick=()=>controller?.abort();$('message').onkeydown=null;
function deviceClockAnswer(prompt, now=new Date()){
 const q=prompt.toLowerCase().replace(/[’‘]/g,"'").replace(/[.!?]+$/,'').trim();
 const time=/^(?:what(?:'s| is) (?:the |current |local )?time(?: now)?|(?:current|local) time|time now|tell me the time)$/i.test(q);
 const date=/^(?:what(?:'s| is) (?:the |today's |current )?date(?: today)?|what day is it(?: today)?|today's date|current date)$/i.test(q);
 if(!time&&!date)return null;
 const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
 const day=new Intl.DateTimeFormat(undefined,{weekday:'long',year:'numeric',month:'long',day:'numeric'}).format(now);
 const clock=new Intl.DateTimeFormat(undefined,{hour:'numeric',minute:'2-digit',second:'2-digit',timeZoneName:'short'}).format(now);
 return (time?'The current local time is '+clock+'.\n'+day: 'Today is '+day+'.')+'\nTimezone: '+zone+'\nSource: your device clock.';
}
$('send').onsubmit=async e=>{e.preventDefault();if(controller)return;if(files.some(f=>f.uploading)){status('Wait for uploads to finish');return}let text=$('message').value.trim();if(!text&&!files.length&&!images.length)return;if(!files.length&&!images.length&&/^(?:please\s+)?(?:connect|add|setup|set up|configure|open)\s+(?:to\s+)?(?:mcp\s+github|github\s+mcp)(?:\s+server)?[.!?]*$/i.test(text)){const i=savedMcp.findIndex(x=>x.url==='https://api.githubcopilot.com/mcp/');renderMcpList(i>=0?'saved:'+i:'custom');loadMcp();if(i<0){$('mcpName').value='GitHub';$('mcpUrl').value='https://api.githubcopilot.com/mcp/';document.querySelector('input[name=mcpAuth][value="bearer"]').checked=true;syncMcpAuth()}$('message').value='';$('mcpDialog').showModal();status('GitHub MCP: authorize and connect in settings');return;}if(!files.length&&!images.length&&/^(?:please\s+)?(?:@?termux\s+(?:update|upgrade)|(?:update|upgrade)\s+(?:my\s+)?termux)(?:\s+(?:for me|please))*[.!?]*$/i.test(text)){await upgradeChat(text);return}if(!files.length&&!images.length){const answer=deviceClockAnswer(text);if(answer){if(!current){current={id:crypto.randomUUID(),title:text.slice(0,45),messages:[]};chats.unshift(current)}current.messages.push({role:'user',content:text},{role:'assistant',model:'Device clock',content:answer});$('message').value='';save();render();status('Ready');return}}if(!files.length&&!images.length&&/\binstall\b/i.test(text)&&/\btermux\b/i.test(text)&&!/\b(how to|how do|explain|tutorial)\b/i.test(text)){const allowed=['jq','tree','ripgrep','nano','file','nodejs-lts','git','python','curl','openssh','wget','termux-services','zip','unzip','nginx'];const target=text.match(/\binstall\s+([a-z0-9-]+)/i)?.[1]?.toLowerCase();if(allowed.includes(target)){await installChat('@termux install '+target);return}if(!current){current={id:crypto.randomUUID(),title:text.slice(0,45),messages:[]};chats.unshift(current)}current.messages.push({role:'user',content:text},{role:'assistant',model:'Termux action router',content:target&&target!=='it'?'Installation target is not in the approved package list: '+target+'. No command executed.':'Which package should I install? Please provide its exact name. No command executed.'});$('message').value='';save();render();status('Ready');return}if(!files.length&&!images.length){const data=explicitGraph(text);if(data){directGraph(text,data);return}}if(!files.length&&!images.length&&/^(?:please\s+)?(?:where (?:is|are)|show|make|create|draw|generate|give me|display|add|convert)\b/i.test(text)&&/\b(chart|graph|plot)\b/i.test(text)){const last=current?.messages.slice().reverse().find(m=>m.role==='assistant');const rows=(last?.content||'').split('\n').filter(l=>/^\|/.test(l)).map(l=>l.split('|').slice(1,-1).map(x=>x.trim())).filter(c=>c.length===2&&/^\d+(?:,\d{3})*(?:\.\d+)?$/.test(c[1]));if(rows.length>=2&&last.model==='Graph Engine'){directGraph(text,rows.map(c=>[c[0],Number(c[1].replace(/,/g,''))]));return}if(!current){current={id:crypto.randomUUID(),title:text.slice(0,45),messages:[]};chats.unshift(current)}current.messages.push({role:'user',content:text},{role:'assistant',model:'Graph Engine',content:'I need comparable numeric values for this chart. Please name the topic and supply category values or a source table, or explicitly ask me to search the web for it. I will not reuse earlier messages as a search query or invent numbers.'});$('message').value='';save();render();status('Ready');return}if(!files.length&&!images.length&&/\b(?:crypto(?:currenc(?:y|ies))?|coins?)\b/i.test(text)&&/\b(?:chart|graph|top)\b/i.test(text)&&!/\b(?:historical|history|portfolio|yesterday|last year|forecast|predict)\b/i.test(text)){await marketChart(text);return}if(!files.length&&!images.length){const recent=(current?.messages||[]).slice(-6);const termuxContext=recent.some(m=>/Termux MCP|MCP connection diagnostic|Termux action router/i.test(m.model||'')||m.role==='user'&&/\btermux\b/i.test(m.content));if(termuxContext&&/^(?:please\s+)?(?:connection details|connection status|check connection|retest|deep audit|full audit|audit all|audit|system status|ping|battery|storage)[.!?]*$/i.test(text)){if(/audit|system status|battery|storage/i.test(text)&&await termuxAccess()){await termuxChat('@termux '+(/battery/i.test(text)?'battery':/storage/i.test(text)?'storage':'audit all'));return}await publicTermuxCheck(text);return}}if(!files.length&&!images.length&&termuxConnectionIntent(text)){await publicTermuxCheck(text);return}if(!files.length&&!images.length&&termuxInstallIntent(text)){await installChat(text);return}if(!files.length&&!images.length&&/^(?:@termux\s+)?(?:install\b|pkg\s+install\b)/i.test(text)&&(/termux/i.test(text)||/^pkg\s+install/i.test(text))){await installChat(text);return}if(!files.length&&!images.length&&/^(?:@?(?:termux|turmux|termx)\s+(?:audit(?: all)?|status|health|ping|battery|storage)|(?:audit|check)\s+(?:my\s+)?(?:termux|turmux|termx)(?:\s+system)?)[.!?]?$/i.test(text)){const q=text.replace(/[.!?]+$/,'').match(/\b(audit(?: all)?|status|health|ping|battery|storage)\b/i);await termuxChat('@termux '+(q?q[0]:'audit'));return}if(!files.length&&!images.length&&/^@termux\b/i.test(text)){await termuxChat(text);return}if(!files.length&&!images.length&&growthIntent(text)){await showGrowthStatus(text);return}if(!files.length&&!images.length){const cmd=chatCommand(text);if(cmd){handleChatCommand(cmd);return}}const web=webSearchAllowedFor(text);if(web.blocked){status('Web search is off in Settings → Data controls · turn it on, or remove the web-search request');return}let sentImages=images.slice();let sentFiles=files.filter(f=>f.id&&f.status!=='failed');let prompt=text||(sentFiles.length?'Analyse the attached file(s): '+sentFiles.map(f=>f.name).join(', '):'Describe the attached images');if(prompt.length>12000){status('Message exceeds 12000 characters. Split it into parts.');return}if(!current){current={id:crypto.randomUUID(),title:window.__orahPrivate?'Private Chat':(text||sentFiles[0]?.name||'Attachment').slice(0,45),messages:[],private:!!window.__orahPrivate};chats.unshift(current)}let history=current.messages.slice(-8).map(m=>({role:m.role,content:m.content.slice(-12000)}));let b=e.target.querySelector('[type=submit]');controller=new AbortController();chatDeletedWhileProcessing=false;b.disabled=true;$('stop').hidden=false;status(web.allowed?'Thinking · web search allowed for this message; a query may go to public sources':'Thinking · web search off for this message');add('user',prompt,'',sentImages,Date.now(),sentFiles);let a=add('assistant','');let pending={role:'assistant',content:'',model:'',interrupted:true};current.messages.push({role:'user',content:prompt,images:sentImages,attachments:sentFiles.map(f=>({id:f.id,name:f.name,kind:f.kind,size:f.size,status:f.status,note:f.note,preview:f.preview}))},pending);save();list();$('message').value='';files=[];images=[];$('attachment').hidden=true;
let failed=false,model='',segments=0,continuous=!sentImages.length&&shouldContinue(prompt),requestedMode='auto',requestedModel=$('model')?.value||'auto';
try{
 while(!controller.signal.aborted){
  const follow=segments>0;
  let payload={attachment_ids:follow?[]:sentFiles.map(f=>f.id),message:follow?'Continue with NEW material from the last sentence, progressing the plot or task. Do not repeat or recap. Segment '+(segments+1)+'. Original request: '+prompt:prompt,mode:requestedMode==='agent'?'reason':requestedMode,agent:requestedMode==='agent',model:requestedModel,images:follow?[]:sentImages.map(x=>x.split(',')[1]),history:follow?[{role:'user',content:prompt},{role:'assistant',content:a.content.textContent.slice(-2000)}]:history,continuous,web_search:web.allowed};
  const key=Array.from(crypto.getRandomValues(new Uint8Array(32)),x=>x.toString(16).padStart(2,'0')).join('');
  pending.backgroundKey=key;pending.backgroundBase=pending.content;save();
  let offset=0,done=false,started=false,restarts=0,segmentText='';
  async function bg(action,data){const r=await fetch('/account/background-'+action,{method:'POST',headers:orahHeaders({'Content-Type':'application/json'}),credentials:'same-origin',body:JSON.stringify({key,...data})});if(!r.ok)throw Error('Background HTTP '+r.status);return r.json()}
  const stop=()=>{bg('stop',{}).catch(()=>{})};controller.signal.addEventListener('abort',stop,{once:true});
  while(!controller.signal.aborted){
   let result;
   try{result=await bg(started?'poll':'start',started?{offset}:{payload,offset});started=true}catch(e){if(/HTTP 404/.test(e.message)&&started&&restarts<3){restarts++;started=false;offset=0;if(segmentText.trim())payload={...payload,attachment_ids:[],images:[],message:'Continue with NEW material from the last sentence, progressing the plot or task. Do not repeat or recap. Original request: '+prompt,history:[{role:'user',content:prompt},{role:'assistant',content:segmentText.slice(-2000)}]};status('Reconnecting — resuming generation…');continue}if(/HTTP (429|503)/.test(e.message)){status('AI busy — queued, waiting your turn…');await new Promise(r=>setTimeout(r,3000));continue}if(/HTTP (400|403)/.test(e.message))throw e;status('Reconnecting to background generation…');await new Promise(r=>setTimeout(r,2500));continue}
   for(const z of result.events){offset++;if(z.model){model=z.model;a.label.textContent='OrahAI · '+(brandedModel(model))}if(z.phase)status(publicLabel(z.phase));if(z.delta){segmentText+=z.delta;a.content.textContent+=z.delta;pending.content=a.content.textContent;pending.model=model;scheduleSave();const pane=$('chat');if(pane.scrollHeight-pane.scrollTop-pane.clientHeight<240)pane.scrollTop=pane.scrollHeight}if(z.error)throw Error(z.error);if(z.done){if(!pending.content.trim())throw Error('Model returned no answer');done=true}}
   if(result.finished)break;
   await new Promise(r=>setTimeout(r,1000));
  }
  controller.signal.removeEventListener('abort',stop);
  if(!done)throw Error('Response interrupted');
  delete pending.backgroundKey;delete pending.backgroundBase;save();
  segments++;
  if(!continuous)break;
  if(segments>=200){status('Safety pause after 200 segments; send Continue to resume');break}
  a.content.textContent+='\n\n';pending.content=a.content.textContent;save();status('Continuing automatically · segment '+(segments+1));await new Promise(r=>setTimeout(r,800));
 }
}catch(e){failed=true;status(chatDeletedWhileProcessing?'Chat deleted':e.name==='AbortError'?'Stopped by you':'Response interrupted — use Continue or Retry');if(!a.content.textContent){a.content.textContent=e.name==='AbortError'?'Stopped':e.message;pending.content=a.content.textContent;if(!chatDeletedWhileProcessing)$('message').value=text}}
finally{delete pending.backgroundKey;delete pending.backgroundBase;if(pending.content.trim()){pending.model=sentImages.length?'Orah Prism':(brandedModel(model));actions(a)}pending.interrupted=failed||controller.signal.aborted||segments===0;if(pending.interrupted)resumeActions(a,pending,prompt);if(pending.content)formatAnswer(a);save();list();if(controller.signal.aborted)status(chatDeletedWhileProcessing?'Chat deleted':'Stopped by you');else if(!failed&&!continuous&&segments>0)status('Ready');chatDeletedWhileProcessing=false;controller=null;b.disabled=false;$('stop').hidden=true}};

render();
async function recoverBackground(){
 const m=current?.messages.find(x=>x.backgroundKey);if(!m||controller)return;
 const key=m.backgroundKey,base=m.backgroundBase||'',b=$('send').querySelector('[type=submit]');
 controller=new AbortController();b.disabled=true;$('stop').hidden=false;
 const call=async(action,data={})=>{const r=await fetch('/account/background-'+action,{method:'POST',headers:orahHeaders({'Content-Type':'application/json'}),credentials:'same-origin',body:JSON.stringify({key,...data})});if(!r.ok)throw Error('HTTP '+r.status);return r.json()};
 controller.signal.addEventListener('abort',()=>call('stop').catch(()=>{}),{once:true});
 let failures=0,finished=false;
 try{while(!controller.signal.aborted){
 let r;try{r=await call('poll',{offset:0});failures=0}catch(e){if(++failures>=12||/HTTP (400|403|404)/.test(e.message))throw e;status('Reconnecting to background generation…');await new Promise(resolve=>setTimeout(resolve,2500));continue}
 m.content=base+r.events.map(z=>z.delta||'').join('');m.model=r.events.find(z=>z.model)?.model||m.model;
 const err=r.events.find(z=>z.error);save();render();status(r.events.filter(z=>z.phase).at(-1)?.phase||'Generating in background…');
 if(err)throw Error(err.error);if(r.finished){finished=r.events.some(z=>z.done)&&!!m.content.trim();break}
 await new Promise(r=>setTimeout(r,1500));
 }}catch(e){status('Background recovery interrupted: '+e.message)}
 finally{const stopped=controller.signal.aborted;m.interrupted=!finished;delete m.backgroundKey;delete m.backgroundBase;save();controller=null;b.disabled=false;$('stop').hidden=true;render();status(chatDeletedWhileProcessing?'Chat deleted':stopped?'Stopped by you':finished?'Ready':'Response interrupted — use Retry');chatDeletedWhileProcessing=false}
}
recoverBackground();
if('serviceWorker'in navigator){let swReloaded=false;navigator.serviceWorker.addEventListener('controllerchange',()=>{if(swReloaded||sessionStorage.getItem('orah-sw-v11'))return;swReloaded=true;sessionStorage.setItem('orah-sw-v11','1');location.reload()});navigator.serviceWorker.register('/sw.js?v=11').then(r=>r.update()).catch(()=>{})}
let mcpSession='',mcpProtocol='2025-03-26',mcpCounter=0;
async function rpc(url,method,params={},token='',session=''){
 const sameOrigin=url.startsWith('/');let headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream'};if(sameOrigin)headers['X-Orah-Request']='1';if(token)headers.Authorization='Bearer '+token;if(session)headers['Mcp-Session-Id']=session;if(method!=='initialize')headers['MCP-Protocol-Version']=mcpProtocol;
 let body={jsonrpc:'2.0',method,params};if(!method.startsWith('notifications/'))body.id=++mcpCounter;
 const r=await fetch(url,{method:'POST',headers,body:JSON.stringify(body),credentials:sameOrigin?'same-origin':'omit',redirect:'error',signal:orahTimeout(12000)});if(!r.ok)throw Error('HTTP '+r.status);if(r.status===202||r.status===204)return {};
 const raw=await r.text();let data;if(r.headers.get('Content-Type')?.includes('text/event-stream')){for(const l of raw.split('\n'))if(l.startsWith('data:')){try{const o=JSON.parse(l.slice(5));if(o.id===body.id)data=o}catch{}}}else data=JSON.parse(raw);if(!data||data.error)throw Error(data?.error?.message||'Invalid MCP response');return {result:data.result,session:r.headers.get('Mcp-Session-Id')||session}
}
async function discover(url,token=''){const init=await rpc(url,'initialize',{protocolVersion:'2025-03-26',capabilities:{},clientInfo:{name:'OrahAI',version:'1.0'}},token);mcpProtocol=init.result.protocolVersion||'2025-03-26';await rpc(url,'notifications/initialized',{},token,init.session);const x=await rpc(url,'tools/list',{},token,init.session);return x.result.tools||[]}
async function defaultMcp(){try{const t=await discover('/mcp');$('defaultMcp').textContent='Built-in OrahAI MCP · Connected · '+t.length+' tool(s)'}catch{$('defaultMcp').textContent='Built-in MCP · Unavailable'}}
$('mcpSettings').onclick=()=>{closeSidebar();$('mcpDialog').showModal();defaultMcp()};$('closeMcp').onclick=()=>{$('mcpToken').value='';$('mcpDialog').close()};$('mcpTest').onclick=async()=>{$('mcpStatus').textContent='Testing connection…';await defaultMcp();$('mcpConnect').click()};
const termuxEndpoint='https://mcp.orahdex.site/mcp';
let termuxTrusted=false,termuxDisconnected=false;
async function restoreDevice(){try{const r=await fetch('/account/device-status',{method:'POST',headers:orahHeaders(),credentials:'same-origin',cache:'no-store'});if(r.ok&&(await r.json()).connected){termuxTrusted=true;if($('mcpPreset').value==='termux'){$('mcpToken').value='';$('mcpAuthNote').textContent='Trusted device · authenticated by cookie, no token sent';const tools=await discover('/account/termux-mcp','');showMcpTools(tools);$('mcpStatus').textContent='Connected · '+tools.length+' tools discovered'}}}catch{}}
try{sessionStorage.removeItem('orah-termux-session')}catch{}
async function termuxAccess(){if(termuxDisconnected)return null;try{const r=await fetch('/account/device-status',{method:'POST',headers:orahHeaders(),credentials:'same-origin',cache:'no-store'});if(r.ok&&(await r.json()).connected){termuxTrusted=true;return{trusted:true,token:''}}}catch{}termuxTrusted=false;const entered=$('mcpPreset').value==='termux'?$('mcpToken').value.trim():'';return entered?{trusted:false,token:entered}:null}
function termuxHeaders(access,extra={}){const h=orahHeaders(extra);if(access?.token)h.Authorization='Bearer '+access.token;return h}

const mcpListKey='orah-mcp-connections-v1';
let savedMcp=[];
try{const parsed=JSON.parse(localStorage.getItem(mcpListKey)||'[]');if(Array.isArray(parsed))savedMcp=parsed.filter(x=>x&&typeof x.url==='string'&&typeof x.name==='string');const old=localStorage.getItem('orah-custom-mcp');if(old&&old!==termuxEndpoint&&!savedMcp.some(x=>x.url===old)){const u=new URL(old);if(u.protocol==='https:'&&!u.username&&!u.password)savedMcp.push({url:u.href,name:u.hostname==='api.githubcopilot.com'?'GitHub':u.hostname,auth:'bearer'})}}catch{}
const mcpSessions=new Map();
function persistMcp(){try{localStorage.setItem(mcpListKey,JSON.stringify(savedMcp));localStorage.removeItem('orah-custom-mcp')}catch{}}
function renderMcpList(selected='termux'){const p=$('mcpPreset');p.replaceChildren(new Option('Termux · built-in','termux'));savedMcp.forEach((x,i)=>p.add(new Option(x.name,'saved:'+i)));p.add(new Option('+ Add custom MCP server','custom'));p.value=selected;if(!p.value)p.value='termux'}
function currentMcp(){const v=$('mcpPreset').value;return v.startsWith('saved:')?savedMcp[Number(v.slice(6))]:null}
function showMcpTools(tools){$('mcpTools').replaceChildren();for(const t of tools){const x=document.createElement('p');x.textContent=t.name+' — '+(t.description||'');$('mcpTools').append(x)}}
function loadMcp(){const v=$('mcpPreset').value,x=currentMcp(),built=v==='termux';$('mcpNameLabel').hidden=built;$('mcpName').value=x?.name||'';$('mcpUrl').value=built?termuxEndpoint:x?.url||'';$('mcpUrl').readOnly=built;$('mcpRemove').hidden=!x;const session=x&&mcpSessions.get(x.url);$('mcpToken').value='';const mode=x?.auth==='none'?'none':'bearer';document.querySelector('input[name=mcpAuth][value="'+mode+'"]').checked=true;syncMcpAuth();showMcpTools(session?.tools||[]);$('mcpStatus').textContent=session?'Connected · '+session.tools.length+' tools discovered':x?'Saved · reconnect to discover tools':'Not tested'}
renderMcpList(savedMcp.length?'saved:0':'termux');persistMcp();loadMcp();
$('mcpPreset').onchange=loadMcp;
$('mcpConnect').onclick=async()=>{const b=$('mcpConnect'),p=$('mcpPreset');b.disabled=true;p.disabled=true;try{const built=p.value==='termux',old=currentMcp(),auth=document.querySelector('input[name=mcpAuth]:checked').value,token=auth==='bearer'?$('mcpToken').value.trim():'';if(auth==='oauth')throw Error('OAuth unavailable');if(auth==='bearer'&&!token&&!(built&&(termuxTrusted||await termuxAccess())))throw Error('Enter a bearer token or select No authentication');const u=new URL(built?termuxEndpoint:$('mcpUrl').value.trim());if(u.protocol!=='https:'||u.username||u.password)throw Error('Enter a valid HTTPS endpoint');$('mcpStatus').textContent='Connecting…';const tools=await discover(built?'/account/termux-mcp':u.href,token);if(built){if(token){const r=await fetch('/account/device-login',{method:'POST',headers:orahHeaders({Authorization:'Bearer '+token}),credentials:'same-origin'});if(!r.ok)throw Error('Trusted device registration failed')}if(token||auth==='bearer'){termuxTrusted=true;termuxDisconnected=false}}else{const name=$('mcpName').value.trim()||(u.hostname==='api.githubcopilot.com'?'GitHub':u.hostname);const entry={name,url:u.href,auth};let i=old?savedMcp.indexOf(old):savedMcp.findIndex(x=>x.url===u.href);if(i<0)i=savedMcp.length;if(old&&old.url!==u.href)mcpSessions.delete(old.url);savedMcp[i]=entry;mcpSessions.set(u.href,{token,tools});persistMcp();renderMcpList('saved:'+i);loadMcp()}showMcpTools(tools);$('mcpStatus').textContent='Connected · '+tools.length+' tools discovered';$('mcpAuthNote').textContent=built?'Trusted device · authenticated by cookie, no token sent':token?'Authenticated tool discovery succeeded':'Tool discovery succeeded'}catch(e){$('mcpStatus').textContent='Connection failed: '+e.message}finally{$('mcpToken').value='';b.disabled=false;p.disabled=false}};
$('mcpDisconnect').onclick=async()=>{const x=currentMcp();if(x)mcpSessions.delete(x.url);if($('mcpPreset').value==='termux'){const r=await fetch('/account/device-logout',{method:'POST',headers:orahHeaders(),credentials:'same-origin'});if(!r.ok){$('mcpStatus').textContent='Disconnect failed; retry';return}termuxTrusted=false;termuxDisconnected=true;try{sessionStorage.removeItem('orah-termux-session')}catch{}}$('mcpToken').value='';showMcpTools([]);$('mcpStatus').textContent='Disconnected · saved configuration retained'};
$('mcpRemove').onclick=()=>{const x=currentMcp();if(!x||!confirm('Remove '+x.name+'?'))return;mcpSessions.delete(x.url);savedMcp=savedMcp.filter(y=>y!==x);persistMcp();renderMcpList('custom');loadMcp()};

defaultMcp();restoreDevice();

async function termuxChat(prompt){
 if(controller)return;
 const access=await termuxAccess();
 if(!access){await publicTermuxCheck(prompt);return}
 const q=prompt.replace(/^@termux\s*/i,'').trim().toLowerCase();
 const names=/^(audit(?: all)?|status|health|check(?: connection)?)$/.test(q)?['ping','server_status','get_battery_status','get_storage_info']:q==='ping'?['ping']:q==='battery'?['get_battery_status']:q==='storage'?['get_storage_info']:[];
 if(!names.length){status('Supported Termux commands: audit all, status, ping, battery, storage');return}
 if(!current){current={id:crypto.randomUUID(),title:prompt.slice(0,45),messages:[]};chats.unshift(current)}
 controller=new AbortController();const send=$('send').querySelector('[type=submit]');send.disabled=true;
 $('message').value='';add('user',prompt);let entry={role:'assistant',content:'',model:'Termux MCP'};current.messages.push({role:'user',content:prompt},entry);const a=add('assistant','',entry.model);save();status('Running authenticated read-only audit…');
 try{const url='/account/termux-mcp';const init=await rpc(url,'initialize',{protocolVersion:'2025-03-26',capabilities:{},clientInfo:{name:'OrahAI',version:'1'}},access.token);mcpProtocol=init.result.protocolVersion;await rpc(url,'notifications/initialized',{},access.token,init.session);for(const name of names){status('Checking '+name+'…');try{const r=await rpc(url,'tools/call',{name,arguments:{}},access.token,init.session);let parts=r.result?.content||[];entry.content+=name+': '+(r.result?.isError?'Tool returned error: ':'')+parts.filter(x=>x.type==='text').map(x=>x.text).join('\n')+'\n\n'}catch(e){entry.content+=name+': '+e.message+'\n\n'}a.content.textContent=entry.content;save()}status('Audit finished; see individual results')}catch(e){entry.content+='Connection failed: '+e.message;a.content.textContent=entry.content;status('Audit failed')}finally{actions(a);save();list();controller=null;send.disabled=false;$('chat').scrollTop=$('chat').scrollHeight}
}

function termuxInstallIntent(q){if(/^(?:run on termux|termux setup|setup termux|install development tools)$/i.test(q.trim()))return true;return /^(?:@?termux\s+(?:pkg\s+)?install\b|(?:pkg\s+)?install\b.*\btermux\b)/i.test(q.trim())}
async function installChat(prompt){
 if(!/^(?:@?termux\s+)?(?:pkg\s+)?install\s+(jq|tree|ripgrep|nano|file|nodejs-lts|git|python|curl|openssh|wget|termux-services|zip|unzip|nginx)(?:\s+on\s+termux)?$/i.test(prompt))return setupChat(prompt);
 const m=prompt.match(/^(?:@?termux\s+)?(?:pkg\s+)?install\s+([a-z0-9-]+)(?:\s+on\s+termux)?$/i);
 if(!m||!['jq','tree','ripgrep','nano','file','nodejs-lts','git','python','curl','openssh','wget','termux-services','zip','unzip','nginx'].includes(m[1].toLowerCase())){
 if(!current){current={id:crypto.randomUUID(),title:'Termux package installation',messages:[]};chats.unshift(current)}
 const answer='Termux is already installed on your device. Choose a package below to preview and approve installation. Protected packages and arbitrary shell commands remain restricted.';
 current.messages.push({role:'user',content:prompt},{role:'assistant',content:answer,model:'Termux package manager'});$('message').value='';render();save();
 const tools=document.createElement('div');tools.className='actions';for(const n of ['jq','tree','ripgrep','nano','file']){const b=document.createElement('button');b.type='button';b.textContent=n;b.onclick=()=>installChat('@termux install '+n);tools.append(b)}$('messages').append(tools);status('Choose a package');$('chat').scrollTop=$('chat').scrollHeight;return}
 const access=await termuxAccess();if(!access){status('Private installation requires authenticated Termux access');$('mcpDialog').showModal();return}
 const packageName=m[1].toLowerCase();const send=$('send').querySelector('[type=submit]');send.disabled=true;controller=new AbortController();
 try{const call=async approve=>{const r=await fetch('/account/termux-install',{method:'POST',headers:termuxHeaders(access,{'Content-Type':'application/json'}),credentials:'same-origin',body:JSON.stringify({package:packageName,approve}),signal:controller.signal});const d=await r.json();if(!r.ok)throw Error(d.error||d.status||'Install failed');return d};
 const preview=await call(false);if(!await new Promise(resolve=>{const panel=document.createElement('div');panel.className='actions';const label=document.createElement('p');label.textContent=preview.command;panel.append(label);for(const [name,value] of [['Approve installation',true],['Cancel',false]]){const b=document.createElement('button');b.type='button';b.textContent=name;b.onclick=()=>{panel.remove();resolve(value)};panel.append(b)}$('messages').append(panel);panel.scrollIntoView({block:'end'});status('Review installation and approve')}))return;
 status('Installing '+packageName+'…');const result=await call(true);
 if(!current){current={id:crypto.randomUUID(),title:prompt.slice(0,45),messages:[]};chats.unshift(current)}
 const answer=packageName+': '+result.status+(result.output?'\n'+result.output:'');current.messages.push({role:'user',content:prompt},{role:'assistant',content:answer,model:'Termux package manager'});$('message').value='';render();save();status(result.status)
 }catch(e){status(e.message)}finally{controller=null;send.disabled=false}
}

function renderSetup(a,m){
 const old=a.row.querySelector('.setupReport');if(old)old.remove();
 const b=document.createElement('div');b.className='setupReport';
 const d=document.createElement('details');d.open=m.setup.state==='Working';const sum=document.createElement('summary');sum.textContent=m.setup.state+' · '+m.setup.seconds+'s';d.append(sum);
 for(const line of m.setup.steps){const p=document.createElement('p');p.textContent=line;d.append(p)}b.append(d);
 const t=document.createElement('table');const head=t.insertRow();for(const x of ['Package','Version','Status']){const th=document.createElement('th');th.textContent=x;head.append(th)}
 for(const x of m.setup.rows){const tr=t.insertRow();for(const v of [x.package,x.version,x.status]){const td=tr.insertCell();td.textContent=v}tr.lastChild.dataset.state=x.status}b.append(t);a.row.insertBefore(b,a.row.querySelector('.actions'));
}
async function setupChat(prompt){
 if(controller)return;
 const access=await termuxAccess();if(!access){status('Private installation requires authenticated Termux access');$('mcpDialog').showModal();return}
 if(!current){current={id:crypto.randomUUID(),title:'Termux development setup',messages:[]};chats.unshift(current)}
 const m={role:'assistant',model:'Termux setup',content:'Development tools · authenticated package manager',setup:{state:'Working',seconds:0,steps:[],rows:[]}};
 current.messages.push({role:'user',content:prompt},m);$('message').value='';render();save();
 const send=$('send').querySelector('[type=submit]');send.disabled=true;controller=new AbortController();const start=Date.now();
 const update=(step)=>{if(step)m.setup.steps.push(step);m.setup.seconds=Math.floor((Date.now()-start)/1000);render();save();status(step||m.setup.state)};
 const call=async(packageName,approve=false)=>{const r=await fetch('/account/termux-install',{method:'POST',headers:termuxHeaders(access,{'Content-Type':'application/json'}),credentials:'same-origin',body:JSON.stringify({package:packageName,approve}),signal:controller.signal});const d=await r.json();if(!r.ok)throw Error(d.error||d.status||'Request failed');return d};
 const tick=setInterval(()=>{m.setup.seconds=Math.floor((Date.now()-start)/1000);const s=$('messages').querySelector('.msg:last-child .setupReport summary');if(s)s.textContent=m.setup.state+' · '+m.setup.seconds+'s'},1000);
 try{update('Checking authenticated Termux connection and package versions');const initial=await call('development-tools');m.setup.rows=initial.packages;update('Package inventory received');const missing=initial.packages.filter(x=>x.status==='Missing');
 if(missing.length&&confirm('Install missing development packages only? '+missing.map(x=>x.package).join(', ')+' — existing packages will not be upgraded or removed.')){
 for(const row of missing){update('Installing '+row.package+' with dependency safety checks');try{const r=await call(row.package,true);row.status=r.status;update(row.package+': '+r.status)}catch(e){row.status='Failed / blocked';update(row.package+': '+e.message)}}
 const verified=await call('development-tools');for(const row of m.setup.rows){const v=verified.packages.find(x=>x.package===row.package);if(v&&v.status==='Ready'){row.version=v.version;row.status='Ready'}else if(row.status!=='Missing')row.status='Failed / blocked'}update('Rechecked installed package versions');
 }else if(missing.length)update('No installation approved');
 m.setup.state=m.setup.rows.every(x=>x.status==='Ready')?'Successfully completed':'Completed with missing packages';
 }catch(e){m.setup.state='Failed';update(e.message)}finally{clearInterval(tick);controller=null;send.disabled=false;update();}}


async function publicTermuxCheck(prompt){
 if(controller)return;
 if(!current){current={id:crypto.randomUUID(),title:prompt.slice(0,45),messages:[]};chats.unshift(current)}
 const send=$('send').querySelector('[type=submit]');controller=new AbortController();send.disabled=true;
 $('message').value='';add('user',prompt);
 const entry={role:'assistant',content:'',model:'MCP connection diagnostic'};
 current.messages.push({role:'user',content:prompt},entry);
 const a=add('assistant','',entry.model);status('Checking live MCP…');
 try{
 const r=await fetch('/account/mcp-health',{cache:'no-store',signal:controller.signal});
 if(!r.ok)throw Error('HTTP '+r.status);
 const d=await r.json();
 entry.content='Public Termux MCP: '+(d.ok?'Connected':'Unavailable')+' (HTTP '+d.http+')\n'+(d.server?'Server: '+d.server+'\n':'')+'Checked at: '+new Date().toISOString()+'\nAdministrator access: not tested by this public diagnostic.';
 }catch(e){entry.content='Termux MCP check failed: '+e.message+'\nAdministrator access not verified.'}
 finally{a.content.textContent=entry.content;a.content.dataset.raw=entry.content;renderMcpStatus(a,entry.content);actions(a);save();list();controller=null;send.disabled=false;status('Diagnostic finished');$('chat').scrollTop=$('chat').scrollHeight}
}

;(()=>{const el=document.getElementById('chatFontSize');if(!el)return;const valid=['13','14','15','16','18','20'];let v='15';try{const saved=localStorage.getItem('orah-chat-font');if(valid.includes(saved))v=saved}catch{}function apply(){document.documentElement.style.setProperty('--orah-chat-font',el.value+'px');try{localStorage.setItem('orah-chat-font',el.value)}catch{}}el.value=v;apply();el.addEventListener('change',apply)})();

;(()=>{
const launch=document.createElement('button');launch.type='button';launch.textContent='AI Diagnostics & QA';document.getElementById('sidebar').append(launch);
const dlg=document.createElement('dialog');dlg.setAttribute('aria-label','AI software diagnostics');document.body.append(dlg);
const title=document.createElement('h2');title.textContent='AI Software Diagnostics';dlg.append(title);
const summary=document.createElement('p');summary.setAttribute('role','status');dlg.append(summary);
const run=document.createElement('button');run.textContent='Run safe tests';const close=document.createElement('button');close.textContent='Close';const exp=document.createElement('button');exp.textContent='Export JSON';dlg.append(run,exp,close);
const output=document.createElement('div');dlg.append(output);dlg.style.cssText='max-width:min(90vw,800px);max-height:85vh;overflow:auto';let results=[];
launch.onclick=()=>dlg.showModal();close.onclick=()=>dlg.close();exp.onclick=()=>{const u=URL.createObjectURL(new Blob([JSON.stringify({timestamp:new Date().toISOString(),results},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='orahai-qa.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};
run.onclick=async()=>{run.disabled=true;results=[];output.replaceChildren();summary.textContent='Testing…';
function record(feature,test,expected,actual,status,severity='Medium',fix='Inspect and correct the failing behavior'){const r={id:'QA-'+String(results.length+1).padStart(3,'0'),feature,test,expected,actual,status,severity:status==='FAIL'?severity:null,reproduction:test,evidence:actual,recommendedFix:status==='FAIL'?fix:null};results.push(r);const el=document.createElement('p');el.textContent=r.id+' · '+status+' · '+feature+' · '+test+' — '+actual;output.append(el)}
function check(feature,test,expected,fn,severity,fix){try{const actual=fn();record(feature,test,JSON.stringify(expected),JSON.stringify(actual),JSON.stringify(actual)===JSON.stringify(expected)?'PASS':'FAIL',severity,fix)}catch(e){record(feature,test,JSON.stringify(expected),String(e),'FAIL',severity,fix)}}
try{
for(const [name,url] of [['Application','/'],['Models','/account/models'],['Development status','/account/growth']]){try{const r=await fetch(url,{cache:'no-store',signal:orahTimeout(8000)});record('Diagnostics',name+' GET','HTTP 200','HTTP '+r.status,r.ok?'PASS':'FAIL','High')}catch(e){record('Diagnostics',name,'HTTP 200',String(e),'BLOCKED')}}
check('Data visualisation','Explicit fruit values',[['Apple',40],['Orange',25]],()=>explicitGraph('Graph: Apple 40, Orange 25'));
check('Data visualisation','Negative values',[['A',-2],['B',3]],()=>explicitGraph('Graph: A -2, B 3'),'High','Support signed data and reject negative pie values explicitly');
check('Data visualisation','Single category',[['A',1]],()=>explicitGraph('Graph: A 1'));
check('Data visualisation','Zero and decimals',[['A',0],['B',0.25]],()=>explicitGraph('Graph: A 0, B 0.25'));
const table=(rows)=>{const t=document.createElement('table');for(const row of rows){const tr=t.insertRow();for(const value of row)tr.insertCell().textContent=value}return t};
check('Data visualisation','Pie legend percentages',['A — 25.00%','B — 75.00%'],()=>Array.from(numericChart(table([['Name','Value'],['A','1'],['B','3']]),true).lastChild.children).map(x=>x.textContent));
check('Data visualisation','Currency values produce chart',true,()=>!!numericChart(table([['Name','USD'],['A','$12.50'],['B','$5.00']])),'High','Parse currency with explicit units');
check('Data visualisation','Mixed magnitude units preserve ratio',true,()=>{const c=numericChart(table([['Name','Value'],['A','1 billion'],['B','1 million']]));return c?.children[2]?.lastChild?.firstChild?.style.width!==c?.children[3]?.lastChild?.firstChild?.style.width},'High','Normalize magnitude units before plotting');
check('Forms','Prompt input maximum',2000,()=>document.getElementById('message').maxLength);
check('Accessibility','Composer has explicit accessible label',true,()=>{const e=document.getElementById('message');return !!(e.getAttribute('aria-label')||e.labels?.length)});
for(const feature of ['Core AI','Typography','UI components','Responsive design','Accessibility assistive technology','Performance and reliability','Export and sharing','Edge cases beyond fixtures','Other chart types'])record(feature,'Full behavioral suite','Observed behavior','Requires additional browser or model tests','NOT TESTED');
}finally{const p=results.filter(x=>x.status==='PASS').length,f=results.filter(x=>x.status==='FAIL').length;summary.textContent=p+' PASS · '+f+' FAIL · '+(results.length-p-f)+' NOT TESTED/BLOCKED. No overall score until coverage is sufficient.';run.disabled=false}};
})();

function termuxConnectionIntent(text){
 const t=text.trim().replace(/[.!?]+$/,'').trim();
 if (/\b(?:termux|mcp)\b/i.test(t) && /\b(?:connection|connectivity|connected|endpoint|reachable|online|status)\b/i.test(t) && !/\b(?:install|delete|remove|disable|restart|configure|change|token|password|secret|bearer|explain|tutorial|how to|connect to)\b/i.test(t)) return true;

 return /^(?:(?:please\s+)?(?:test|check|verify|retest)\s+(?:the\s+|my\s+)?termux(?:\s+mcp)?(?:\s+(?:connection|connectivity|status))?|(?:is\s+)?(?:my\s+)?termux(?:\s+mcp)?\s+(?:connected|online|working|available|connection status|connection|reachable|up)(?:\s+now)?|(?:is\s+)?(?:the\s+)?mcp\s+(?:connected|online|working|reachable)|(?:check|test|verify)\s+(?:the\s+)?mcp\s+connection)$/i.test(t);
}

function renderMcpStatus(a,raw){
 const match=raw.match(/^Public Termux MCP: (Connected|Unavailable) \(HTTP (\d+)\)/);
 if(!match&&!raw.startsWith('Termux MCP check failed:'))return false;
 const ok=!!match&&match[1]==='Connected'&&Number(match[2])>=200&&Number(match[2])<300;
 const card=document.createElement('section');card.setAttribute('aria-label','MCP diagnostic result');card.style.cssText='border:1px solid '+(ok?'#286849':'#895b36')+';border-radius:16px;padding:16px;background:#101713;display:grid;gap:12px';
 const heading=document.createElement('strong');heading.style.cssText='font-size:1.35em;color:'+(ok?'#65e69c':'#ffc078');heading.textContent=ok?'✓ Successfully connected':'⚠ Connection not verified';card.append(heading);
 const add=(label,value,good=false)=>{const row=document.createElement('div');row.style.cssText='display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;border-top:1px solid #ffffff18;padding-top:8px';const l=document.createElement('span');l.textContent=label;const v=document.createElement('strong');v.textContent=value;if(good)v.style.color='#65e69c';row.append(l,v);card.append(row)};
 add('Public Termux MCP',ok?'✓ Connected':'Unavailable',ok);
 if(match)add('HTTP response',match[2]+(ok?' OK':''),ok);
 const server=raw.match(/^Server: (.+)$/m);if(server)add('Server',server[1]);
 const time=raw.match(/^Checked at: (.+)$/m);if(time)add('Checked at',time[1]);
 add('Administrator access','Not verified');
 if(!ok){const note=document.createElement('p');note.textContent=raw;card.append(note)}
 a.content.replaceChildren(card);return true;
}

function syncMcpAuth(){
 const mode=document.querySelector('input[name=mcpAuth]:checked').value;
 $('mcpTokenLabel').hidden=mode!=='bearer';
 if(mode!=='bearer')$('mcpToken').value='';
 $('mcpAuthNote').textContent=mode==='oauth'?'OAuth provider authorization is not available yet.':mode==='none'?'For public servers only.':'No token required for public status. Private token is not displayed.';
 $('mcpConnect').disabled=mode==='oauth';
}
document.querySelectorAll('input[name=mcpAuth]').forEach(r=>r.addEventListener('change',syncMcpAuth));
syncMcpAuth();
new MutationObserver(()=>{const e=$('mcpStatus');e.style.color=/^(✓ )?Connected/.test(e.textContent)?'#65e69c':e.textContent.startsWith('Connection failed')?'#ffc078':''}).observe($('mcpStatus'),{childList:true,characterData:true,subtree:true});

async function refreshTermuxIndicator(){
 if($('mcpPreset').value!=='termux')return;
 const e=$('mcpStatus');if(termuxDisconnected){e.textContent='Disconnected';return}const access=await termuxAccess();if(access){e.textContent='Checking saved private session…';try{const tools=await discover('/account/termux-mcp',access.token);showMcpTools(tools);e.textContent='Connected · Authenticated Termux session';return}catch{e.textContent='Private session could not be verified; reconnect if required';return}}e.textContent='Checking public Termux MCP…';
 try{const r=await fetch('/account/mcp-health',{cache:'no-store'});const d=await r.json();
 if($('mcpPreset').value!=='termux')return;
 e.textContent=r.ok&&d.ok?'Public endpoint reachable · HTTP '+d.http:'Public Termux MCP unavailable';
 e.style.color=r.ok&&d.ok?'#65e69c':'#ffc078';
 }catch{if($('mcpPreset').value==='termux')e.textContent='Connection not verified'}
}
const mcpDialogEl=$('mcpDialog');
new MutationObserver(()=>{if(mcpDialogEl.open)refreshTermuxIndicator()}).observe(mcpDialogEl,{attributes:true,attributeFilter:['open']});
$('mcpPreset').addEventListener('change',refreshTermuxIndicator);
$('mcpToken').placeholder='Enter private token if required';
$('mcpToken').addEventListener('input',()=>{$('mcpAuthNote').textContent=$('mcpToken').value?'Token entered · not yet verified':'No token entered · public status is separate'});



async function upgradeChat(prompt){
 const access=await termuxAccess();if(!access){status('Connect authenticated Termux MCP first, then resend your update request');$('mcpDialog').showModal();return}
 const send=$('send').querySelector('[type=submit]');send.disabled=true;controller=new AbortController();
 try{
 const call=async(approve,digest,task_id)=>{const r=await fetch('/account/termux-install',{method:'POST',headers:termuxHeaders(access,{'Content-Type':'application/json'}),credentials:'same-origin',body:JSON.stringify({package:'system-upgrade',approve,digest,task_id}),signal:controller.signal});const raw=await r.text();let d;try{d=JSON.parse(raw)}catch{throw Error('Maintenance gateway returned HTTP '+r.status+' instead of JSON. Check package status before retrying.')}if(!r.ok)throw Error(d.error||d.status||'Maintenance failed');return d};
 status('Checking actual upgrade plan…');const plan=await call(false);
 if(!current){current={id:crypto.randomUUID(),title:'Termux update',messages:[]};chats.unshift(current)}
 const entry={role:'assistant',model:'Termux maintenance',content:plan.plan};current.messages.push({role:'user',content:prompt},entry);$('message').value='';render();save();
 const approved=await new Promise(resolve=>{
 const panel=document.createElement('div');panel.className='actions';
 const yes=document.createElement('button');yes.type='button';yes.textContent='Approve upgrades';
 const no=document.createElement('button');no.type='button';no.textContent='Cancel';
 const finish=value=>{panel.remove();resolve(value)};
 yes.onclick=()=>finish(true);no.onclick=()=>finish(false);
 panel.append(yes,no);$('messages').append(panel);status('Review all package versions and tap Approve upgrades');panel.scrollIntoView({block:'end'});
 });
 if(!approved){status('Upgrade not approved');return}
 status('Executing approved upgrade…');let result=await call(true,plan.digest);while(result.running){status('Upgrade running · '+result.task_id.slice(0,8));await new Promise(r=>setTimeout(r,5000));result=await call(false,null,result.task_id)}entry.content+='\n\n'+result.status+'\n'+result.output;render();save();status(result.status)
 }catch(e){status('Maintenance request: '+e.message+' — check installed versions before retrying.')}finally{controller=null;send.disabled=false}
}

;(()=>{const el=document.getElementById('readabilityPreset');if(!el)return;const valid=Array.from(el.options,o=>o.value);let v='1.90,12';try{const saved=localStorage.getItem('orah-readability');if(valid.includes(saved))v=saved}catch{}el.value=v;function apply(){if(!valid.includes(el.value))return;const [lh,pad]=el.value.split(',');document.documentElement.style.setProperty('--orah-line-height',lh);document.documentElement.style.setProperty('--orah-message-padding',pad+'px');try{localStorage.setItem('orah-readability',el.value)}catch{}}apply();el.addEventListener('change',apply)})();

$('topChatOptions').onclick=()=>{const d=$('chatMenuDialog');const ids=['chatShare','chatPin','chatProject','chatFiles','chatFind','chatArchive','chatRename','chatExport','chatDelete'];for(const id of ids){$(id).hidden=false;$(id).disabled=!current};if(current){chatMenu(current);return}$('chatMenuTitle').textContent='Conversation options';$('chatNew').onclick=()=>{d.close();newChat()};$('chatMenuCancel').onclick=()=>d.close();d.showModal()};

/* Orah mobile keyboard v2 */
(function(){
 var vv=window.visualViewport, root=document.documentElement, pending=false;
 function update(){
  pending=false;
  if(window.innerWidth>600){root.style.removeProperty('--orah-viewport-height');root.style.removeProperty('--orah-viewport-top');return;}
  if(vv && Math.abs(vv.scale-1)>0.05)return;
  var h=vv?vv.height:window.innerHeight;
  if(h>100){
   root.style.setProperty('--orah-viewport-height',Math.round(h)+'px');
   root.style.setProperty('--orah-viewport-top',Math.round(vv?vv.offsetTop:0)+'px');
  }
 }
 function schedule(){if(!pending){pending=true;requestAnimationFrame(update);}}
 window.addEventListener('resize',schedule);
 window.addEventListener('orientationchange',function(){setTimeout(schedule,350);});
 if(vv){vv.addEventListener('resize',schedule);vv.addEventListener('scroll',schedule);}
 window.addEventListener('scroll',schedule);
 document.addEventListener('focusin',function(){schedule();setTimeout(schedule,350);setTimeout(schedule,700);});
 document.addEventListener('focusout',function(){schedule();setTimeout(schedule,350);});
 schedule();
})();

/* ===== Advanced UI (2026-12-28): search/pin/export/import/edit/shortcuts ===== */
/* UI-PURE-START */
function publicLabel(s){return String(s||'').replace(/AI offline\s*·\s*open the i[p]hone app/gi,'AI offline').replace(/open the i[p]hone app/gi,'OrahAI reconnecting').replace(/i[p]hone/gi,'OrahAI').replace(/androi[d]/gi,'OrahAI').replace(/qw[e]n[\w.:-]*/gi,'Orah Nexus')}
function brandedModel(m){const friendly=['Orah Nexus','Orah Prism','Graph Engine','Device clock','Termux action router'];return friendly.includes(m)?m:'Orah Nexus'}
function slugify(t){return String(t||'chat').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,60)||'chat'}
function approxTokens(t){return Math.max(0,Math.ceil(String(t||'').length/4))}
function chatMatches(c,q){if(c.archived)return q==='archive';if(!q)return true;const hay=(c.title+' '+(c.project||'')+' '+((c.tags||[]).join(' '))+' '+c.messages.map(m=>m.content||'').join('\n')).toLowerCase();return q.split(/\s+/).every(w=>hay.includes(w))}
function searchChats(list,q){return list.filter(c=>chatMatches(c,String(q||'').trim().toLowerCase()))}
function sortChats(list){return list.slice().sort((a,b)=>Number(!!b.pinned)-Number(!!a.pinned)||(b.updatedAt||0)-(a.updatedAt||0))}
function chatSnippet(c,q){const m=c.messages.find(m=>(m.content||'').toLowerCase().includes(q.split(/\s+/)[0]));if(!m)return'';const text=m.content.replace(/\s+/g,' ');const i=text.toLowerCase().indexOf(q.split(/\s+/)[0]);return (i>40?'…':'')+text.slice(Math.max(0,i-40),i+90)+(text.length>i+90?'…':'')}
function chatToMarkdown(c){const lines=['# '+c.title,'','_Exported from OrahAI · '+new Date().toISOString()+'_',''];for(const m of c.messages){lines.push('## '+(m.role==='user'?'You':'OrahAI'+(m.model?' · '+brandedModel(m.model):''))+(m.ts?' · '+new Date(m.ts).toISOString():''),'',m.content||'',...((m.attachments||[]).length?['','Attachments: '+m.attachments.map(a=>a.name||'file').join(', ')]:[]),'')}return lines.join('\n')}
function chatToJSON(c){return JSON.stringify({app:'OrahAI',version:1,exportedAt:new Date().toISOString(),chats:[{title:c.title,pinned:!!c.pinned,project:c.project||'',tags:c.tags||[],archived:!!c.archived,messages:c.messages.map(m=>({role:m.role,content:m.content||'',model:m.model?brandedModel(m.model):'',ts:m.ts||0}))}]},null,2)}
function allChatsToJSON(list){return JSON.stringify({app:'OrahAI',version:1,exportedAt:new Date().toISOString(),chats:list.map(c=>({title:c.title,pinned:!!c.pinned,project:c.project||'',tags:c.tags||[],archived:!!c.archived,messages:c.messages.map(m=>({role:m.role,content:m.content||'',model:m.model?brandedModel(m.model):'',ts:m.ts||0}))}))},null,2)}
function validateImport(data){const raw=Array.isArray(data)?data:data&&Array.isArray(data.chats)?data.chats:null;if(!raw)throw Error('Not an OrahAI chat export');if(raw.length>500)throw Error('Too many chats (max 500)');const out=[];for(const c of raw){if(!c||typeof c.title!=='string'||!Array.isArray(c.messages))continue;const messages=c.messages.filter(m=>m&&(m.role==='user'||m.role==='assistant')&&typeof m.content==='string').slice(0,2000).map(m=>({role:m.role,content:m.content.slice(0,60000),model:typeof m.model==='string'?m.model.slice(0,80):'',ts:Number.isFinite(m.ts)?m.ts:0}));if(messages.length)out.push({id:'imported-'+Math.random().toString(36).slice(2)+Date.now().toString(36),title:c.title.slice(0,120)||'Imported chat',pinned:!!c.pinned,project:typeof c.project==='string'?c.project.slice(0,80):'',tags:Array.isArray(c.tags)?c.tags.filter(t=>typeof t==='string').slice(0,8).map(t=>t.slice(0,32)):[],archived:!!c.archived,updatedAt:Date.now(),messages})}if(!out.length)throw Error('No valid chats in file');return out}
/* UI-PURE-END */
function appendHighlighted(el,text,q){const word=q.split(/\s+/)[0];const i=text.toLowerCase().indexOf(word);if(i<0||!word){el.textContent=text;return}el.append(document.createTextNode(text.slice(0,i)));const mark=document.createElement('mark');mark.textContent=text.slice(i,i+word.length);el.append(mark,document.createTextNode(text.slice(i+word.length)))}
function downloadText(name,text,type){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)}
function downloadChat(c,format){if(format==='json')downloadText('orahai-'+slugify(c.title)+'.json',chatToJSON(c),'application/json');else downloadText('orahai-'+slugify(c.title)+'.md',chatToMarkdown(c),'text/markdown');status('Chat exported ('+format.toUpperCase()+')')}
function resendFrom(index,text){if(controller||!current)return;current.messages=current.messages.slice(0,index);save();render();$('message').value=text;updateComposer();$('send').requestSubmit()}
function messageActions(a,m,index){const wrap=document.createElement('div');wrap.className='actions msgActions';const addBtn=(label,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.setAttribute('aria-label',label+' message');b.onclick=fn;wrap.append(b);return b};
 addBtn('Copy',()=>navigator.clipboard.writeText(m.content||'').then(()=>status('Copied')).catch(()=>status('Copy unavailable')));
 if(m.role==='user'){addBtn('Edit',()=>{if(controller)return status('Stop generation first');const ta=document.createElement('textarea');ta.className='editBox';ta.value=m.content;ta.rows=Math.min(8,2+m.content.split('\n').length);const bar=document.createElement('div');bar.className='actions';const saveBtn=document.createElement('button');saveBtn.type='button';saveBtn.textContent='Save & regenerate';saveBtn.onclick=()=>{const v=ta.value.trim();if(v)resendFrom(index,v)};const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.onclick=()=>render();bar.append(saveBtn,cancel);a.content.replaceChildren(ta,bar);ta.focus()})}
 if(m.role==='assistant'){const isLast=index===current.messages.length-1;if(isLast)addBtn('Regenerate',()=>{const u=current.messages.slice(0,index).map((x,i)=>[x,i]).reverse().find(([x])=>x.role==='user');if(u)resendFrom(u[1],u[0].content)})}
 const react=(label,key)=>{const b=addBtn(label,()=>{m.reaction=m.reaction===key?'':key;save();render()});if(m.reaction===key)b.classList.add('reactionOn');b.setAttribute('aria-pressed',m.reaction===key?'true':'false')};
 react('👍','up');react('👎','down');
 const bm=addBtn(m.bookmarked?'★ Bookmarked':'☆ Bookmark',()=>{m.bookmarked=!m.bookmarked;save();render();status(m.bookmarked?'Bookmarked':'Bookmark removed')});
 if(m.bookmarked)bm.classList.add('reactionOn');
 a.row.append(wrap)}
/* Composer: autogrow, count, Enter-to-send, draft autosave */
const draftStore=()=>remember?localStorage:sessionStorage;
function draftKey(){return 'orah-draft-'+(current?.id||'new')}
function updateComposer(){const ta=$('message');ta.style.height='auto';ta.style.height=Math.min(180,ta.scrollHeight)+'px';const n=ta.value.length;const el=$('charCount');if(el)el.textContent=n?n.toLocaleString()+' / 12,000 · ~'+approxTokens(ta.value).toLocaleString()+' tokens':''}
let lastDraftKey=draftKey();
function restoreDraft(){try{$('message').value=draftStore().getItem(draftKey())||''}catch{}updateComposer()}
$('message').addEventListener('input',()=>{updateComposer();try{const v=$('message').value;if(v)draftStore().setItem(draftKey(),v);else draftStore().removeItem(draftKey())}catch{}});
$('message').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!controller)$('send').requestSubmit()}});
$('send').addEventListener('submit',()=>{try{draftStore().removeItem(draftKey())}catch{}setTimeout(updateComposer,0)});
setInterval(()=>{const k=draftKey();if(k!==lastDraftKey){lastDraftKey=k;if(!controller)restoreDraft()}},600);
/* Scroll-to-bottom */
const scrollBtn=$('scrollBottom');
if(scrollBtn){const pane=$('chat');pane.addEventListener('scroll',()=>{scrollBtn.hidden=pane.scrollHeight-pane.scrollTop-pane.clientHeight<300},{passive:true});scrollBtn.onclick=()=>pane.scrollTo({top:pane.scrollHeight,behavior:'smooth'})}
/* Export all / import */
const exportAllBtn=$('exportAll');if(exportAllBtn)exportAllBtn.onclick=()=>{if(!chats.length)return status('No chats to export');downloadText('orahai-all-chats.json',allChatsToJSON(chats),'application/json');status(chats.length+' chats exported')};
const importBtn=$('importChats'),importFile=$('importFile');
if(importBtn&&importFile){importBtn.onclick=()=>importFile.click();importFile.onchange=async()=>{const f=importFile.files[0];importFile.value='';if(!f)return;if(f.size>10000000)return status('Import file too large (max 10 MB)');try{const imported=validateImport(JSON.parse(await f.text()));chats=imported.concat(chats);current=imported[0];save();render();closeSidebar();status(imported.length+' chat(s) imported')}catch(e){status('Import failed: '+e.message)}}}
/* Theme persistence */
try{const savedTheme=localStorage.getItem('orah-theme');if(savedTheme==='light'||savedTheme==='dark'){$('theme').value=savedTheme;document.body.classList.toggle('light',savedTheme==='light')}}catch{}
$('theme').addEventListener('change',()=>{try{localStorage.setItem('orah-theme',$('theme').value)}catch{}});
/* Keyboard shortcuts + help */
function openShortcuts(){const d=$('shortcutsDialog');if(d&&!d.open)d.showModal()}
const shortcutsBtn=$('shortcutsOpen');if(shortcutsBtn)shortcutsBtn.onclick=()=>{closeSidebar();openShortcuts()};
document.addEventListener('keydown',e=>{const tag=(e.target.tagName||'').toLowerCase();const typing=tag==='textarea'||tag==='input'||tag==='select'||e.target.isContentEditable;
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();$('sidebar').classList.add('open');$('sidebarBackdrop').hidden=false;$('filter').focus();$('filter').select();return}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='o'){e.preventDefault();if(!controller)newChat();return}
 if(e.key==='?'&&!typing){e.preventDefault();openShortcuts();return}
 if(e.key==='Escape'&&controller&&document.activeElement===$('message')){controller.abort();return}
 if((e.ctrlKey||e.metaKey)&&e.key==='Enter'&&!typing&&!controller){e.preventDefault();$('send').requestSubmit()}});
updateComposer();list();

/* ===== Cyan Panther advanced features (2026-12-29) ===== */
const PANTHER_TEMPLATES=[
 ['Explain simply','Explain this topic simply, with one real-world example: '],
 ['Code helper','Write clean, tested code for: '],
 ['Debug','Debug this error. Cause, fix, and prevention:\n'],
 ['Summarise file','Summarise the attached file: key points, risks, next actions.'],
 ['Audit code','Audit the attached code: Critical/High/Medium findings with evidence and fixes.'],
 ['Business plan','Create a practical business plan for: '],
 ['Story','Write an original short story about: '],
 ['Compare','Compare these options in a table with a clear recommendation: '],
 ['Study notes','Turn this into study notes with flashcards: '],
 ['Email draft','Draft a polite, concise email about: ']];
const PANTHER_COMMANDS=[
 ['/new','New chat'],['/prompts','Prompt library'],['/bookmarks','Bookmarks'],
 ['/web','Toggle web search'],['/share','Share chat'],['/export','Export Markdown'],
 ['/status','Status & MCP'],['/mcp','Status & MCP'],['/image','Image generation status'],
 ['/clear','Clear this chat'],['/help','Keyboard shortcuts']];
function pantherInsert(text){const ta=$('message');ta.value=text;updateComposer();ta.focus();ta.setSelectionRange(ta.value.length,ta.value.length)}
function openPrompts(){const g=$('promptGrid');g.replaceChildren();for(const [name,text] of PANTHER_TEMPLATES){const b=document.createElement('button');b.type='button';b.className='promptCard';const t=document.createElement('strong');t.textContent=name;const sm=document.createElement('small');sm.textContent=text.trim();b.append(t,sm);b.onclick=()=>{$('promptDialog').close();pantherInsert(text)};g.append(b)}$('promptDialog').showModal()}
function openBookmarks(){const box=$('bookmarkList');box.replaceChildren();let n=0;for(const c of chats)c.messages.forEach((m,i)=>{if(!m.bookmarked)return;n++;const b=document.createElement('button');b.type='button';b.className='bookmarkRow';b.textContent='★ '+c.title+' — '+(m.content||'').slice(0,90);b.onclick=()=>{current=c;render();closeSidebar();$('bookmarksDialog').close();const row=$('messages').children[i];if(row)row.scrollIntoView({block:'center'})};box.append(b)});if(!n)box.textContent='No bookmarks yet — tap ☆ Bookmark under any message.';$('bookmarksDialog').showModal()}
async function shareCurrent(){if(!current||!current.messages.length)return status('Nothing to share yet');const text=chatToMarkdown(current);try{if(navigator.share)await navigator.share({title:current.title,text});else{await navigator.clipboard.writeText(text);status('Chat copied — paste anywhere to share')}}catch(e){if(e.name!=='AbortError')status('Sharing unavailable; use Export')}}
function syncWebToggle(){const b=$('webToggle');if(b)b.setAttribute('aria-pressed',webSearchPref===true?'true':'false')}
function toggleWeb(){webSearchPref=webSearchPref===true?false:true;try{localStorage.setItem('orah-web-search',webSearchPref?'1':'0')}catch{}const cb=$('webSearch');if(cb)cb.checked=webSearchPref;updateWebIndicator();syncWebToggle();status(webSearchPref?'Web search on':'Web search off')}
async function pantherStatus(){
 const grid=$('statusGrid'),ownerBox=$('ownerMcp');
 try{
  const r=await fetch('/account/panther-status',{cache:'no-store',credentials:'same-origin'});if(!r.ok)throw Error('HTTP '+r.status);
  const d=await r.json();
  const rows=[['Principal',d.principal],['AI',d.online?'OrahAI connected':'Offline'],['Fallback model',d.fallback_ready?'Ready':'Not ready'],
   ['Queue',d.queue_running+' running · '+d.queue_queued+' queued'],['Parallel users','2 + owner slot'],
   ['Image generation',d.image_generation?'Available':'Not configured yet'],['Public MCP',d.mcp_public?'Connected':'Unavailable']];
  grid.replaceChildren();for(const [k,v] of rows){const row=document.createElement('div');row.className='statusRow';const a=document.createElement('span');a.textContent=k;const b=document.createElement('strong');b.textContent=String(v);row.append(a,b);grid.append(row)}
  const pill=$('statusPill');if(pill)pill.textContent=(d.online?'● Ready':'● Offline')+(d.queue_queued?' · queue '+d.queue_queued:'');
  if(d.principal!=='owner'){ownerBox.replaceChildren();const p=document.createElement('p');p.className='muted';p.textContent='🔒 Owner MCP tools are locked. Sign in with the trusted owner device to view and run read-only tools.';ownerBox.append(p);return d}
  ownerBox.replaceChildren();const p=document.createElement('p');p.textContent='Discovering owner MCP tools…';ownerBox.append(p);
  const tools=await discover('/account/termux-mcp','');
  ownerBox.replaceChildren();
  const allowed=['ping','server_status','get_battery_status','get_storage_info'];
  const list=document.createElement('div');list.className='statusGrid';
  for(const t of tools.slice(0,60)){const row=document.createElement('div');row.className='statusRow';const a=document.createElement('span');a.textContent=t.name;row.append(a);
   if(allowed.includes(t.name)){const b=document.createElement('button');b.type='button';b.textContent='Run';b.onclick=async()=>{b.disabled=true;try{const init=await rpc('/account/termux-mcp','initialize',{protocolVersion:'2025-03-26',capabilities:{},clientInfo:{name:'OrahAI Panther',version:'1'}},'');await rpc('/account/termux-mcp','notifications/initialized',{},'',init.session);const res=await rpc('/account/termux-mcp','tools/call',{name:t.name,arguments:{}},'',init.session);const txt=(res.result?.content||[]).filter(x=>x.type==='text').map(x=>x.text).join('\n');status(t.name+': '+(txt||'done').slice(0,160))}catch(e){status('MCP tool failed: '+e.message)}finally{b.disabled=false}};row.append(b)}
   list.append(row)}
  ownerBox.append(list);return d;
 }catch(e){grid.textContent='Status unavailable: '+e.message;return null}
}
function runSlash(cmd){
 const c=cmd.trim().toLowerCase();
 if(c==='/new'){newChat();return true}
 if(c==='/prompts'){openPrompts();return true}
 if(c==='/bookmarks'){openBookmarks();return true}
 if(c==='/web'){toggleWeb();return true}
 if(c==='/share'){shareCurrent();return true}
 if(c==='/export'){if(current)downloadChat(current,'md');else status('No chat to export');return true}
 if(c==='/status'||c==='/mcp'){$('statusDialog').showModal();pantherStatus();return true}
 if(c==='/image'){status('Image generation is not configured on this OrahAI yet — attach an image and I can read it');return true}
 if(c==='/help'){openShortcuts();return true}
 if(c==='/clear'){if(current&&confirm('Clear all messages in this conversation?')){current.messages=[];save();render();status('Chat cleared')}return true}
 return false;
}
(function initPanther(){
 const on=(id,fn)=>{const el=$(id);if(el)el.onclick=fn};
 on('promptLibrary',()=>{closeSidebar();openPrompts()});on('promptBtn',openPrompts);
 on('promptClose',()=>$('promptDialog').close());
 on('bookmarksOpen',()=>{closeSidebar();openBookmarks()});on('bookmarksClose',()=>$('bookmarksDialog').close());
 on('statusOpen',()=>{closeSidebar();$('statusDialog').showModal();pantherStatus()});
 on('statusPill',()=>{$('statusDialog').showModal();pantherStatus()});
 on('statusClose',()=>$('statusDialog').close());on('statusRefresh',pantherStatus);
 on('shareChat',shareCurrent);on('webToggle',toggleWeb);syncWebToggle();
 const img=$('imageGen');if(img)img.onclick=()=>status('Image generation is not configured yet');
 /* slash menu */
 const ta=$('message'),menu=$('slashMenu');
 const hideSlash=()=>{menu.hidden=true};
 ta.addEventListener('input',()=>{const v=ta.value;if(!v.startsWith('/')||v.includes(' ')||v.includes('\n'))return hideSlash();
  const matches=PANTHER_COMMANDS.filter(([c])=>c.startsWith(v.toLowerCase()));if(!matches.length)return hideSlash();
  menu.replaceChildren();for(const [c,desc] of matches){const b=document.createElement('button');b.type='button';b.setAttribute('role','option');const s=document.createElement('strong');s.textContent=c;const sm=document.createElement('small');sm.textContent=desc;b.append(s,sm);b.onclick=()=>{hideSlash();ta.value='';updateComposer();runSlash(c)};menu.append(b)}menu.hidden=false});
 ta.addEventListener('keydown',e=>{if(e.key==='Escape')hideSlash()});
 $('send').addEventListener('submit',e=>{const v=ta.value.trim();if(v.startsWith('/')&&runSlash(v)){e.preventDefault();e.stopImmediatePropagation();ta.value='';hideSlash();updateComposer()}},true);
 /* folder/tag filter */
 const ff=$('folderFilter');
 const refreshFolders=()=>{if(!ff)return;const cur=ff.value;const vals=new Set();for(const c of chats){if(c.project)vals.add('folder:'+c.project);for(const t of c.tags||[])vals.add('tag:'+t)}
  ff.replaceChildren(new Option('All folders & tags',''));for(const v of [...vals].sort())ff.add(new Option(v.replace(':',' · '),v));ff.value=[...vals].includes(cur)?cur:'';applyFolder()};
 const applyFolder=()=>{if(!ff)return;const v=ff.value;for(const row of $('chats').querySelectorAll('.chatMenuRow')){row.hidden=!!v&&!(v.startsWith('folder:')?row.dataset.folder===v.slice(7):(row.dataset.tags||'').split(',').includes(v.slice(4)))} };
 if(ff){ff.onchange=applyFolder;new MutationObserver(()=>{refreshFolders()}).observe($('chats'),{childList:true});refreshFolders()}
 /* accent picker */
 const accents={cyan:['#00e5ff','#00131a'],violet:['#b388ff','#17002e'],emerald:['#00e676','#002211'],amber:['#ffb300','#2a1a00']};
 const applyAccent=name=>{const a=accents[name]||accents.cyan;document.documentElement.style.setProperty('--accent',a[0]);document.documentElement.style.setProperty('--ink',a[1])};
 const picker=$('accentPicker');
 try{const saved=localStorage.getItem('orah-accent')||'cyan';applyAccent(saved);if(picker)picker.value=saved}catch{}
 if(picker)picker.onchange=()=>{applyAccent(picker.value);try{localStorage.setItem('orah-accent',picker.value)}catch{}status('Accent: '+picker.value)};
 /* onboarding */
 try{if(!localStorage.getItem('orah-panther-tips'))$('onboarding').hidden=false}catch{}
 on('onboardingClose',()=>{$('onboarding').hidden=true;try{localStorage.setItem('orah-panther-tips','1')}catch{}});
 /* usage/queue pill */
 pantherStatus();setInterval(()=>{if(!document.hidden)pantherStatus()},30000);
})();

/* Simple tools menu */
(function(){const b=$('toolsBtn'),m=$('toolsMenu');if(!b||!m)return;b.onclick=()=>{m.hidden=!m.hidden;b.setAttribute('aria-expanded',String(!m.hidden))};document.addEventListener('click',e=>{if(!m.hidden&&!m.contains(e.target)&&e.target!==b){m.hidden=true;b.setAttribute('aria-expanded','false')}})})();

/* Grok-style AMOLED: plus menu, Fast pill, Private Chat, Connectors */
(function(){
 const plus=$('plusMenu'),attach=$('attach');
 const closePlus=()=>{if(plus){plus.hidden=true;attach?.setAttribute('aria-expanded','false')}};
 if(attach&&plus){attach.onclick=e=>{e.stopPropagation();plus.hidden=!plus.hidden;attach.setAttribute('aria-expanded',String(!plus.hidden))};
  document.addEventListener('click',e=>{if(!plus.hidden&&!plus.contains(e.target))closePlus()});}
 const wire=(id,fn)=>{const el=$(id);if(el)el.onclick=()=>{closePlus();fn()}};
 const feed=input=>{if(input)input.onchange=()=>{if(input.files?.length&&typeof addFiles==='function')addFiles([...input.files]);else if(input.files?.length){const f=$('file');/* fallback: dispatch through file handler */ const dt=new DataTransfer();for(const x of input.files)dt.items.add(x);f.files=dt.files;f.dispatchEvent(new Event('change'))}input.value=''}};
 feed($('cameraFile'));feed($('mediaFile'));
 wire('plusCamera',()=>$('cameraFile')?.click());
 wire('plusMedia',()=>$('mediaFile')?.click());
 wire('plusFiles',()=>$('file')?.click());
 wire('plusConnectors',()=>{closeSidebar();renderConnectors();$('mcpDialog').showModal();if(typeof defaultMcp==='function')defaultMcp()});
 wire('plusSkills',()=>{if(typeof openPrompts==='function')openPrompts()});
 /* Fast pill cycles mode */
 const modes=[['fast','⚡ Fast'],['auto','✦ Auto'],['reason','◉ Think'],['code','⌘ Code']];let mi=0;
 const fast=$('fastPill'),modeSel=$('mode');
 if(fast&&modeSel){modeSel.value='fast';fast.onclick=()=>{mi=(mi+1)%modes.length;modeSel.value=modes[mi][0];fast.textContent=modes[mi][1];status('Mode: '+modes[mi][1])}}
 /* Private Chat: never persisted, never in history */
 window.__orahPrivate=false;
 const startPrivate=()=>{if(controller)return;window.__orahPrivate=true;current={id:crypto.randomUUID(),title:'Private Chat',messages:[],private:true};files=[];images=[];$('attachment').hidden=true;$('message').value='';render();const pi=$('privateIntro');if(pi)pi.hidden=false;$('welcome').hidden=false;closeSidebar();status('Private Chat · not saved to history')};
 const pb=$('privateChat');if(pb)pb.onclick=startPrivate;
 const cp=$('newChat');if(cp)cp.onclick=()=>{window.__orahPrivate=false;const pi=$('privateIntro');if(pi)pi.hidden=true;newChat()};
 const nc=$('newChat');if(nc)nc.onclick=()=>{window.__orahPrivate=false;newChat()};
 /* Connectors list: honest flows, owner-gated MCP */
 window.renderConnectors=function(){
  const box=$('connectorsList');if(!box)return;box.replaceChildren();
  const head=t=>{const h=document.createElement('small');h.textContent=t;h.style.color='#888';box.append(h)};
  const row=(name,btn,fn)=>{const r=document.createElement('div');r.className='connectorRow';const s=document.createElement('span');s.textContent=name;const b=document.createElement('button');b.type='button';b.textContent=btn;b.onclick=fn;r.append(s,b);box.append(r)};
  head('Connected');
  row('Termux MCP','Open',()=>{if(typeof defaultMcp==='function')defaultMcp();status('Termux MCP · owner device only')});
  for(const c of (typeof savedMcp!=='undefined'?savedMcp:[]))row(c.name,'Open',()=>status(c.name+' · saved MCP connector'));
  head('Suggested');
  row('GitHub','Connect',()=>{const p=$('mcpPreset');if(p)p.value='custom';const n=$('mcpName'),u=$('mcpUrl');if(n)n.value='GitHub';if(u)u.value='https://api.githubcopilot.com/mcp/';status('GitHub MCP · enter your token, then Connect & discover')});
  for(const name of ['Gmail','Google Calendar','Google Drive','Outlook'])
   row(name,'Connect',()=>status(name+': no OAuth connector configured yet — add it as a custom MCP endpoint below'));
  row('Custom MCP','Connect',()=>{const p=$('mcpPreset');if(p)p.value='custom';$('mcpUrl')?.focus();status('Enter an HTTPS MCP endpoint, then Connect & discover')});
 };
 renderConnectors();
})();
