'use strict';
const by=id=>document.getElementById(id);
const readSetting=(k,f)=>{try{return JSON.parse(localStorage.getItem(k)||'null')??f}catch{return f}};
const writeSetting=(k,v)=>localStorage.setItem(k,JSON.stringify(v));
function show(id){let e=by(id);if(!e.open)e.showModal()}
function close(id){let e=by(id);if(e.open)e.close()}
function textEl(tag,text,cls){let e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e}
function button(text,fn,cls){let b=textEl('button',text,cls);b.onclick=fn;return b}
by('openDrawer').onclick=()=>{renderHistory();renderProjects();show('drawer')};
by('closeDrawer').onclick=()=>close('drawer');
by('quickNew').onclick=()=>by('new').click();
by('new').addEventListener('click',()=>{close('drawer');linkSession();updateProject()});
by('attachMenu').onclick=()=>{by('extraActions').hidden=!by('extraActions').hidden};
function goPlugins(){close('drawer');close('settingsDialog');show('pluginDialog');renderPlugins()}
by('navPlugins').onclick=goPlugins;by('openPlugins').onclick=goPlugins;by('settingsPlugins').onclick=goPlugins;
by('closePlugins').onclick=()=>close('pluginDialog');
function goMcp(){close('drawer');close('settingsDialog');close('pluginDialog');by('tools').click()}
by('navMcp').onclick=goMcp;by('settingsMcp').onclick=goMcp;
by('navSettings').onclick=()=>{close('drawer');by('settingsWeb').checked=by('webEnabled').checked;show('settingsDialog')};
by('closeSettings').onclick=()=>close('settingsDialog');
by('navTasks').onclick=()=>{close('drawer');show('taskDialog');renderTasks()};
by('closeTasks').onclick=()=>close('taskDialog');
by('closeStudio').onclick=()=>close('studioDialog');
by('closeData').onclick=()=>close('dataDialog');
let projects=readSetting('orahai-projects',[]),projectMap=readSetting('orahai-project-map',{}),activeProject=localStorage.getItem('orahai-active-project')||'';
function linkSession(){if(activeProject)projectMap[session]=activeProject;else delete projectMap[session];writeSetting('orahai-project-map',projectMap)}
function updateProject(){let p=projects.find(p=>p.id===activeProject);by('projectBanner').textContent=p?'Project: '+p.name:''}
function renderProjects(){
 let e=by('projectList');e.replaceChildren();
 e.append(button('All chats',()=>{activeProject='';localStorage.removeItem('orahai-active-project');updateProject();renderHistory();renderProjects()},'nav-item'+(!activeProject?' active':'')));
 for(let p of projects)e.append(button('▱ '+p.name,()=>{activeProject=p.id;localStorage.setItem('orahai-active-project',p.id);by('new').click();linkSession();updateProject();renderProjects();renderHistory()},'nav-item'+(activeProject===p.id?' active':'')))
}
by('newProject').onclick=()=>{let name=prompt('Project name');if(!name?.trim())return;let p={id:crypto.randomUUID(),name:name.trim().slice(0,80)};projects.push(p);writeSetting('orahai-projects',projects);activeProject=p.id;localStorage.setItem('orahai-active-project',p.id);by('new').click();linkSession();updateProject();renderProjects()};
let deletingChat=false,historyRenderSeq=0;
async function removeChat(id,title){
 if(controller||deletingChat){status('Finish the current request before deleting a chat.');return}
 if(!confirm('Delete this conversation permanently from OrahAI history?\n\n'+title))return;
 deletingChat=true;by('deleteCurrentChat').disabled=true;
 try{
  await api('/api/conversations/delete',{id,confirm:true},{'X-Orah-Chat-Delete':'confirm'});
  try{localStorage.removeItem('orahai-v4-'+id);delete projectMap[id];writeSetting('orahai-project-map',projectMap)}catch{}
  if(session===id){session=crypto.randomUUID();history=[];lastAnswer='';by('prompt').value='';by('image').value='';clearImagePreview();save();render()}
  await loadChats();await renderHistory();
  by('historyNotice').textContent='Conversation deleted.';status('Conversation deleted.');
 }catch(e){by('historyNotice').textContent='Could not delete: '+e.message;status(e.message)}
 finally{deletingChat=false;by('deleteCurrentChat').disabled=false}
}
by('deleteCurrentChat').onclick=()=>removeChat(session,history.find(x=>x.role==='user')?.content.slice(0,80)||'Current conversation');
async function renderHistory(){
 let seq=++historyRenderSeq,q=by('historySearch').value.toLowerCase(),root=by('historyList');root.replaceChildren();
 try{
 let response=await fetch('/api/conversations',{cache:'no-store'});if(!response.ok)throw Error('History unavailable');
 let d=await response.json();if(seq!==historyRenderSeq)return;
 for(let c of d.conversations.filter(x=>(!activeProject||projectMap[x.id]===activeProject)&&x.title.toLowerCase().includes(q))){
  let line=textEl('div','','history-row');
  line.append(button(c.title,async()=>{if(controller||deletingChat)return;try{let r=await fetch('/api/history?id='+encodeURIComponent(c.id),{cache:'no-store'});if(!r.ok)throw Error('History unavailable');let h=await r.json();if(!h.messages.length){await renderHistory();return}session=c.id;history=h.messages;activeProject=projectMap[session]||'';save();updateProject();render();close('drawer');status('Conversation restored')}catch(e){status(e.message)}},'nav-item'+(session===c.id?' active':'')));
  let del=button('Delete',()=>removeChat(c.id,c.title),'chat-delete-button');del.setAttribute('aria-label','Delete conversation: '+c.title);line.append(del);root.append(line)
 }
 if(!root.children.length)root.append(textEl('p','No conversations in this view.','dim'));
 }catch{if(seq===historyRenderSeq)root.append(textEl('p','History unavailable.','dim'))}
}
by('historySearch').oninput=renderHistory;updateProject();
by('send').addEventListener('click',()=>{if(by('prompt').value.trim()||by('image').files.length)linkSession()},{capture:true});
let tasks=readSetting('orahai-studio-tasks',[]);
function recordTask(name,state){tasks.unshift({name,state,time:new Date().toISOString()});tasks=tasks.slice(0,50);if(!remoteAccess)writeSetting('orahai-studio-tasks',tasks);if(by('taskDialog').open)renderTasks()}
function renderTasks(){let root=by('taskList');root.replaceChildren();if(controller)root.append(textEl('p','Chat request currently running.'));for(let t of tasks){let item=textEl('div','', 'plugin-card');let info=textEl('div','');info.append(textEl('strong',t.name),textEl('small',t.state+' · '+new Date(t.time).toLocaleString()));item.append(info);root.append(item)}}
let prevDisabled=by('send').disabled;
new MutationObserver(()=>{let now=by('send').disabled;if(now!==prevDisabled){recordTask('Chat',now?'Started':'Request ended: '+by('status').textContent);prevDisabled=now}}).observe(by('send'),{attributes:true,attributeFilter:['disabled']});
const formats={pdf:['PDF','Create a basic text PDF. ASCII export; scanned PDF OCR is not included.'],docx:['Word','Create an editable DOCX document from text.'],xlsx:['Excel','Create an XLSX worksheet from CSV rows. Formulas are neutralized.'],pptx:['Slides','Create a PowerPoint deck from text; simple section layouts.'],csv:['CSV','Export comma-separated rows.'],md:['Markdown','Export plain Markdown text.'],html:['Build','Build and preview a static webpage, or download its HTML. Scripts and external resources are disabled in preview.'],obj:['3D Make','Generate a simple parametric cube OBJ. Enter size 0.1–100. Not neural 3D generation.']};
let studioFormat='docx';
function openStudio(fmt){if(!formats[fmt])return;close('pluginDialog');studioFormat=fmt;by('studioHeading').textContent=formats[fmt][0];by('studioInfo').textContent=formats[fmt][1];by('studioText').value=fmt==='obj'?'1':latestAnswer();by('studioStatus').textContent='';by('previewStudio').hidden=fmt!=='html';by('websitePreview').hidden=true;show('studioDialog')}
function latestAnswer(){return [...history].reverse().find(m=>m.role==='assistant')?.content||''}
by('useAnswer').onclick=()=>{by('studioText').value=latestAnswer()};
by('draftStudio').onclick=()=>{close('studioDialog');by('mode').value='offline';by('prompt').value=studioFormat==='xlsx'||studioFormat==='csv'?'Create CSV data with a header row for: ':studioFormat==='html'?'Write a complete standalone HTML webpage for: ':'Draft content for a '+formats[studioFormat][0]+' about: ';by('prompt').focus()};
by('downloadStudio').onclick=async()=>{
 let btn=by('downloadStudio');btn.disabled=true;by('studioStatus').textContent='Generating local file…';
 try{
  let result=await api('/api/studio/export',{format:studioFormat,title:by('studioTitle').value,text:by('studioText').value});
  let raw=Uint8Array.from(atob(result.data),c=>c.charCodeAt(0)),url=URL.createObjectURL(new Blob([raw],{type:result.mime})),a=document.createElement('a');
  a.href=url;a.download=result.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);by('studioStatus').textContent='Generated '+result.name;recordTask('Export '+studioFormat,'Completed')
 }catch(e){by('studioStatus').textContent=e.message;recordTask('Export '+studioFormat,'Failed')}
 finally{btn.disabled=false}
};
by('officeFile').onchange=async()=>{let f=by('officeFile').files[0];if(!f)return;try{if(f.size>4*1024*1024)throw Error('File exceeds 4 MB');status('Extracting file locally…');let result=await api('/api/studio/extract',{name:f.name,data:await b64(f)});by('webEnabled').checked=false;by('prompt').value+='\n\nLocal document: '+f.name+'\n'+result.text;by('attachment').textContent=f.name+' · '+result.characters+' characters';status('File extracted locally; web disabled');recordTask('Extract '+f.name,'Completed')}catch(e){status(e.message);recordTask('Extract file','Failed')}finally{by('officeFile').value=''}};
function pickMode(mode,prefix){close('pluginDialog');by('mode').value=mode;by('prompt').value=prefix||'';by('prompt').focus()}
function useConnector(id){close('pluginDialog');by('tools').click();if(provider(id)){selectConnector(id);if(id==='termux'||id==='cloudflare-docs'||id==='github-cli'||id==='github'&&githubMcpAuthorized)connectProvider(id)}}
let dataRows=null;
by('fetchData').onclick=async()=>{by('dataResult').textContent='Retrieving public data…';by('dataToChat').disabled=true;try{dataRows=await api('/api/studio/worldbank',{country:by('dataCountry').value,indicator:by('dataIndicator').value});by('dataResult').textContent=JSON.stringify(dataRows,null,2);by('dataToChat').disabled=!dataRows.rows.length;recordTask('World Bank query','Completed')}catch(e){by('dataResult').textContent=e.message;recordTask('World Bank query','Failed')}};
by('dataToChat').onclick=()=>{if(!dataRows)return;close('dataDialog');by('webEnabled').checked=false;by('mode').value='offline';by('prompt').value='Summarize this World Bank data. Use the stated source URL.\n'+JSON.stringify(dataRows);by('prompt').focus()};
const plugins=[
 ['termux','⌘','Termux','Local device tools','Developer tools','connector','termux'],
 ['github','◈','GitHub MCP','Official read-only MCP connection','Developer tools','connector','github'],
 ['github-website','◈','GitHub Website','Website authorization and API token permissions','Developer tools','website-auth',''],
 ['github-cli','◈','GitHub CLI','Automatic read-only account connection','Developer tools','connector','github-cli'],
 ['github-list','◈','GitHub Repositories','Live authenticated repository list (GitHub CLI)','Developer tools','github-list',''],
 ['cloudflare','☁','Cloudflare API','Account MCP · authorization required','Developer tools','connector','cloudflare'],
 ['cfdocs','▤','Cloudflare Docs','Public documentation MCP discovery','Research','connector','cloudflare-docs'],
 ['remote','↗','Termux Remote','Remote MCP connection','Developer tools','connector','termux-remote'],
 ['pdf','PDF','PDF','Create PDF and extract text','Productivity','studio','pdf'],
 ['word','W','Word','Editable DOCX files','Productivity','studio','docx'],
 ['excel','X','Excel','Create XLSX from CSV rows','Productivity','studio','xlsx'],
 ['slides','▤','Slides','PowerPoint export','Creativity & Design','studio','pptx'],
 ['web','⌕','Web Search','Free internet search and citations','Research','mode','web'],
 ['research','◎','Academic Data','Crossref and multi-source research','Research','mode','research'],
 ['developer','⌨','Code & GitHub Search','Public repositories and code research','Developer tools','mode','developer'],
 ['agent','✳','Local Agent','Supported MCP and web routing','Developer tools','mode','agent'],
 ['voice','♪','Offline Voice','Whisper input and eSpeak output','Productivity','voice',''],
 ['vision','◉','Image Understanding','Attach images to local vision models','Creativity & Design','image',''],
 ['build','⌨','Build','HTML source export','Developer tools','studio','html'],
 ['3d','◇','3D Make','Basic parametric OBJ mesh','3D','studio','obj'],
 ['worldbank','◉','World Bank Open Data','Public economic indicators','Finance','data',''],
 ['market','↗','Market Research','Public web research; not a live trading feed','Finance','mode','research'],
 ['legal','⚖','Legal Research','Public source research, not legal advice','Legal','mode','research'],
 ['notes','▧','Markdown','Export local notes','Productivity','studio','md'],
 ['csv','▦','CSV','Export local tabular data','Productivity','studio','csv'],
 ['gmail','M','Gmail','OAuth integration not implemented','Productivity','pending',''],
 ['calendar','31','Google Calendar','OAuth integration not implemented','Productivity','pending',''],
 ['drive','△','Google Drive','OAuth integration not implemented','Productivity','pending',''],
 ['outlook','O','Outlook','Microsoft OAuth integration pending','Productivity','pending',''],
 ['onedrive','☁','OneDrive','Microsoft OAuth integration pending','Productivity','pending',''],
 ['teams','T','Microsoft Teams','Microsoft OAuth integration pending','Productivity','pending',''],
 ['slack','#','Slack','Workspace authorization adapter pending','Productivity','pending',''],
 ['notion','N','Notion','Workspace authorization adapter pending','Productivity','pending',''],
 ['figma','F','Figma','Design adapter pending','Creativity & Design','pending',''],
 ['supabase','S','Supabase','Account integration pending','Developer tools','pending',''],
 ['imagegen','✧','Image Generation','Local generation engine not ready','Creativity & Design','pending',''],
 ['tripo','◇','Neural 3D Generation','Model / provider integration pending','3D','pending',''],
 ['swarm','⌘','Agent Swarm','Independent multi-agent orchestration pending','Developer tools','pending',''],
 ['pluginbuilder','＋','Plugin Builder','Create reusable local prompt workflows','Developer tools','builder',''],
 ['maps','⌖','Maps','Map provider integration pending','Other','pending','']
];
const defaultInstalled=plugins.filter(x=>!['pending','connector'].includes(x[5])).map(x=>x[0]).concat('termux');
let installed=new Set(readSetting('orahai-installed-plugins',defaultInstalled)),tab='Featured';
let userPlugins=readSetting('orahai-user-plugins',[]);
for(let p of userPlugins)plugins.push([p.id,'✳',p.name,p.desc||'Local workflow','Developer tools','workflow',p.id]);
const tabs=['Installed','Featured','Finance','Productivity','Creativity & Design','3D','Developer tools','Research','Legal','Other'];
function usePlugin(p){
 let type=p[5],arg=p[6];
 if(type==='builder'){close('pluginDialog');show('builderDialog');return}
 if(type==='workflow'){let x=userPlugins.find(y=>y.id===arg);if(x)pickMode(x.mode,x.prompt);return}
 if(type==='github-list'){close('pluginDialog');by('prompt').value='GitHub repo list';by('send').click();return}
 if(type==='website-auth'){close('pluginDialog');show('authDialog');checkAuth();return}
 if(type==='connector')return useConnector(arg);
 if(type==='studio')return openStudio(arg);
 if(type==='mode')return pickMode(arg,'');
 if(type==='data'){close('pluginDialog');show('dataDialog');return}
 if(type==='voice'){close('pluginDialog');by('mic').click();return}
 if(type==='image'){close('pluginDialog');by('image').click();return}
}
// Bundled safe SVG paths; custom uploads remain raster-only.
const DEFAULT_PLUGIN_LOGOS={"termux":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzI0MjcyYyIvPjxwYXRoIGQ9Ik01IDdsNSA1LTUgNW03IDBoNyIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPjwvc3ZnPg==","github":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y1ZjVmNSIgZD0iTTEyIC4yOTdjLTYuNjMgMC0xMiA1LjM3My0xMiAxMiAwIDUuMzAzIDMuNDM4IDkuOCA4LjIwNSAxMS4zODUuNi4xMTMuODItLjI1OC44Mi0uNTc3IDAtLjI4NS0uMDEtMS4wNC0uMDE1LTIuMDQtMy4zMzguNzI0LTQuMDQyLTEuNjEtNC4wNDItMS42MUM0LjQyMiAxOC4wNyAzLjYzMyAxNy43IDMuNjMzIDE3LjdjLTEuMDg3LS43NDQuMDg0LS43MjkuMDg0LS43MjkgMS4yMDUuMDg0IDEuODM4IDEuMjM2IDEuODM4IDEuMjM2IDEuMDcgMS44MzUgMi44MDkgMS4zMDUgMy40OTUuOTk4LjEwOC0uNzc2LjQxNy0xLjMwNS43Ni0xLjYwNS0yLjY2NS0uMy01LjQ2Ni0xLjMzMi01LjQ2Ni01LjkzIDAtMS4zMS40NjUtMi4zOCAxLjIzNS0zLjIyLS4xMzUtLjMwMy0uNTQtMS41MjMuMTA1LTMuMTc2IDAgMCAxLjAwNS0uMzIyIDMuMyAxLjIzLjk2LS4yNjcgMS45OC0uMzk5IDMtLjQwNSAxLjAyLjAwNiAyLjA0LjEzOCAzIC40MDUgMi4yOC0xLjU1MiAzLjI4NS0xLjIzIDMuMjg1LTEuMjMuNjQ1IDEuNjUzLjI0IDIuODczLjEyIDMuMTc2Ljc2NS44NCAxLjIzIDEuOTEgMS4yMyAzLjIyIDAgNC42MS0yLjgwNSA1LjYyNS01LjQ3NSA1LjkyLjQyLjM2LjgxIDEuMDk2LjgxIDIuMjIgMCAxLjYwNi0uMDE1IDIuODk2LS4wMTUgMy4yODYgMCAuMzE1LjIxLjY5LjgyNS41N0MyMC41NjUgMjIuMDkyIDI0IDE3LjU5MiAyNCAxMi4yOTdjMC02LjYyNy01LjM3My0xMi0xMi0xMiIvPjwvc3ZnPg==","github-website":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y1ZjVmNSIgZD0iTTEyIC4yOTdjLTYuNjMgMC0xMiA1LjM3My0xMiAxMiAwIDUuMzAzIDMuNDM4IDkuOCA4LjIwNSAxMS4zODUuNi4xMTMuODItLjI1OC44Mi0uNTc3IDAtLjI4NS0uMDEtMS4wNC0uMDE1LTIuMDQtMy4zMzguNzI0LTQuMDQyLTEuNjEtNC4wNDItMS42MUM0LjQyMiAxOC4wNyAzLjYzMyAxNy43IDMuNjMzIDE3LjdjLTEuMDg3LS43NDQuMDg0LS43MjkuMDg0LS43MjkgMS4yMDUuMDg0IDEuODM4IDEuMjM2IDEuODM4IDEuMjM2IDEuMDcgMS44MzUgMi44MDkgMS4zMDUgMy40OTUuOTk4LjEwOC0uNzc2LjQxNy0xLjMwNS43Ni0xLjYwNS0yLjY2NS0uMy01LjQ2Ni0xLjMzMi01LjQ2Ni01LjkzIDAtMS4zMS40NjUtMi4zOCAxLjIzNS0zLjIyLS4xMzUtLjMwMy0uNTQtMS41MjMuMTA1LTMuMTc2IDAgMCAxLjAwNS0uMzIyIDMuMyAxLjIzLjk2LS4yNjcgMS45OC0uMzk5IDMtLjQwNSAxLjAyLjAwNiAyLjA0LjEzOCAzIC40MDUgMi4yOC0xLjU1MiAzLjI4NS0xLjIzIDMuMjg1LTEuMjMuNjQ1IDEuNjUzLjI0IDIuODczLjEyIDMuMTc2Ljc2NS44NCAxLjIzIDEuOTEgMS4yMyAzLjIyIDAgNC42MS0yLjgwNSA1LjYyNS01LjQ3NSA1LjkyLjQyLjM2LjgxIDEuMDk2LjgxIDIuMjIgMCAxLjYwNi0uMDE1IDIuODk2LS4wMTUgMy4yODYgMCAuMzE1LjIxLjY5LjgyNS41N0MyMC41NjUgMjIuMDkyIDI0IDE3LjU5MiAyNCAxMi4yOTdjMC02LjYyNy01LjM3My0xMi0xMi0xMiIvPjwvc3ZnPg==","github-cli":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y1ZjVmNSIgZD0iTTEyIC4yOTdjLTYuNjMgMC0xMiA1LjM3My0xMiAxMiAwIDUuMzAzIDMuNDM4IDkuOCA4LjIwNSAxMS4zODUuNi4xMTMuODItLjI1OC44Mi0uNTc3IDAtLjI4NS0uMDEtMS4wNC0uMDE1LTIuMDQtMy4zMzguNzI0LTQuMDQyLTEuNjEtNC4wNDItMS42MUM0LjQyMiAxOC4wNyAzLjYzMyAxNy43IDMuNjMzIDE3LjdjLTEuMDg3LS43NDQuMDg0LS43MjkuMDg0LS43MjkgMS4yMDUuMDg0IDEuODM4IDEuMjM2IDEuODM4IDEuMjM2IDEuMDcgMS44MzUgMi44MDkgMS4zMDUgMy40OTUuOTk4LjEwOC0uNzc2LjQxNy0xLjMwNS43Ni0xLjYwNS0yLjY2NS0uMy01LjQ2Ni0xLjMzMi01LjQ2Ni01LjkzIDAtMS4zMS40NjUtMi4zOCAxLjIzNS0zLjIyLS4xMzUtLjMwMy0uNTQtMS41MjMuMTA1LTMuMTc2IDAgMCAxLjAwNS0uMzIyIDMuMyAxLjIzLjk2LS4yNjcgMS45OC0uMzk5IDMtLjQwNSAxLjAyLjAwNiAyLjA0LjEzOCAzIC40MDUgMi4yOC0xLjU1MiAzLjI4NS0xLjIzIDMuMjg1LTEuMjMuNjQ1IDEuNjUzLjI0IDIuODczLjEyIDMuMTc2Ljc2NS44NCAxLjIzIDEuOTEgMS4yMyAzLjIyIDAgNC42MS0yLjgwNSA1LjYyNS01LjQ3NSA1LjkyLjQyLjM2LjgxIDEuMDk2LjgxIDIuMjIgMCAxLjYwNi0uMDE1IDIuODk2LS4wMTUgMy4yODYgMCAuMzE1LjIxLjY5LjgyNS41N0MyMC41NjUgMjIuMDkyIDI0IDE3LjU5MiAyNCAxMi4yOTdjMC02LjYyNy01LjM3My0xMi0xMi0xMiIvPjwvc3ZnPg==","github-list":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y1ZjVmNSIgZD0iTTEyIC4yOTdjLTYuNjMgMC0xMiA1LjM3My0xMiAxMiAwIDUuMzAzIDMuNDM4IDkuOCA4LjIwNSAxMS4zODUuNi4xMTMuODItLjI1OC44Mi0uNTc3IDAtLjI4NS0uMDEtMS4wNC0uMDE1LTIuMDQtMy4zMzguNzI0LTQuMDQyLTEuNjEtNC4wNDItMS42MUM0LjQyMiAxOC4wNyAzLjYzMyAxNy43IDMuNjMzIDE3LjdjLTEuMDg3LS43NDQuMDg0LS43MjkuMDg0LS43MjkgMS4yMDUuMDg0IDEuODM4IDEuMjM2IDEuODM4IDEuMjM2IDEuMDcgMS44MzUgMi44MDkgMS4zMDUgMy40OTUuOTk4LjEwOC0uNzc2LjQxNy0xLjMwNS43Ni0xLjYwNS0yLjY2NS0uMy01LjQ2Ni0xLjMzMi01LjQ2Ni01LjkzIDAtMS4zMS40NjUtMi4zOCAxLjIzNS0zLjIyLS4xMzUtLjMwMy0uNTQtMS41MjMuMTA1LTMuMTc2IDAgMCAxLjAwNS0uMzIyIDMuMyAxLjIzLjk2LS4yNjcgMS45OC0uMzk5IDMtLjQwNSAxLjAyLjAwNiAyLjA0LjEzOCAzIC40MDUgMi4yOC0xLjU1MiAzLjI4NS0xLjIzIDMuMjg1LTEuMjMuNjQ1IDEuNjUzLjI0IDIuODczLjEyIDMuMTc2Ljc2NS44NCAxLjIzIDEuOTEgMS4yMyAzLjIyIDAgNC42MS0yLjgwNSA1LjYyNS01LjQ3NSA1LjkyLjQyLjM2LjgxIDEuMDk2LjgxIDIuMjIgMCAxLjYwNi0uMDE1IDIuODk2LS4wMTUgMy4yODYgMCAuMzE1LjIxLjY5LjgyNS41N0MyMC41NjUgMjIuMDkyIDI0IDE3LjU5MiAyNCAxMi4yOTdjMC02LjYyNy01LjM3My0xMi0xMi0xMiIvPjwvc3ZnPg==","cloudflare":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y0ODEyMCIgZD0iTTE2LjUwODggMTYuODQ0N2MuMTQ3NS0uNTA2OC4wOTA4LS45NzA3LS4xNTUzLTEuMzE1NC0uMjI0Ni0uMzE2NC0uNjA0NS0uNDk5LTEuMDYxNS0uNTIwNWwtOC42NTkyLS4xMTIzYS4xNTU5LjE1NTkgMCAwIDEtLjEzMzMtLjA3MTNjLS4wMjgzLS4wNDItLjAzNTEtLjA5ODYtLjAyMS0uMTU1My4wMjc4LS4wODQuMTEyMy0uMTQ4NC4yMDM2LS4xNTYybDguNzM1OS0uMTEyM2MxLjAzNTEtLjA0ODkgMi4xNjAxLS44ODY4IDIuNTUzNy0xLjkxMzZsLjQ5OS0xLjMwMTNjLjAyMTUtLjA1NjEuMDI5My0uMTEyOC4wMTQ3LS4xNjgtLjU2MjUtMi41NDYzLTIuODM1LTQuNDQ1My01LjU0OTktNC40NDUzLTIuNTAzOSAwLTQuNjI4NCAxLjYxNzctNS4zODc2IDMuODYxNC0uNDkyNy0uMzY1OC0xLjExODctLjU2MjUtMS43OTQtLjQ5OS0xLjIwMjYuMTE5LTIuMTY2NSAxLjA4My0yLjI4NjEgMi4yODU2LS4wMjgzLjMxLS4wMDY5LjYxMjguMDYzNS44OTRDMS41NjgzIDEzLjE3MSAwIDE0Ljc3NTQgMCAxNi43NTJjMCAuMTc0OC4wMTQyLjM1MTUuMDM1Mi41MjczLjAxNDEuMDgzLjA4NDQuMTQ3NS4xNjg5LjE0NzVoMTUuOTgxNGMuMDkwOSAwIC4xNzU4LS4wNjQ1LjIwMzItLjE1NTNsLjEyLS40MjY4em0yLjc1NjgtNS41NjM0Yy0uMDc3MSAwLS4xNjExIDAtLjIzODMuMDExMi0uMDU2NiAwLS4xMDU0LjA0MTUtLjEyNy4wOTc2bC0uMzM3OCAxLjE3NDRjLS4xNDc1LjUwNjgtLjA5MTguOTcwNy4xNTQzIDEuMzE2NC4yMjU2LjMxNjQuNjA1NS40OTggMS4wNjI1LjUxOTVsMS44NDM3LjExMzNjLjA1NTcgMCAuMTA1NS4wMjYzLjEzMjkuMDcwMy4wMjgzLjA0My4wMzUxLjEwNzQuMDIxNC4xNTYyLS4wMjgzLjA4NC0uMTEzMi4xNDg1LS4yMDQuMTU1M2wtMS45MjEuMTEyM2MtMS4wNDEuMDQ4OC0yLjE1ODIuODg2Ny0yLjU1MjcgMS45MTRsLS4xNDA2LjM1ODVjLS4wMjgzLjA3MTMuMDIxNS4xNDE2LjA5ODYuMTQxNmg2LjU5NzdjLjA3NzEgMCAuMTQ3NC0uMDQ4OS4xNjktLjEyNi4xMTIyLS40MDgyLjE3NTctLjgzNy4xNzU3LTEuMjgwMyAwLTIuNjAyNS0yLjEyNS00LjcyNy00LjczNDQtNC43MjciLz48L3N2Zz4=","cfdocs":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y0ODEyMCIgZD0iTTE2LjUwODggMTYuODQ0N2MuMTQ3NS0uNTA2OC4wOTA4LS45NzA3LS4xNTUzLTEuMzE1NC0uMjI0Ni0uMzE2NC0uNjA0NS0uNDk5LTEuMDYxNS0uNTIwNWwtOC42NTkyLS4xMTIzYS4xNTU5LjE1NTkgMCAwIDEtLjEzMzMtLjA3MTNjLS4wMjgzLS4wNDItLjAzNTEtLjA5ODYtLjAyMS0uMTU1My4wMjc4LS4wODQuMTEyMy0uMTQ4NC4yMDM2LS4xNTYybDguNzM1OS0uMTEyM2MxLjAzNTEtLjA0ODkgMi4xNjAxLS44ODY4IDIuNTUzNy0xLjkxMzZsLjQ5OS0xLjMwMTNjLjAyMTUtLjA1NjEuMDI5My0uMTEyOC4wMTQ3LS4xNjgtLjU2MjUtMi41NDYzLTIuODM1LTQuNDQ1My01LjU0OTktNC40NDUzLTIuNTAzOSAwLTQuNjI4NCAxLjYxNzctNS4zODc2IDMuODYxNC0uNDkyNy0uMzY1OC0xLjExODctLjU2MjUtMS43OTQtLjQ5OS0xLjIwMjYuMTE5LTIuMTY2NSAxLjA4My0yLjI4NjEgMi4yODU2LS4wMjgzLjMxLS4wMDY5LjYxMjguMDYzNS44OTRDMS41NjgzIDEzLjE3MSAwIDE0Ljc3NTQgMCAxNi43NTJjMCAuMTc0OC4wMTQyLjM1MTUuMDM1Mi41MjczLjAxNDEuMDgzLjA4NDQuMTQ3NS4xNjg5LjE0NzVoMTUuOTgxNGMuMDkwOSAwIC4xNzU4LS4wNjQ1LjIwMzItLjE1NTNsLjEyLS40MjY4em0yLjc1NjgtNS41NjM0Yy0uMDc3MSAwLS4xNjExIDAtLjIzODMuMDExMi0uMDU2NiAwLS4xMDU0LjA0MTUtLjEyNy4wOTc2bC0uMzM3OCAxLjE3NDRjLS4xNDc1LjUwNjgtLjA5MTguOTcwNy4xNTQzIDEuMzE2NC4yMjU2LjMxNjQuNjA1NS40OTggMS4wNjI1LjUxOTVsMS44NDM3LjExMzNjLjA1NTcgMCAuMTA1NS4wMjYzLjEzMjkuMDcwMy4wMjgzLjA0My4wMzUxLjEwNzQuMDIxNC4xNTYyLS4wMjgzLjA4NC0uMTEzMi4xNDg1LS4yMDQuMTU1M2wtMS45MjEuMTEyM2MtMS4wNDEuMDQ4OC0yLjE1ODIuODg2Ny0yLjU1MjcgMS45MTRsLS4xNDA2LjM1ODVjLS4wMjgzLjA3MTMuMDIxNS4xNDE2LjA5ODYuMTQxNmg2LjU5NzdjLjA3NzEgMCAuMTQ3NC0uMDQ4OS4xNjktLjEyNi4xMTIyLS40MDgyLjE3NTctLjgzNy4xNzU3LTEuMjgwMyAwLTIuNjAyNS0yLjEyNS00LjcyNy00LjczNDQtNC43MjciLz48L3N2Zz4=","remote":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzM4NTc3NCIvPjxwYXRoIGQ9Ik02IDE4TDE4IDZNOSA2aDl2OSIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPjwvc3ZnPg==","pdf":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2UzNGQ0ZCIgZD0iTTQgMmgxMGw2IDZ2MTRINHoiLz48cGF0aCBmaWxsPSIjZmZmZmZmNjYiIGQ9Ik0xNCAydjZoNnoiLz48dGV4dCB4PSIxMiIgeT0iMTciIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtZmFtaWx5PSJzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZvbnQtd2VpZ2h0PSJib2xkIiBmaWxsPSJ3aGl0ZSI+UERGPC90ZXh0Pjwvc3ZnPg==","word":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzI4NjZjNyIgZD0iTTQgMmgxMGw2IDZ2MTRINHoiLz48cGF0aCBmaWxsPSIjZmZmZmZmNjYiIGQ9Ik0xNCAydjZoNnoiLz48dGV4dCB4PSIxMiIgeT0iMTciIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtZmFtaWx5PSJzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZvbnQtd2VpZ2h0PSJib2xkIiBmaWxsPSJ3aGl0ZSI+VzwvdGV4dD48L3N2Zz4=","excel":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzE2ODU0ZSIgZD0iTTQgMmgxMGw2IDZ2MTRINHoiLz48cGF0aCBmaWxsPSIjZmZmZmZmNjYiIGQ9Ik0xNCAydjZoNnoiLz48dGV4dCB4PSIxMiIgeT0iMTciIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtZmFtaWx5PSJzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZvbnQtd2VpZ2h0PSJib2xkIiBmaWxsPSJ3aGl0ZSI+WDwvdGV4dD48L3N2Zz4=","slides":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2RmNzEzNCIgZD0iTTQgMmgxMGw2IDZ2MTRINHoiLz48cGF0aCBmaWxsPSIjZmZmZmZmNjYiIGQ9Ik0xNCAydjZoNnoiLz48dGV4dCB4PSIxMiIgeT0iMTciIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtZmFtaWx5PSJzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZvbnQtd2VpZ2h0PSJib2xkIiBmaWxsPSJ3aGl0ZSI+UDwvdGV4dD48L3N2Zz4=","web":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzI2NzljNyIvPjxwYXRoIGQ9Ik0xMiAzYTkgOSAwIDEgMCAwIDE4IDkgOSAwIDAgMCAwLTE4TTMgMTJoMThNMTIgM2MtNSA1LTUgMTMgMCAxOG0wLTE4YzUgNSA1IDEzIDAgMTgiIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","research":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzY0NWJkNCIvPjxwYXRoIGQ9Ik0zIDlsOS01IDkgNS05IDUtOS01bTQgM3Y1bDUgMyA1LTN2LTUiIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","developer":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y1ZjVmNSIgZD0iTTEyIC4yOTdjLTYuNjMgMC0xMiA1LjM3My0xMiAxMiAwIDUuMzAzIDMuNDM4IDkuOCA4LjIwNSAxMS4zODUuNi4xMTMuODItLjI1OC44Mi0uNTc3IDAtLjI4NS0uMDEtMS4wNC0uMDE1LTIuMDQtMy4zMzguNzI0LTQuMDQyLTEuNjEtNC4wNDItMS42MUM0LjQyMiAxOC4wNyAzLjYzMyAxNy43IDMuNjMzIDE3LjdjLTEuMDg3LS43NDQuMDg0LS43MjkuMDg0LS43MjkgMS4yMDUuMDg0IDEuODM4IDEuMjM2IDEuODM4IDEuMjM2IDEuMDcgMS44MzUgMi44MDkgMS4zMDUgMy40OTUuOTk4LjEwOC0uNzc2LjQxNy0xLjMwNS43Ni0xLjYwNS0yLjY2NS0uMy01LjQ2Ni0xLjMzMi01LjQ2Ni01LjkzIDAtMS4zMS40NjUtMi4zOCAxLjIzNS0zLjIyLS4xMzUtLjMwMy0uNTQtMS41MjMuMTA1LTMuMTc2IDAgMCAxLjAwNS0uMzIyIDMuMyAxLjIzLjk2LS4yNjcgMS45OC0uMzk5IDMtLjQwNSAxLjAyLjAwNiAyLjA0LjEzOCAzIC40MDUgMi4yOC0xLjU1MiAzLjI4NS0xLjIzIDMuMjg1LTEuMjMuNjQ1IDEuNjUzLjI0IDIuODczLjEyIDMuMTc2Ljc2NS44NCAxLjIzIDEuOTEgMS4yMyAzLjIyIDAgNC42MS0yLjgwNSA1LjYyNS01LjQ3NSA1LjkyLjQyLjM2LjgxIDEuMDk2LjgxIDIuMjIgMCAxLjYwNi0uMDE1IDIuODk2LS4wMTUgMy4yODYgMCAuMzE1LjIxLjY5LjgyNS41N0MyMC41NjUgMjIuMDkyIDI0IDE3LjU5MiAyNCAxMi4yOTdjMC02LjYyNy01LjM3My0xMi0xMi0xMiIvPjwvc3ZnPg==","agent":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzI0N2Y2YyIvPjxwYXRoIGQ9Ik01IDEwaDE0djlINXpNMTIgNXY1bS0zIDRoLjFtNiAwaC4xTTMgMTRIMW0yMCAwaDIiIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","voice":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iI2EwNDhhOCIvPjxwYXRoIGQ9Ik00IDEwdjRtNC03djEwbTQtMTR2MThtNC0xNHYxMG00LTd2NCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPjwvc3ZnPg==","vision":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzUzNjdiOCIvPjxwYXRoIGQ9Ik0zIDEyczQtNiA5LTYgOSA2IDkgNi00IDYtOSA2LTktNi05LTZtOS0zYTMgMyAwIDEgMCAwIDYgMyAzIDAgMCAwIDAtNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPjwvc3ZnPg==","build":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzQ5NzBhNCIvPjxwYXRoIGQ9Ik04IDZsLTUgNiA1IDZtOC0xMiA1IDYtNSA2bS0zLTE0bC0yIDE2IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+PC9zdmc+","3d":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzgyNTZiOSIvPjxwYXRoIGQ9Ik0xMiAzbDggNXY4bC04IDUtOC01Vjh6TTQgOGw4IDUgOC01bS04IDV2OCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPjwvc3ZnPg==","worldbank":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzE2N2ZiYSIvPjxwYXRoIGQ9Ik0xMiAzYTkgOSAwIDEgMCAwIDE4IDkgOSAwIDAgMCAwLTE4TTMgMTJoMThNMTIgM2MtNSA1LTUgMTMgMCAxOG0wLTE4YzUgNSA1IDEzIDAgMTgiIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","market":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzE2ODY1YyIvPjxwYXRoIGQ9Ik00IDE5VjVtMCAxNGgxNk03IDE1bDUtNSAzIDIgNS02IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+PC9zdmc+","legal":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iI2E3NmIzOSIvPjxwYXRoIGQ9Ik0xMiA0djE2bS01IDBoMTBNNCA4aDE2TTYgOGwtMyA3aDZMNiA4bTEyIDBsLTMgN2g2bC0zLTciIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","notes":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzhhNjVjOCIgZD0iTTQgMmgxMGw2IDZ2MTRINHoiLz48cGF0aCBmaWxsPSIjZmZmZmZmNjYiIGQ9Ik0xNCAydjZoNnoiLz48dGV4dCB4PSIxMiIgeT0iMTciIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtZmFtaWx5PSJzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZvbnQtd2VpZ2h0PSJib2xkIiBmaWxsPSJ3aGl0ZSI+TTwvdGV4dD48L3N2Zz4=","csv":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzE2ODU0ZSIgZD0iTTQgMmgxMGw2IDZ2MTRINHoiLz48cGF0aCBmaWxsPSIjZmZmZmZmNjYiIGQ9Ik0xNCAydjZoNnoiLz48dGV4dCB4PSIxMiIgeT0iMTciIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtZmFtaWx5PSJzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZvbnQtd2VpZ2h0PSJib2xkIiBmaWxsPSJ3aGl0ZSI+Q1NWPC90ZXh0Pjwvc3ZnPg==","gmail":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2VhNDMzNSIgZD0iTTI0IDUuNDU3djEzLjkwOWMwIC45MDQtLjczMiAxLjYzNi0xLjYzNiAxLjYzNmgtMy44MTlWMTEuNzNMMTIgMTYuNjRsLTYuNTQ1LTQuOTF2OS4yNzNIMS42MzZBMS42MzYgMS42MzYgMCAwIDEgMCAxOS4zNjZWNS40NTdjMC0yLjAyMyAyLjMwOS0zLjE3OCAzLjkyNy0xLjk2NEw1LjQ1NSA0LjY0IDEyIDkuNTQ4bDYuNTQ1LTQuOTEgMS41MjgtMS4xNDVDMjEuNjkgMi4yOCAyNCAzLjQzNCAyNCA1LjQ1N3oiLz48L3N2Zz4=","calendar":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzQyODVmNCIgZD0iTTE4LjMxNiA1LjY4NEgyNHYxMi42MzJoLTUuNjg0VjUuNjg0ek01LjY4NCAyNGgxMi42MzJ2LTUuNjg0SDUuNjg0VjI0ek0xOC4zMTYgNS42ODRWMEgxLjg5NUExLjg5NCAxLjg5NCAwIDAgMCAwIDEuODk1djE2LjQyMWg1LjY4NFY1LjY4NGgxMi42MzJ6bS03LjIwNyA2LjI1di0uMDY1Yy4yNzItLjE0NC41LS4zNDkuNjg3LS42MTdzLjI3OS0uNTk1LjI3OS0uOTgyYzAtLjM3OS0uMDk5LS43Mi0uMy0xLjAyNWEyLjA1IDIuMDUgMCAwIDAtLjgzMi0uNzE0IDIuNzAzIDIuNzAzIDAgMCAwLTEuMTk3LS4yNTdjLS42IDAtMS4wOTQuMTU2LTEuNDgxLjQ2Ny0uMzg2LjMxMS0uNjUuNjcxLS43OTMgMS4wNzhsMS4wODUuNDUyYy4wODYtLjI0OS4yMjQtLjQ2MS40MTMtLjYzMy4xODktLjE3Mi40NDUtLjI1Ny43NjctLjI1Ny4zMyAwIC42MDIuMDg4LjgxNi4yNjRhLjg2Ljg2IDAgMCAxIC4zMjIuNzAzYzAgLjMzLS4xMi41ODktLjM2Ljc3OC0uMjQuMTktLjUzNS4yODQtLjg4Ni4yODRoLS41Njd2MS4wODVoLjYzM2MuNDA3IDAgLjc0OC4xMDkgMS4wMi4zMjcuMjcyLjIxOC40MDcuNDk5LjQwNy44NDMgMCAuMzM2LS4xMjkuNjE0LS4zODcuODMycy0uNTY1LjMyNy0uOTI0LjMyN2MtLjM1MSAwLS42NTEtLjEwMy0uODk3LS4zMTEtLjI0OC0uMjA4LS40MjItLjUwMi0uNTIxLS44ODFsLTEuMDk2LjQ1MmMuMTc4LjYxNi41MDUgMS4wODIuOTc3IDEuNDAxLjQ3Mi4zMTkuOTg0LjQ3OCAxLjUzOC40NzdhMi44NCAyLjg0IDAgMCAwIDEuMjkzLS4yOTFjLjM4Mi0uMTkzLjY4NC0uNDU4LjkwMi0uNzk0LjIxOC0uMzM2LjMyNy0uNzIuMzI3LTEuMTQ5IDAtLjQyOS0uMTE1LS43OTctLjM0NC0xLjEwNWEyLjA2NyAyLjA2NyAwIDAgMC0uODgxLS42ODl6bTIuMDkzLTEuOTMxbC42MDIuOTEzTDE1IDEwLjA0NXY1Ljc0NGgxLjE4N1Y4LjQ0NmgtLjgyN2wtMi4xNTggMS41NTd6TTIyLjEwNSAwaC0zLjI4OXY1LjE4NEgyNFYxLjg5NUExLjg5NCAxLjg5NCAwIDAgMCAyMi4xMDUgMHptLTMuMjg5IDIzLjVsNC42ODQtNC42ODRoLTQuNjg0VjIzLjV6TTAgMjIuMTA1QzAgMjMuMTUyLjg0OCAyNCAxLjg5NSAyNGgzLjI4OXYtNS4xODRIMHYzLjI4OXoiLz48L3N2Zz4=","drive":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzM0YTg1MyIgZD0iTTEyLjAxIDEuNDg1Yy0yLjA4MiAwLTMuNzU0LjAyLTMuNzQzLjA0Ny4wMS4wMiAxLjcwOCAzLjAwMSAzLjc3NCA2LjYybDMuNzYgNi41NzRoMy43NmMyLjA4MSAwIDMuNzUzLS4wMiAzLjc0Mi0uMDQ3LS4wMDUtLjAyLTEuNzA4LTMuMDAxLTMuNzc1LTYuNjJsLTMuNzYtNi41NzR6bS00Ljc2IDEuNzNhNzg5LjgyOCA3ODkuODYxIDAgMCAwLTMuNjMgNi4zMTlMMCAxNS44NjhsMS44OSAzLjI5OCAxLjg4NSAzLjI5NyAzLjYyLTYuMzM1IDMuNjE4LTYuMzMtMS44OC0zLjI4N0M4LjEgNC43MDQgNy4yNTUgMy4yMiA3LjI1IDMuMjE0em0yLjI1OSAxMi42NTMtLjIwMy4zNDhjLS4xMTQuMTk4LS45NiAxLjY3Mi0xLjg4IDMuMjg3YTQyMy45MyA0MjMuOTQ4IDAgMCAxLTEuNjk4IDIuOTdjLS4wMS4wMjYgMy4yNC4wNDIgNy4yMjIuMDQyaDcuMjQ0bDEuNzk2LTMuMTU3Yy45OTItMS43MzQgMS44NS0zLjIzIDEuOTA2LTMuMzIzbC4xMDQtLjE2N2gtNy4yNDl6Ii8+PC9zdmc+","outlook":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzAwNzhkNCIvPjxwYXRoIGQ9Ik01IDZoMTR2MTJINXpNNSA3bDcgNiA3LTYiIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","onedrive":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzM4YTdmNSIvPjxwYXRoIGQ9Ik03IDdoMTB2MTBIN3pNNCAxMmgxNk0xMiA0djE2IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+PC9zdmc+","teams":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzk2OTNlZCIvPjxwYXRoIGQ9Ik03IDdoMTB2MTBIN3pNNCAxMmgxNk0xMiA0djE2IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+PC9zdmc+","slack":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iI2UwMWU1YSIvPjxwYXRoIGQ9Ik03IDdoMTB2MTBIN3pNNCAxMmgxNk0xMiA0djE2IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+PC9zdmc+","notion":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2Y1ZjVmNSIgZD0iTTQuNDU5IDQuMjA4Yy43NDYuNjA2IDEuMDI2LjU2IDIuNDI4LjQ2NmwxMy4yMTUtLjc5M2MuMjggMCAuMDQ3LS4yOC0uMDQ2LS4zMjZMMTcuODYgMS45NjhjLS40Mi0uMzI2LS45ODEtLjctMi4wNTUtLjYwN0wzLjAxIDIuMjk1Yy0uNDY2LjA0Ni0uNTYuMjgtLjM3NC40NjZ6bS43OTMgMy4wOHYxMy45MDRjMCAuNzQ3LjM3MyAxLjAyNyAxLjIxNC45OGwxNC41MjMtLjg0Yy44NDEtLjA0Ni45MzUtLjU2LjkzNS0xLjE2N1Y2LjM1NGMwLS42MDYtLjIzMy0uOTMzLS43NDgtLjg4N2wtMTUuMTc3Ljg4N2MtLjU2LjA0Ny0uNzQ3LjMyNy0uNzQ3LjkzM3ptMTQuMzM3Ljc0NWMuMDkzLjQyIDAgLjg0LS40Mi44ODhsLS43LjE0djEwLjI2NGMtLjYwOC4zMjctMS4xNjguNTE0LTEuNjM1LjUxNC0uNzQ4IDAtLjkzNS0uMjM0LTEuNDk1LS45MzNsLTQuNTc3LTcuMTg2djYuOTUyTDEyLjIxIDE5czAgLjg0LTEuMTY4Ljg0bC0zLjIyMi4xODZjLS4wOTMtLjE4NiAwLS42NTMuMzI3LS43NDZsLjg0LS4yMzNWOS44NTRMNy44MjIgOS43NmMtLjA5NC0uNDIuMTQtMS4wMjYuNzkzLTEuMDczbDMuNDU2LS4yMzMgNC43NjQgNy4yNzl2LTYuNDRsLTEuMjE1LS4xMzljLS4wOTMtLjUxNC4yOC0uODg3Ljc0Ny0uOTMzek0xLjkzNiAxLjAzNWwxMy4zMS0uOThjMS42MzQtLjE0IDIuMDU1LS4wNDcgMy4wODIuN2w0LjI0OSAyLjk4NmMuNy41MTMuOTM0LjY1My45MzQgMS4yMTN2MTYuMzc4YzAgMS4wMjYtLjM3MyAxLjYzNC0xLjY4IDEuNzI2bC0xNS40NTguOTM0Yy0uOTguMDQ3LTEuNDQ4LS4wOTMtMS45NjItLjc0N2wtMy4xMjktNC4wNmMtLjU2LS43NDctLjc5My0xLjMwNi0uNzkzLTEuOTZWMi42NjdjMC0uODM5LjM3NC0xLjU0IDEuNDQ3LTEuNjMyeiIvPjwvc3ZnPg==","figma":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2EyNTlmZiIgZD0iTTE1Ljg1MiA4Ljk4MWgtNC41ODhWMGg0LjU4OGMyLjQ3NiAwIDQuNDkgMi4wMTQgNC40OSA0LjQ5cy0yLjAxNCA0LjQ5MS00LjQ5IDQuNDkxek0xMi43MzUgNy41MWgzLjExN2MxLjY2NSAwIDMuMDE5LTEuMzU1IDMuMDE5LTMuMDE5cy0xLjM1NS0zLjAxOS0zLjAxOS0zLjAxOWgtMy4xMTdWNy41MXptMCAxLjQ3MUg4LjE0OGMtMi40NzYgMC00LjQ5LTIuMDE0LTQuNDktNC40OVM1LjY3MiAwIDguMTQ4IDBoNC41ODh2OC45ODF6bS00LjU4Ny03LjUxYy0xLjY2NSAwLTMuMDE5IDEuMzU1LTMuMDE5IDMuMDE5czEuMzU0IDMuMDIgMy4wMTkgMy4wMmgzLjExN1YxLjQ3MUg4LjE0OHptNC41ODcgMTUuMDE5SDguMTQ4Yy0yLjQ3NiAwLTQuNDktMi4wMTQtNC40OS00LjQ5czIuMDE0LTQuNDkgNC40OS00LjQ5aDQuNTg4djguOTh6TTguMTQ4IDguOTgxYy0xLjY2NSAwLTMuMDE5IDEuMzU1LTMuMDE5IDMuMDE5czEuMzU1IDMuMDE5IDMuMDE5IDMuMDE5aDMuMTE3VjguOTgxSDguMTQ4ek04LjE3MiAyNGMtMi40ODkgMC00LjUxNS0yLjAxNC00LjUxNS00LjQ5czIuMDE0LTQuNDkgNC40OS00LjQ5aDQuNTg4djQuNDQxYzAgMi41MDMtMi4wNDcgNC41MzktNC41NjMgNC41Mzl6bS0uMDI0LTcuNTFhMy4wMjMgMy4wMjMgMCAwIDAtMy4wMTkgMy4wMTljMCAxLjY2NSAxLjM2NSAzLjAxOSAzLjA0NCAzLjAxOSAxLjcwNSAwIDMuMDkzLTEuMzc2IDMuMDkzLTMuMDY4di0yLjk3SDguMTQ4em03LjcwNCAwaC0uMDk4Yy0yLjQ3NiAwLTQuNDktMi4wMTQtNC40OS00LjQ5czIuMDE0LTQuNDkgNC40OS00LjQ5aC4wOThjMi40NzYgMCA0LjQ5IDIuMDE0IDQuNDkgNC40OXMtMi4wMTQgNC40OS00LjQ5IDQuNDl6bS0uMDk3LTcuNTA5Yy0xLjY2NSAwLTMuMDE5IDEuMzU1LTMuMDE5IDMuMDE5czEuMzU1IDMuMDE5IDMuMDE5IDMuMDE5aC4wOThjMS42NjUgMCAzLjAxOS0xLjM1NSAzLjAxOS0zLjAxOXMtMS4zNTUtMy4wMTktMy4wMTktMy4wMTloLS4wOTh6Ii8+PC9zdmc+","supabase":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzNlY2Y4ZSIgZD0iTTExLjkgMS4wMzZjLS4wMTUtLjk4Ni0xLjI2LTEuNDEtMS44NzQtLjYzN0wuNzY0IDEyLjA1Qy0uMzMgMTMuNDI3LjY1IDE1LjQ1NSAyLjQwOSAxNS40NTVoOS41NzlsLjExMyA3LjUxYy4wMTQuOTg1IDEuMjU5IDEuNDA4IDEuODczLjYzNmw5LjI2Mi0xMS42NTNjMS4wOTMtMS4zNzUuMTEzLTMuNDAzLTEuNjQ1LTMuNDAzaC05LjY0MnoiLz48L3N2Zz4=","imagegen":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iI2FhNThjZSIvPjxwYXRoIGQ9Ik00IDIwbDEyLTEybS0zLTNsMyAzIDMtM20tMSA5djVtLTIuNS0yLjVoNU01IDR2NU0yLjUgNi41aDUiIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","tripo":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzgwNThiZCIvPjxwYXRoIGQ9Ik0xMiAzbDggNXY4bC04IDUtOC01Vjh6TTQgOGw4IDUgOC01bS04IDV2OCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPjwvc3ZnPg==","swarm":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzM4N2VhYSIvPjxwYXRoIGQ9Ik0xMiA1djdNNSAxOXYtNGw3LTMgNyAzdjRNNCAxOWgybTEyIDBoMk0xMCA1aDQiIGZpbGw9Im5vbmUiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=","pluginbuilder":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMSIgeT0iMSIgd2lkdGg9IjIyIiBoZWlnaHQ9IjIyIiByeD0iNSIgZmlsbD0iIzM5N2JjNSIvPjxwYXRoIGQ9Ik05IDN2NW02LTV2NU02IDhoMTJ2NGE2IDYgMCAwIDEtMTIgMHptNiAxMHY0IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjEuOCIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIi8+PC9zdmc+","maps":"data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iIzM0YTg1MyIgZD0iTTE5LjUyNyA0Ljc5OWMxLjIxMiAyLjYwOC45MzcgNS42NzgtLjQwNSA4LjE3My0xLjEwMSAyLjA0Ny0yLjc0NCAzLjc0LTQuMDk4IDUuNjE0LS42MTkuODU4LTEuMjQ0IDEuNzUtMS42NjkgMi43MjctLjE0MS4zMjUtLjI2My42NTgtLjM4My45OTItLjEyMS4zMzMtLjIyNC42NzMtLjM0IDEuMDA4LS4xMDkuMzE0LS4yMzYuNjg0LS42MjcuNjg3aC0uMDA3Yy0uNDY2LS4wMDEtLjU3OS0uNTMtLjY5NS0uODg3LS4yODQtLjg3NC0uNTgxLTEuNzEzLTEuMDE5LTIuNTI1LS41MS0uOTQ0LTEuMTQ1LTEuODE3LTEuNzktMi42NzFMMTkuNTI3IDQuNzk5ek04LjU0NSA3LjcwNWwtMy45NTkgNC43MDdjLjcyNCAxLjU0IDEuODIxIDIuODYzIDIuODcxIDQuMTguMjQ3LjMxLjQ5NC42MjIuNzM3LjkzNmw0Ljk4NC01LjkyNS0uMDI5LjAxYy0xLjc0MS42MDEtMy42OTEtLjI5MS00LjM5Mi0xLjk4N2EzLjM3NyAzLjM3NyAwIDAgMS0uMjA5LS43MTZjLS4wNjMtLjQzNy0uMDc3LS43NjEtLjAwNC0xLjE5OGwuMDAxLS4wMDd6TTUuNDkyIDMuMTQ5bC0uMDAzLjAwNGMtMS45NDcgMi40NjYtMi4yODEgNS44OC0xLjExNyA4Ljc3bDQuNzg1LTUuNjg5LS4wNTgtLjA1LTMuNjA3LTMuMDM1ek0xNC42NjEuNDM2bC0zLjgzOCA0LjU2M2EuMjk1LjI5NSAwIDAgMSAuMDI3LS4wMWMxLjYtLjU1MSAzLjQwMy4xNSA0LjIyIDEuNjI2LjE3Ni4zMTkuMzIzLjY4My4zNzcgMS4wNDUuMDY4LjQ0Ni4wODUuNzczLjAxMiAxLjIybC0uMDAzLjAxNiAzLjgzNi00LjU2MUE4LjM4MiA4LjM4MiAwIDAgMCAxNC42Ny40MzlsLS4wMDktLjAwM3pNOS40NjYgNS44NjhMMTQuMTYyLjI4NWwtLjA0Ny0uMDEyQTguMzEgOC4zMSAwIDAgMCAxMS45ODYgMGE4LjQzOSA4LjQzOSAwIDAgMC02LjE2OSAyLjc2NmwtLjAxNi4wMTggMy42NjUgMy4wODR6Ii8+PC9zdmc+"};
// Local raster logos: no remote requests, scripts, SVGs or credential access.
let pluginLogos=readSetting('orahai-plugin-logos',{});
if(!pluginLogos||typeof pluginLogos!=='object'||Array.isArray(pluginLogos))pluginLogos={};
let builderLogo='',editLogo='',editLogoId='',logoLoadSeq=0,builderLoadSeq=0;
function validLogo(s){return typeof s==='string'&&s.length<=65536&&/^data:image\/(?:png|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(s)}
function displayLogo(el,logo,fallback='✳',pluginId=''){
 el.replaceChildren();
 const src=validLogo(logo)?logo:DEFAULT_PLUGIN_LOGOS[pluginId];
 if(src){let img=document.createElement('img');img.src=src;img.alt='';img.decoding='async';el.append(img)}
 else el.textContent=fallback;
}
async function resizePluginLogo(file){
 if(!file||!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size<1||file.size>5*1024*1024)throw Error('Choose a PNG, JPG or WebP image under 5 MB.');
 let url=URL.createObjectURL(file);
 try{
  let im=new Image();im.src=url;await im.decode();
  if(!im.naturalWidth||!im.naturalHeight||im.naturalWidth*im.naturalHeight>24000000)throw Error('Image dimensions are too large.');
  let c=document.createElement('canvas');c.width=c.height=128;
  let ctx=c.getContext('2d');if(!ctx)throw Error('Image conversion unavailable');
  let scale=Math.min(128/im.naturalWidth,128/im.naturalHeight),w=im.naturalWidth*scale,h=im.naturalHeight*scale;
  ctx.clearRect(0,0,128,128);ctx.drawImage(im,(128-w)/2,(128-h)/2,w,h);
  let result=c.toDataURL('image/webp',.86);
  if(!validLogo(result))result=c.toDataURL('image/webp',.60);
  if(!validLogo(result))throw Error('Unable to compress this logo. Try a simpler image.');
  return result;
 }finally{URL.revokeObjectURL(url)}
}
function persistLogo(id,logo){
 if(logo&&!validLogo(logo))throw Error('Invalid logo');
 let next={...pluginLogos};if(logo)next[id]=logo;else delete next[id];
 if(JSON.stringify(next).length>1200000)throw Error('Local logo storage limit reached. Remove an unused logo first.');
 writeSetting('orahai-plugin-logos',next);pluginLogos=next;
}
function openLogoEditor(p){
 editLogoId=p[0];editLogo=validLogo(pluginLogos[p[0]])?pluginLogos[p[0]]:'';
 logoLoadSeq++;by('savePluginLogo').disabled=false;by('logoPluginName').textContent=p[2];
 by('pluginLogoStatus').textContent='';displayLogo(by('pluginLogoPreview'),editLogo,p[1],p[0]);close('pluginDialog');show('pluginLogoDialog');
}
by('pluginLogoFile').onchange=async()=>{
 let file=by('pluginLogoFile').files[0];by('pluginLogoFile').value='';if(!file)return;
 let seq=++logoLoadSeq;by('savePluginLogo').disabled=true;
 try{let result=await resizePluginLogo(file);if(seq!==logoLoadSeq)return;editLogo=result;displayLogo(by('pluginLogoPreview'),editLogo);by('pluginLogoStatus').textContent='Preview ready. Save to apply.'}
 catch(e){if(seq===logoLoadSeq)by('pluginLogoStatus').textContent=e.message}
 finally{if(seq===logoLoadSeq)by('savePluginLogo').disabled=false}
};
by('savePluginLogo').onclick=()=>{try{persistLogo(editLogoId,editLogo);close('pluginLogoDialog');goPlugins()}catch(e){by('pluginLogoStatus').textContent=e.message}};
by('resetPluginLogo').onclick=()=>{logoLoadSeq++;editLogo='';by('savePluginLogo').disabled=false;displayLogo(by('pluginLogoPreview'),'',plugins.find(p=>p[0]===editLogoId)?.[1]||'✳',editLogoId);by('pluginLogoStatus').textContent='Default selected. Save to apply.'};
by('closeLogo').onclick=()=>{logoLoadSeq++;close('pluginLogoDialog');goPlugins()};
by('builderLogoFile').onchange=async()=>{
 let file=by('builderLogoFile').files[0];by('builderLogoFile').value='';if(!file)return;
 let seq=++builderLoadSeq;by('saveBuilder').disabled=true;
 try{let result=await resizePluginLogo(file);if(seq!==builderLoadSeq)return;builderLogo=result;displayLogo(by('builderLogoPreview'),builderLogo);by('builderStatus').textContent='Logo ready'}
 catch(e){if(seq===builderLoadSeq)by('builderStatus').textContent=e.message}
 finally{if(seq===builderLoadSeq)by('saveBuilder').disabled=false}
};
by('builderLogoRemove').onclick=()=>{builderLoadSeq++;builderLogo='';by('saveBuilder').disabled=false;displayLogo(by('builderLogoPreview'),'');by('builderStatus').textContent='Logo removed'};
function renderPlugins(){
 let nav=by('pluginTabs');nav.replaceChildren();for(let t of tabs)nav.append(button(t,()=>{tab=t;renderPlugins()},t===tab?'active':''));
 let root=by('pluginCards');root.replaceChildren();let q=by('pluginSearch').value.toLowerCase();
 for(let p of plugins.filter(p=>(tab==='Featured'||tab==='Installed'&&installed.has(p[0])||p[4]===tab)&&p.slice(2,5).join(' ').toLowerCase().includes(q))){
  let card=textEl('div','','plugin-card'),glyph=textEl('button','','plugin-icon plugin-logo-button'),info=textEl('div','','plugin-info');
  glyph.type='button';glyph.setAttribute('aria-label','Edit '+p[2]+' logo');glyph.title='Upload or change logo';displayLogo(glyph,pluginLogos[p[0]],p[1],p[0]);glyph.onclick=()=>openLogoEditor(p);
  info.append(textEl('strong',p[2]),textEl('small',p[3]));
  if(p[5]==='pending'){let b=button('Pending',()=>{});b.disabled=true;card.append(glyph,info,b)}
  else if(p[5]==='connector'){let b=button(connectorStates.get(p[6])?.connected?'Manage':'Connect',()=>{installed.add(p[0]);writeSetting('orahai-installed-plugins',[...installed]);usePlugin(p)});card.append(glyph,info,b)}
  else{let b=button(installed.has(p[0])?'Use':'Install',()=>{if(!installed.has(p[0])){installed.add(p[0]);writeSetting('orahai-installed-plugins',[...installed]);renderPlugins()}else usePlugin(p)});card.append(glyph,info,b)}
  root.append(card);
 }
}
by('pluginSearch').oninput=renderPlugins;
by('quickActions').querySelectorAll('[data-studio]').forEach(b=>b.onclick=()=>{let s=b.dataset.studio;if(s==='plugins')goPlugins();else if(s==='project')by('newProject').click();else if(s==='agent'||s==='research')pickMode(s,'');else openStudio(s)});
function applyTheme(){document.body.dataset.theme=localStorage.getItem('orahai-theme')||'amoled'}
by('themeChoice').value=localStorage.getItem('orahai-theme')||'amoled';by('themeChoice').onchange=()=>{localStorage.setItem('orahai-theme',by('themeChoice').value);applyTheme()};applyTheme();
by('voiceChoice').value=localStorage.getItem('orahai-voice')||'en';by('voiceChoice').onchange=()=>localStorage.setItem('orahai-voice',by('voiceChoice').value);
by('speechSpeed').value=localStorage.getItem('orahai-speech-speed')||'165';by('speechSpeed').onchange=()=>localStorage.setItem('orahai-speech-speed',by('speechSpeed').value);
function applyVoice(){let on=localStorage.getItem('orahai-auto-voice')==='true';by('autoVoice').checked=on;by('voiceToggle').textContent=on?'♪':'♩';by('voiceToggle').setAttribute('aria-pressed',String(on))}
function setVoice(on){localStorage.setItem('orahai-auto-voice',String(on));if(!on)stopSpeech();applyVoice()}
by('autoVoice').onchange=()=>setVoice(by('autoVoice').checked);by('voiceToggle').onclick=()=>setVoice(localStorage.getItem('orahai-auto-voice')!=='true');applyVoice();
by('settingsWeb').onchange=()=>{by('webEnabled').checked=by('settingsWeb').checked;by('webEnabled').dispatchEvent(new Event('change'))};
by('checkHealth').onclick=async()=>{try{let h=await fetch('/health').then(r=>r.json());by('settingsHealth').textContent=JSON.stringify(h,null,2)}catch(e){by('settingsHealth').textContent=e.message}};

by('closeBuilder').onclick=()=>close('builderDialog');
by('saveBuilder').onclick=()=>{
 let name=by('builderName').value.trim(),promptText=by('builderPrompt').value.trim();
 if(!name||!promptText){by('builderStatus').textContent='Enter a name and prompt template.';return}
 let p={id:'workflow-'+crypto.randomUUID(),name:name.slice(0,60),desc:by('builderDesc').value.trim().slice(0,140),mode:by('builderMode').value,prompt:promptText.slice(0,4000)};
 if(userPlugins.length>=50){by('builderStatus').textContent='Maximum 50 local workflows.';return}
 if(builderLogo){try{persistLogo(p.id,builderLogo)}catch(e){by('builderStatus').textContent=e.message;return}}
 userPlugins.push(p);plugins.push([p.id,'✳',p.name,p.desc||'Local workflow','Developer tools','workflow',p.id]);installed.add(p.id);writeSetting('orahai-user-plugins',userPlugins);writeSetting('orahai-installed-plugins',[...installed]);
 builderLogo='';displayLogo(by('builderLogoPreview'),'');by('builderName').value='';by('builderDesc').value='';by('builderPrompt').value='';by('builderStatus').textContent='Plugin created';close('builderDialog');tab='Installed';goPlugins();
};

let deviceRequest=null,issueApproval=null;
async function authApi(op,data={}){
 return api('/api/github-auth/'+op,data,{'X-Orah-Authorization':'website'});
}
function authStatus(t){by('githubAuthStatus').textContent=t}
function setApproval(r){issueApproval=r;by('githubCommit').disabled=!r;by('githubReview').textContent=r?JSON.stringify({repository:r.repo,title:r.title,body:r.body},null,2):''}
async function checkAuth(){try{let r=await authApi('status');authStatus(r.connected?r.source+' authorized: '+r.account+' · '+r.mode+' · '+Math.floor(r.expires_in/60)+' min remaining':'GitHub website or API authorization required')}catch(e){authStatus(e.message)}}
by('websiteAuth').onclick=()=>{close('mcpDialog');show('authDialog');checkAuth()};
by('closeAuth').onclick=()=>close('authDialog');
by('githubStart').onclick=async()=>{try{
 authStatus('Requesting GitHub authorization…');
 let r=await authApi('start',{client_id:by('githubClient').value.trim(),mode:by('githubAccess').value});
 deviceRequest=r;by('githubCode').textContent=r.user_code;by('githubCodePanel').hidden=false;authStatus('Open the official GitHub page, enter the code, and approve.');
}catch(e){authStatus(e.message)}};
by('githubPoll').onclick=async()=>{if(!deviceRequest)return;try{let r=await authApi('poll',{id:deviceRequest.id});if(r.connected){deviceRequest=null;by('githubCodePanel').hidden=true;await checkAuth()}else authStatus('Authorization pending. Check again in '+r.interval+' seconds.')}catch(e){authStatus(e.message)}};
by('githubCancel').onclick=async()=>{try{await authApi('cancel');deviceRequest=null;by('githubCodePanel').hidden=true;await checkAuth()}catch(e){authStatus(e.message)}};
by('githubDisconnect').onclick=async()=>{try{await authApi('disconnect');deviceRequest=null;by('githubCodePanel').hidden=true;by('githubRepoResult').textContent='';by('githubWriteRepo').replaceChildren();setApproval(null);await checkAuth()}catch(e){authStatus(e.message)}};
by('githubRepos').onclick=async()=>{try{let r=await authApi('repos');by('githubRepoResult').textContent=JSON.stringify(r.repositories,null,2);by('githubWriteRepo').replaceChildren();for(let x of r.repositories.filter(x=>x.issue_write))by('githubWriteRepo').add(new Option(x.name,x.name));setApproval(null);authStatus(r.repositories.length+' authorized repositories returned (bounded listing)')}catch(e){authStatus(e.message)}};
for(let id of ['githubWriteRepo','githubIssueTitle','githubIssueBody'])by(id).addEventListener('input',()=>setApproval(null));
by('githubPrepare').onclick=async()=>{try{setApproval(await authApi('prepare-issue',{repo:by('githubWriteRepo').value,title:by('githubIssueTitle').value,body:by('githubIssueBody').value}));authStatus('Review the exact issue before approving. Approval expires in 2 minutes.')}catch(e){setApproval(null);authStatus(e.message)}};
by('githubCommit').onclick=async()=>{if(!issueApproval)return;let a=issueApproval;if(!confirm('Create this GitHub issue in '+a.repo+'?'))return;setApproval(null);try{let r=await authApi('create-issue',{id:a.id,confirm:true});authStatus('Created issue #'+r.number+' · '+r.url)}catch(e){authStatus(e.message)}};

by('githubPatConnect').onclick=async()=>{
 let token=by('githubPat').value.trim();by('githubPat').value='';
 if(!token){authStatus('Enter a GitHub personal access token');return}
 let b=by('githubPatConnect');b.disabled=true;
 try{
  authStatus('Verifying API authorization…');
  await authApi('connect-token',{token,mode:by('githubPatMode').value});
  deviceRequest=null;by('githubCodePanel').hidden=true;by('githubRepoResult').textContent='';by('githubWriteRepo').replaceChildren();setApproval(null);
  await checkAuth();
 }catch(e){authStatus(e.message)}
 finally{token='';b.disabled=false}
};
by('closeAuth').addEventListener('click',()=>{by('githubPat').value=''});

let devPending=null,devBusy=false;
const devApi=(op,data={})=>api('/api/selfdev/'+op,data,{'X-Orah-Developer':'local'});
function devStatus(t){by('devStatus').textContent=t}
function devShow(p){devPending=p;by('devResult').textContent=JSON.stringify({model:p.model,changed_fields:p.changed_fields,before:p.before,after:p.after,tests:p.tests,state:p.state},null,2);by('devPreview').href='/dev-preview?id='+encodeURIComponent(p.id);by('devPreview').hidden=false;by('devApply').disabled=p.state!=='awaiting approval'}
async function devRefresh(){try{let r=await devApi('status');by('devRollback').disabled=!r.rollback_available;let root=by('devTasks');root.replaceChildren();for(let p of r.proposals)root.append(button(new Date(p.created*1000).toLocaleString()+' · '+p.state+' · '+p.changed_fields.join(', '),()=>devShow(p),'nav-item'))}catch(e){devStatus(e.message)}}
function openDeveloper(content=''){close('drawer');close('pluginDialog');if(/^self(?:-develop|dev):/i.test(content)||content.length<160&&/interface|theme|appearance/i.test(content))by('devRequest').value=content.replace(/^self(?:-develop|dev):\s*/i,'');show('selfdevDialog');devRefresh();codeRefresh()}
by('navDeveloper').onclick=()=>openDeveloper();by('closeDeveloper').onclick=()=>close('selfdevDialog');
by('devReload').onclick=devRefresh;
by('devAudit').onclick=async()=>{if(devBusy)return;devBusy=true;try{let r=await devApi('audit');by('devResult').textContent=JSON.stringify(r,null,2);devStatus(r.passed?'Source syntax checks passed':'Source check failed');recordTask('Self-Developer audit',r.passed?'Passed':'Failed')}catch(e){devStatus(e.message)}finally{devBusy=false}};
by('devPropose').onclick=async()=>{if(devBusy)return;let q=by('devRequest').value.trim();if(!q)return devStatus('Describe a supported interface change.');devBusy=true;by('devPropose').disabled=true;devStatus('Local coding model is preparing settings and checking source…');try{let p=await devApi('propose',{request:q});devShow(p);devStatus('Proposal ready. Preview before approving.');recordTask('Self-Developer proposal','Awaiting approval');await devRefresh()}catch(e){devStatus(e.message)}finally{devBusy=false;by('devPropose').disabled=false}};
by('devApply').onclick=async()=>{if(devBusy||!devPending||!confirm('Apply this exact interface proposal?'))return;devBusy=true;try{let p=await devApi('apply',{id:devPending.id,confirm:true});devShow(p);by('devTheme').href='/dev-theme.css?v='+Date.now();devStatus('Applied to live OrahAI. Checkpoint saved.');recordTask('Self-Developer apply','Completed');await devRefresh()}catch(e){devStatus(e.message)}finally{devBusy=false}};
by('devRollback').onclick=async()=>{if(devBusy||!confirm('Restore the previous interface checkpoint?'))return;devBusy=true;try{await devApi('rollback',{confirm:true});by('devTheme').href='/dev-theme.css?v='+Date.now();devStatus('Previous interface restored');recordTask('Self-Developer rollback','Completed');await devRefresh()}catch(e){devStatus(e.message)}finally{devBusy=false}};

let currentCodeDraft=null;
function codeShow(d){currentCodeDraft=d;by('codeDiff').textContent=d.diff;by('codeStatus').textContent=d.filename+' · '+d.model+' · syntax passed · review only';by('codeDownload').disabled=false;by('codePatch').disabled=false}
async function codeRefresh(){try{let r=await devApi('code-list'),root=by('codeTasks');root.replaceChildren();for(let d of r.drafts)root.append(button(d.filename+' · '+new Date(d.created*1000).toLocaleString(),async()=>{try{codeShow(await devApi('code-read',{id:d.id}))}catch(e){by('codeStatus').textContent=e.message}},'nav-item'))}catch(e){by('codeStatus').textContent=e.message}}
by('codeDraft').onclick=async()=>{if(devBusy)return;let q=by('devRequest').value.trim();if(!q)return by('codeStatus').textContent='Enter a development request above.';devBusy=true;by('codeDraft').disabled=true;by('codeStatus').textContent='Generating source using local coding model…';try{let d=await devApi('code',{target:by('codeTarget').value,request:q});codeShow(d);recordTask('Code draft','Syntax passed; review only');await codeRefresh()}catch(e){by('codeStatus').textContent=e.message}finally{devBusy=false;by('codeDraft').disabled=false}};
function downloadCode(value,name){let url=URL.createObjectURL(new Blob([value],{type:'text/plain'})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),3000)}
by('codeDownload').onclick=()=>{if(currentCodeDraft)downloadCode(currentCodeDraft.code,currentCodeDraft.filename)};
by('codePatch').onclick=()=>{if(currentCodeDraft)downloadCode(currentCodeDraft.diff,currentCodeDraft.filename+'.diff')};

const workerApi=(op,data={})=>api('/api/workers/'+op,data,{'X-Orah-Worker':'local'});
function workerDisplay(r){
 by('workerStatus').textContent=r.configured?'Configured · '+r.endpoint+' · '+r.models.length+' models (test inference to verify)':'Not connected';
 by('workerModel').replaceChildren();
 for(let m of r.models||[])by('workerModel').add(new Option(m,m));
 if(r.selected)by('workerModel').value=r.selected;
 by('workerTest').disabled=!r.configured;
}
by('navWorkers').onclick=async()=>{close('drawer');show('workerDialog');try{workerDisplay(await workerApi('status'))}catch(e){by('workerStatus').textContent=e.message}};
by('closeWorkers').onclick=()=>{by('workerKey').value='';close('workerDialog')};
by('workerConnect').onclick=async()=>{let b=by('workerConnect'),key=by('workerKey').value.trim();by('workerKey').value='';b.disabled=true;try{by('workerStatus').textContent='Checking private worker…';workerDisplay(await workerApi('connect',{endpoint:by('workerUrl').value.trim(),token:key}))}catch(e){by('workerStatus').textContent=e.message}finally{key='';b.disabled=false}};
by('workerModel').onchange=async()=>{try{workerDisplay(await workerApi('select',{model:by('workerModel').value}))}catch(e){by('workerStatus').textContent=e.message}};
by('workerTest').onclick=async()=>{let b=by('workerTest');b.disabled=true;by('workerStatus').textContent='Testing actual OrahAI inference…';try{let r=await workerApi('test');by('workerResult').textContent=JSON.stringify(r,null,2);by('workerStatus').textContent='Live inference returned a response'}catch(e){by('workerStatus').textContent=e.message}finally{b.disabled=false}};
by('workerDisconnect').onclick=async()=>{try{workerDisplay(await workerApi('disconnect'));by('workerResult').textContent=''}catch(e){by('workerStatus').textContent=e.message}};

// Static website builder: never execute generated scripts or load external resources.
let lastWebsite='';
function escapeSite(s){return s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function makeWebsite(brief){
 let title=brief.replace(/^(?:please\s+)?(?:build|create|make|design|generate|develop)\s+(?:me\s+)?(?:a\s+)?(?:website|webpage|web page|landing page|portfolio)\s*(?:for|about|called)?\s*/i,'').trim().slice(0,100)||'My website';
 let safe=escapeSite(title),desc=escapeSite(brief.slice(0,500));
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+safe+'</title></head><body><header><h1>'+safe+'</h1><p>Welcome to our website</p></header><main><section><h2>About</h2><p>'+desc+'</p></section><section><h2>What we offer</h2><ul><li>Discover our work</li><li>Learn about our services</li><li>Get in touch</li></ul></section><section><h2>Contact</h2><p>Add your contact details here.</p></section></main><footer>© '+safe+'</footer></body></html>'
}
function renderWebsite(source){
 let text=source.trim().replace(/^```(?:html)?\s*/i,'').replace(/\s*```$/,'');
 if(!/<(?:html|body|main|section|h1|div|p)[\s>]/i.test(text))text=makeWebsite(text||'My website');
 let template=document.createElement('template'),root=by('websitePreview');template.innerHTML=text;root.replaceChildren();
 const tags=new Set(['header','main','footer','section','article','nav','div','h1','h2','h3','h4','p','ul','ol','li','strong','b','em','i','span','blockquote','pre','code','br','hr','table','thead','tbody','tr','th','td']);
 let budget=1000;
 function copy(n,parent,depth=0){if(--budget<0||depth>24)return;if(n.nodeType===3){parent.append(document.createTextNode(n.textContent.slice(0,5000)));return}if(n.nodeType!==1||!tags.has(n.tagName.toLowerCase()))return;let e=document.createElement(n.tagName.toLowerCase());parent.append(e);for(let c of n.childNodes)copy(c,e,depth+1)}
 for(let n of template.content.childNodes)copy(n,root);
 if(!root.textContent.trim())throw Error('No previewable page content');
 lastWebsite=text;by('studioText').value=text;root.hidden=false;by('studioStatus').textContent='Preview ready — static content only; download HTML to keep it.';recordTask('Website preview','Completed');
}
by('previewStudio').onclick=()=>{try{renderWebsite(by('studioText').value)}catch(e){by('studioStatus').textContent=e.message}};
by('send').addEventListener('click',e=>{
 let prompt=by('prompt').value.trim();
 if(!prompt||controller||deletingChat)return;
 let locate=/^(?:where(?: is|’s|'s) (?:the )?preview|show (?:me )?(?:the )?preview|open (?:the )?preview)[?!. ]*$/i.test(prompt);
 let build=/^(?:please\s+)?(?:build|create|make|design|generate|develop)\b.{0,80}\b(?:website|webpage|web page|landing page|portfolio)\b/i.test(prompt);
 if(!locate&&!build)return;
 e.stopImmediatePropagation();e.preventDefault();openStudio('html');
 if(build){by('studioTitle').value='OrahAI website';by('studioText').value=makeWebsite(prompt);renderWebsite(by('studioText').value);by('prompt').value='';status('Static website preview created')}
 else if(lastWebsite){by('studioText').value=lastWebsite;renderWebsite(lastWebsite);status('Website preview ready')}
 else {by('studioText').value=latestAnswer();by('studioStatus').textContent='No saved preview in this session. Enter a website brief or HTML and tap Build / Preview.'}
},true);

// Read-only owner system status.
async function refreshSystemStatus(){
 let summary=by('systemStatusSummary');let button=by('refreshSystemStatus');button.disabled=true;summary.textContent='Checking services…';
 try{
  let r=await fetch('/api/system-status',{cache:'no-store'});if(!r.ok)throw Error('Status unavailable: '+r.status);let d=await r.json();
  let root=by('systemServiceList');root.replaceChildren();
  for(let service of d.services){let line=textEl('div','','system-status-row');line.append(textEl('strong',service.name),textEl('span',service.state+(service.uptime!==null?' · '+Math.floor(service.uptime/60)+' min':''),service.state==='running'?'system-up':'system-warn'));root.append(line)}
  root=by('systemEndpointList');root.replaceChildren();for(let v of d.endpoints){let line=textEl('div','','system-status-row');line.append(textEl('strong',v.name),textEl('span',v.http===null?'No response':'HTTP '+v.http,v.ok?'system-up':'system-warn'));root.append(line)}
  root=by('systemGrowth');root.replaceChildren();if(d.growth){root.append(textEl('p','Heartbeat: '+d.growth.ticks),textEl('p','Last audit: '+(d.growth.last_minute||'pending')),textEl('p','Recent reports: '+(Array.isArray(d.growth.fruits)?d.growth.fruits.length:d.growth.fruits)));if(Array.isArray(d.growth.fruits))for(let f of d.growth.fruits.slice(0,5))root.append(textEl('p',f))}else root.append(textEl('p','Growth status unavailable'));
  summary.textContent=d.services.filter(s=>s.state==='running').length+'/'+d.services.length+' services running · '+new Date(d.checked_at*1000).toLocaleTimeString();
 }catch(e){summary.textContent=e.message}finally{button.disabled=false}
}
by('navSystemStatus').onclick=()=>{close('drawer');show('systemStatusDialog');refreshSystemStatus()};by('closeSystemStatus').onclick=()=>close('systemStatusDialog');by('refreshSystemStatus').onclick=refreshSystemStatus;
setInterval(()=>{if(by('systemStatusDialog').open&&!by('refreshSystemStatus').disabled)refreshSystemStatus()},30000);
