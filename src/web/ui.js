'use strict';
const $=id=>document.getElementById(id),view=$('view'),modal=$('dialog');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const types={S:'ok',U:'weak',C:'bad',R:'pending',M:'lost'};
const modeName={article:'完整创作',study:'对照实验',create:'创作短文',audit:'核查初稿'};
const publicScope='按需读取 NASA、NOAA（含美国国家气象局）、USGS、斯克里普斯海洋研究所、英国地质调查局、伊利诺伊大学或耶鲁大学的指定网页。';
const tone=r=>r.status==='核查通过'?'ok':'weak';
const topics={oled:'深色模式',mars:'火星计时',moon:'月球自转',lab:'虚构样屏',custom:'自备摘录'};
const btn=(t,a,cl='outline')=>`<button class="${cl}" data-cmd="${a}">${esc(t)}</button>`;
const badge=(s,cl)=>`<span class="pill ${cl}">${esc(s)}</span>`;
const researchScope='在本机匹配 OpenStax 教材目录，只向 openstax.org 请求章节页面。Crossref 只接收检索词，可能包含千问提炼的英文术语。';
let cfg,kind='oled',mode='article',result,idx=0,version=0,busy=false,timer;
async function api(action,data={}){
 const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Studio':document.querySelector('meta[name=session]').content},body:JSON.stringify({...data,action})});
 const x=await r.json();if(!r.ok)throw Error(x.error||'本地服务无法完成请求。');return x
}
function tell(text){
 $('error').textContent=text;$('error').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('error').hidden=true,5500)
}
function dialog(title,body,controls=''){
 modal.innerHTML=`<div class="cardhead between"><h2>${esc(title)}</h2>${btn('关闭','close')}</div><div class="inside">${body}</div>${controls?'<div class="cardhead flex">'+controls+'</div>':''}`;
 if(!modal.open)modal.showModal()
}
function state(text){$('state').textContent=text}
function srcHTML(r){
 return r.url?`<a href="${esc(r.url)}" target="_blank" rel="noreferrer noopener">${esc(r.source||r.publisher)} ↗</a>`:esc(r.source||r.publisher)
}
function newQuestion(){
 if(!cfg.direct)return home();
 mode='article';result=null;
 state('尚未联网');
 view.innerHTML=`<section class="ask">
 <div class="intro between"><div><h1>你想了解什么？</h1>
 <p>输入一个科普问题，工作室会查资料、写文章、核对事实。资料不足时，千问可以先写一篇待核实的参考稿。</p></div>${flightArt()}</div>
 <div class="card askbox">
 ${cfg.referenceDraft?'':'<p class="callout warn">这是旧版工作室，资料不足时会停止写作。请切换到新打开的工作室。</p>'}
 <label for="question">核心问题</label>
 <input id="question" maxlength="100" autocomplete="off" placeholder="例如，海水为什么是咸的？">
 <p id="askStatus" class="callout warn" role="alert" hidden></p>
 <div class="examples flex"><span>试试</span>${cfg.articles.slice(0,3).map((p,i)=>btn(p.name,'example:'+i,'text')).join('')}</div>
 <div class="line askfoot"><span class="small">${esc(cfg.reader||'普通读者')} · 约 500 字 · 千问</span>
 <button class="primary" id="start" data-cmd="ask">开始创作 →</button></div></div>
 <p class="small askhint">确认后才会联网。请勿输入个人信息。</p></section>`;
 $('question').onkeydown=e=>{
  if(e.key==='Enter'&&!e.isComposing&&!e.repeat){e.preventDefault();confirmQuestion().catch(e=>tell(e.message))}
 };
 window.scrollTo(0,0)
}
async function confirmQuestion(){
 const input=$('question'),question=input.value.trim();
 if(question.length<2){$('question').focus();return tell('请写一个具体的科普问题。')}
 // 先向当前本机服务确认它实际识别的子问题，预览不会联网或请求千问。
 const plan=await api('plan',{question});
 if(input!==$('question')||input.value.trim()!==question||modal.open||busy)return;
 const topics=Object.keys(plan.subqueries||{});
 const title=plan.suggestion||question;
 const hint=topics.length
   ?`<p class="callout" id="askPlan">将分别解释${topics.map(t=>'「'+esc(t)+'」').join('和')}，并查找两者之间的联系。</p>`
   :!plan.subqueries?`<p class="callout warn" id="askPlan">这是旧版工作室，可能漏答。请切换到新版再创作。${plan.focus?'当前只识别到「'+esc(plan.focus)+'」。':''}</p>`:'';
 const reader=cfg.reader||'普通读者';
 dialog('确认本次创作',`<div id="askScope">
 <h3>${esc(title)}</h3>
 ${plan.suggestion?'<label class="callout"><input id="useCorrection" type="checkbox" checked> 将原题中的“附”改为“浮”</label>':''}
 ${hint}
 <p class="note">${esc(reader)} · 约 500 字 · 自动检查与修改最多 1 轮</p>
 <p>联网检索公开资料，由硅基流动的千问撰写和复核。模型请求可能计费。</p>
 ${cfg.referenceDraft?'<label class="callout"><input type="checkbox" id="allowReference" checked> 资料不足时，允许千问用已有知识写一篇待核实的参考稿</label>':''}
 <details class="addExcerpts"><summary>查看发送范围</summary>
 <p class="note">${publicScope}${researchScope}</p>
 <p class="note">${esc(cfg.model)} 将按需接收题目、检索词、读者、篇幅、筛选用的资料、提纲、正文和退修意见。含重试最多 14 次模型请求。找不到依据时可重新拟词或换来源检索。检索、选材和退修共用一次补查机会。服务商可能保留请求内容。</p></details>
 ${cfg.configured?'':'<label class="mt">硅基流动 API 密钥<input type="password" id="askKey" autocomplete="off" placeholder="仅用于本次创作"></label>'}
 <p role="alert" id="askError" class="note"></p></div>`,btn('同意并创作','writeQuestion','primary')+btn('取消','close'));
 $('askScope').dataset.original=question;
 $('askScope').dataset.question=title;
 if($('useCorrection'))$('useCorrection').onchange=()=>{
  const selected=$('useCorrection').checked?title:question;
  $('askScope').querySelector('h3').textContent=selected;
  $('askScope').dataset.question=selected
 }
}
function writeQuestion(){
 const question=$('askScope').dataset.question;
 if($('askScope').dataset.original!==$('question').value.trim()){modal.close();return confirmQuestion()}
 const key=$('askKey');
 if(key&&!key.value.trim()){$('askError').textContent='请填写本次使用的密钥。';key.focus();return}
 const data={mode:'article',key:'article',direct:true,question,reader:cfg.reader||'普通读者',length:500,
  live:true,online:true,rounds:1,supplement:true,consent:true,allowReference:$('allowReference')?.checked===true};
 if(key){data.password=key.value.trim();key.value=''}
 modal.close();return launch(data)
}
function toolsMenu(){
 const notes={article:'调整读者、篇幅和联网选项，或离线阅读示范稿',study:'对比语言审校和事实核查后的稿件',create:'用预设材料或自备摘录写一篇短文',audit:'逐句核对已有稿件'};
 dialog('实验工具',Object.entries(modeName).map(([k,t])=>`<button class="file" data-cmd="mode:${k}">${t}<span>${notes[k]}</span></button>`).join(''))
}
function home(){
 if(busy)return;
 state("本机处理");result=null;
 const article=mode==='article';
 view.innerHTML=`<section class="intro between"><div><div class="eyebrow">科普写作　/　新建任务</div>
 <h1>${article?'从一个好问题，写出一篇科普文章':'写一篇经得起追问的科普短文'}</h1>
 <p>${article?'选题、查资料、写正文，再从完整性、可读性和科学准确性三个角度审稿。':'先选题，再逐句核对证据。你可以对照两个版本，查看哪些改动有依据。'}</p></div>${article?flightArt():$('illustration').innerHTML}</section>
 <div class="layout"><section class="card formcard ${article?'creation':''}">
 <div class="line"><h2>写作任务</h2><span class="tag" id="networkMode">默认离线</span></div>
 <h3 class="toolName">${modeName[mode]}</h3>
 <div class="note" id="description" ${article?'hidden':''}></div>
 <div id="topics" class="chips"></div>
 <label>${article?'科普主题或问题':'核心问题'}<input id="question" maxlength="100" autocomplete="off" placeholder="写出这篇文章想回答的具体问题"></label>
 <div class="fields ${article?'pair':''}"><label>目标读者<select id="reader">${cfg.readers.map(t=>`<option ${(cfg.reader||(article?'普通读者':''))===t?'selected':''}>${t}</option>`).join('')}</select></label>
 <label>目标篇幅<select id="length">${article?'<option value="500">约 500 字</option><option value="800">约 800 字</option><option value="1200">约 1200 字</option>':'<option value="100">约 100 字</option><option selected value="150">约 150 字</option><option value="200">约 200 字</option>'}</select></label>
 <label id="revisionOpt" ${article?'hidden':''}>${article?'自动检查与修改':'退修上限'}<select id="limit"><option value="0">只核查</option><option ${article?'selected':''} value="1">最多 1 轮</option><option ${article?'':'selected'} value="2">最多 2 轮</option></select></label></div>
 <div class="line"><span class="small" id="mem">${cfg.reader?'已保存受众 · '+esc(cfg.reader):'未保存偏好'}</span><div>${btn("记住读者","memorize","text")}${btn('清除','forget','text')}</div></div>
 ${article?'<details class="addExcerpts"><summary>补充公开摘录（可选）</summary><p class="note">每行一条，最多 6 条，每条 6 至 600 字。请去掉网址和个人信息。</p><textarea id="excerpts" aria-label="补充公开摘录" rows="4" placeholder="粘贴可以公开使用的资料…"></textarea></details>':'<label id="draftLabel" class="mt">待核查稿件<textarea id="draft" rows="4" spellcheck="false"></textarea></label>'}
 <p class="note" id="draftNote"></p>
 <div class="topline mt">
 <div class="${article?'choices':''}">
 <label class="check" id="webOpt"><input type="checkbox" id="live">${article?'联网检索资料（无需密钥）':'联网回读原始网页，核对证据位置'}</label>
 <label class="check" id="qOpt"><input type="checkbox" id="online">${article?'千问撰写并复核全文':'使用千问处理本次文字'}</label>
 </div>
 <p class="small mt" id="privacy">仅使用本机规则。无法判定的改写保留待复核。</p>
 <div id="scope" class="scope mt" hidden>
  <div class="line"><b>本次联网</b><button class="text" data-cmd="offline">改用本机</button></div>
  <div id="destinations" aria-live="polite">
   <p id="sourceScope" hidden></p>
   <p id="modelScope" hidden></p>
  </div>
  <details id="sendDetails"><summary>查看发送详情</summary><div id="preview"></div></details>
 </div>
 ${cfg.configured?'':'<label class="mt" id="keyLabel" hidden>硅基流动 API 密钥<input id="key" type="password" autocomplete="off" placeholder="仅用于本次任务"></label>'}
 </div>
 <div class="finish"><span id="sendHint" class="small"></span><button class="primary" id="start" data-cmd="start" aria-describedby="destinations sendHint">开始核查 →</button></div>
 </section><section class="card formcard sticky"><div id="material"></div></section></div>`;
 $('online').onchange=$('live').onchange=privacy;
 if(article)$('limit').onchange=$('length').onchange=privacy;
 if(article)return pickArticle(0);
 changeTopic(kind)
}
function changeMode(m){
 if((mode==='article')!==(m==='article')){
  mode=m;kind='oled';return home()
 }
 if(m==='article')return;
 mode=m;
 view.querySelector('.toolName').textContent=modeName[m];
 $('draftLabel').hidden=m==='create';
 $('length').disabled=m!=='create';
 $('description').textContent=({create:'从提纲到初稿，再审校和核查。离线时按资料顺序整理摘录。',audit:'逐句审查原稿，交给作者修改问题段，再核查改写结果。',study:'先做语言审校得到 A 稿，再加入证据核查和退修得到 B 稿。'})[m];
 $('draftNote').textContent=m==='create'?'篇幅为写作目标。证据不足时优先保留事实边界。':'每行一段，与右侧证据卡依次对应。可直接修改预设稿件。';
 privacy()
}
function changeTopic(k){
 kind=k;const lib=cfg.library[k];
 $('topics').innerHTML=Object.entries(topics).map(([v,t])=>btn(t,'topic:'+v,v===k?'on':'')).join('');
 $('question').value=lib?.title||'';$('draft').value=lib?.draft.join('\n')||'';
 $('webOpt').hidden=!lib?.url;$('qOpt').hidden=k==='lab';
 $('live').checked=false;$('online').checked=false;
 $('material').innerHTML=lib?`<div class="line"><h2>证据卡</h2><span class="counter">${lib.cards.length} 条</span></div>
 <p class="note">${srcHTML(lib)}</p>
 ${lib.cards.map(([q,anchor,brief],i)=>`<div class="doc"><b>E${i+1}　·　${lib.url?'中文摘述':'虚构记录'}</b><p>${esc(brief)}</p><span class="small">${lib.url?'原文定位':'条件'}　${esc(q)}</span></div>`).join('')}
 <div class="callout">${lib.url?'选择同一主题下的问题。系统只访问这篇公开资料，超出材料范围的结论需要另行查证。':'演示读数由程序构造，仅用于练习。不会访问网络或调用模型。'}</div>`:
 `<h2>公开摘录</h2><p class="note">每行一条，共 2 至 5 条。只填写可公开使用的文字。不要粘贴个人资料、密钥或未发表材料。</p>
 <textarea aria-label="公开摘录" id="excerpts" rows="7" placeholder="第一条材料…&#10;第二条材料…"></textarea>
 <div class="callout mt">系统只核对摘录和文章的对应关系，无法凭摘录确认资料本身的真实性。</div>`;
 changeMode(mode)
}
function privacy(){
 const online=$('online').checked,live=$('live').checked,remote=online||live;
 const article=mode==='article',auto=article&&online&&cfg.autoRevision;
 $('revisionOpt').hidden=article&&!auto;
 const rounds=auto?+$('limit').value:0;
 state(remote?'待授权联网':'本机处理');
 $('networkMode').textContent=remote?'本次需授权':'默认离线';
 $('privacy').hidden=remote;
 $('scope').hidden=!remote;
 $('sourceScope').hidden=!live;
 $('sourceScope').textContent=!live?'':mode==='article'?researchScope:'读取 '+cfg.library[kind].publisher+' 的公开网页。该网站不会收到稿件或密钥。';
 if(live&&mode==='article'&&cfg.researchV2)$('sourceScope').textContent=publicScope+researchScope+'不向检索网站发送个人摘录或密钥。';
 $('modelScope').hidden=!online;
 if(rounds&&live)$('sourceScope').textContent+=' 退修缺证时另补查一次，检索词由题目和问题类型生成，不发送正文。';
 const fields=article?'题目、读者、篇幅、提纲、摘录、资料和正文'+(rounds?'、退修意见和修订稿':'')+'，最多请求 '+((live&&cfg.researchV2?8:6)+rounds*(+$('length').value===500?4:6))+' 次，可能产生费用':(mode==='create'?'题目、读者、篇幅、材料和生成的提纲、稿件':'读者、材料和稿件')+'，退修时还会收到核查意见和修订稿';
 if(article)$('modelScope').dataset.settings=[online,live,rounds,$('length').value].join('/');
 $('modelScope').textContent=online?'千问（硅基流动）将按需接收'+fields+'。服务商可能保留内容，请勿输入隐私信息。':'';
 if($('key')){
  $('keyLabel').hidden=!online;
  if(!online)$('key').value=''
 }
 if(!remote)$('sendDetails').open=false;
 preview();
 $('sendHint').textContent=remote?'仅授权本次任务':'不发送数据';
 const action=mode==='article'?articleAction():{audit:'开始核查',create:online?'开始创作':'整理短文',study:'运行对照'}[mode];
 $('start').textContent=(remote?'同意并':'')+action+' →';
 $('start').dataset.cmd=remote?'authorize':'start'
}
const lines=id=>$(id).value.split('\n').map(x=>x.trim()).filter(Boolean);
function preview(){
 if(mode==='article')return articlePreview();
 const parts=[];
 if($('live').checked)parts.push('公开网页\n'+cfg.library[kind].url);
 if($('online').checked){
  parts.push('模型　'+cfg.model);
  if(mode==='create')parts.push('题目　'+$('question').value.trim()+'\n目标篇幅　'+$('length').value+' 字');
  parts.push('读者　'+$('reader').value);
  const materials=kind==='custom'?lines('excerpts'):cfg.library[kind].cards.map(x=>x[2]);
  parts.push('参考材料\n'+materials.join('\n'));
  if(mode!=='create')parts.push('稿件\n'+lines('draft').join('\n'));
  parts.push(cfg.configured?'使用本机配置的密钥验证身份。':'密钥仅用于向硅基流动验证身份。')
 }
 $('preview').textContent=parts.join('\n\n')
}
view.addEventListener('input',e=>{
 if(view.querySelector('.ask')){$('askStatus').hidden=true;return}
 if(mode==='article'&&['question','excerpts'].includes(e.target.id))return privacy();
 if(['question','length','reader','excerpts','draft'].includes(e.target.id))preview()
});
function input(){
 const d={key:kind,question:$('question').value.trim(),reader:$('reader').value,length:+$('length').value,limit:+$('limit').value,
  live:$('live').checked,online:$('online').checked,mode};
 if(!d.question)throw Error('请补充要回答的具体问题。');
 if(mode==='article'){
  d.key='article';d.excerpts=lines('excerpts');
  if(cfg.autoRevision){
   d.rounds=d.online?d.limit:0;
   d.supplement=!!(d.live&&d.rounds);
   if(d.online&&$('modelScope').dataset.settings!==[d.online,d.live,d.rounds,d.length].join('/')){
    privacy();throw Error('退修或篇幅设置已变化，请核对发送范围。')
   }
  }
  if(!matchedPack()&&!d.live&&d.excerpts.length<(d.online?1:2))throw Error('新主题请补充公开摘录，或勾选联网检索。');
  return d
 }
 if(kind==='custom'){
  d.excerpts=lines('excerpts');
  if(d.excerpts.length<2||d.excerpts.length>5)throw Error('请每行填写一条公开摘录，共 2 至 5 条。')
 }
 if(mode!=='create'){
  d.draft=lines('draft');
  const n=d.excerpts?.length||cfg.library[kind].cards.length;
  if(d.draft.length!==n)throw Error('请填写 '+n+' 行文字，与证据逐一对应。')
 }
 return d
}
function startTask(authorized){
 const d=input();
 const modelShown=!$('modelScope').hidden,sourceShown=!$('sourceScope').hidden;
 if(authorized!==(d.online||d.live)||d.online!==modelShown||d.live!==sourceShown){
  privacy();throw Error('联网选项已变化，请重新确认。')
 }
 if(d.online&&!cfg.configured){
  const key=$('key');
  if(!key.value.trim()){key.focus();throw Error('请填写本次使用的 API 密钥。')}
  d.password=key.value.trim();key.value=''
 }
 if(authorized)d.consent=true;
 return launch(d)
}
function steps(log){
 return log.map(([a,w,o],i)=>`<div class="entry"><b>${String(i+1).padStart(2,'0')}</b><span>${esc(a)}</span><span><strong>${esc(w)}</strong>　${esc(o)}</span></div>`).join('')
}
async function launch(d){
 if(d.mode==='article'&&(d.live||d.supplement)&&!(cfg.reviewVersion>=3)){
  tell('此窗口的检索来源已过期，未发送请求。请在新版工作室中创作。');return
 }
 if(busy)return;busy=true;state("运行中");
  const submit=$('start')||document.querySelector('[data-cmd="reviseArticle"],[data-cmd="useSources"]');submit.disabled=true;
 let saved;
 try{
  const {job}=await api('start',d);delete d.password;
  saved=document.createDocumentFragment();
  while(view.firstChild)saved.appendChild(view.firstChild);
  view.innerHTML=`<section class="intro"><div class="eyebrow">${modeName[d.mode]}</div><h1>${esc(d.question)}</h1></section><div class="card formcard"><div class="title"><span class="spinner"></span><h2>正在处理</h2></div><div id="log"></div></div>`;
  while(true){
   const r=await api('status',{job});
   if(!r.busy){show(r);break}
   $('log').innerHTML=steps(r.steps);await new Promise(resolve=>setTimeout(resolve,650))
  }
 }catch(e){
  if(saved)view.replaceChildren(saved);
  if(view.querySelector('.ask')){
   state('任务已停止');$('askStatus').textContent=e.message;$('askStatus').hidden=false;
   $('question').focus();return
  }
  if($('start'))privacy();else state('保留原稿');throw e
 }
 finally{delete d.password;busy=false;submit.disabled=false}
}

function show(r){
 result=r;idx=0;version=0;kind=r.key;mode=r.mode;
 if(mode==='article')return showArticle(r);
 view.innerHTML=`<div class="intro between">
 <div><div class="eyebrow flex">${r.replay?'实测回放 · 当前未联网':'本轮结果'}　/　${modeName[mode]}　${badge("最终 · "+r.status,tone(r))}</div>
 <h1>${esc(r.task.title)}</h1><p>${esc(r.model)}　·　${r.calls} 次模型请求　·　${r.versions.length} 次核查　·　${r.seconds} 秒　·　${esc(r.at.replace('T',' '))}</p></div>
 ${kind==='oled'?$('illustration').innerHTML:''}</div>
 <div class="strip"><div class="tabs" id="versions">${r.versions.map((v,i)=>btn(i===0?(mode==='audit'?'初稿核查':'A · 审校后'):i===r.versions.length-1?'B · 退修后':'退修 '+i,'ver:'+i,i?'':'active')).join('')}</div>
 <div class="controls">${btn('稿件对照','compare')}${btn('运行记录','steps')}${btn('查看与导出','export','primary')}</div></div>
 ${r.incomplete?'<p class="callout warn">本轮有未完成的步骤，请查看运行记录。下方材料仅供复核。</p>':''}
 <div class="layout"><section class="card" id="manuscript"></section><section class="card sticky" id="detail"></section></div>
 <div class="foot between"><p>${r.key==='lab'?'虚构数据只用于演示，不能用于实际设备。':r.live?'已请求原始页面，段号按网页中的段落顺序计数。':'本轮依据本地材料，未重新访问来源。'} 核查通过仅代表与当前证据吻合，发布前请人工复核。</p>${btn('返回工作台','back')}</div>`;
 state(r.replay?'历史回放':r.calls?'已完成调用':'本机处理');draw();window.scrollTo(0,0)
}
function draw(){
 const r=result,v=r.versions[version],list=v.checks;
 const phase=r.key==='custom'&&v.action==='核查通过'?'仅与输入材料一致':v.action;
 document.querySelectorAll('#versions button').forEach((b,i)=>b.classList.toggle('active',version===i));
 $('manuscript').innerHTML=`<div class="cardhead between"><div class="title"><h2>逐句核查</h2><span class="counter">${list.length} 条</span></div>
 ${badge(phase,phase==='核查通过'?'ok':'weak')}</div>
 <div class="legend">${[...new Set(list.map(x=>x.code))].map(k=>`<span class="${types[k]}">${list.find(x=>x.code===k).label} <b>${list.filter(x=>x.code===k).length}</b></span>`).join('')}</div>
 <div class="list">${list.map((c,i)=>`<button data-cmd="claim:${i}" aria-pressed="${i===idx}" class="item ${i===idx?'chosen':''}">
 <span class="between"><span class="flex"><span class="num">${String(i+1).padStart(2,'0')}</span>${badge(c.label,types[c.code])}<em>证据 E${c.index+1}</em></span>
 <span class="jump">${esc(c.method)} ›</span></span><span class="sentence">${esc(c.text)}</span></button>`).join('')}</div>
 <div class="statusbar between"><div><b>${version===r.versions.length-1?'本轮已结束':v.action+'后有新版本'}</b><small>${v.lines.join('').replace(/\s/g,'').length} 字符 · ${esc(r.task.reader)}${mode==='create'?' · 目标约 '+r.task.length+' 字':''}</small></div>
 ${version<r.versions.length-1?btn('查看下一版 →','ver:'+(version+1),'primary'):btn('阅读成稿','export')}</div>`;
 const c=list[idx],card=r.cards[c.index],last=r.versions.at(-1).lines[c.index],base=r.baseline[c.index];
 $('detail').innerHTML=`<div class="cardhead between"><h2>核查依据　<span class="dim">E${c.index+1}</span></h2>${badge(c.label,types[c.code])}</div>
 <div class="proof">${c.method==='千问判读'?'<p class="callout warn">模型解释需单独核实。只采信原资料直接支持的内容，不能用模型解释充当证据。</p>':''}<p class="reason">${esc(c.reason)}</p><div class="source"><div class="line"><h3>${srcHTML(r)}</h3><small>${esc(card.location)}</small></div>
 <p class="eng">${esc(card.quote)}</p><div class="formula">${esc(card.brief)}</div>
 ${c.formula?'<p>'+esc(c.formula)+'</p>':''}</div>
 ${c.model?`<p class="note">模型建议　${({S:'有依据',U:'证据不足',C:'与证据矛盾'})[c.model]}　·　采用${esc(c.method)}</p>`:''}
 <div class="rewrite"><h3>${last===base?'本段未退修':version?'修订前':'修订后'}</h3>
 <p>${esc(last===base?'该段在本轮前后保持一致。':version?base:last)}</p></div>
 <div class="actions">${btn('下一条依据 →','claim:'+((idx+1)%list.length))}</div></div>`
}
function compare(){
 const r=result;
 dialog('稿件对照',`<p class="subtle">${esc(r.task.title)}　·　绿色标记最后一版与首次审校稿的差异。</p>
 <div class="columns">${[r.baseline,r.versions.at(-1).lines].map((lines,n)=>`<section class="copy ${n?'new':''}"><h3>${n?'B · 最后一次核查':'A · '+(mode==='audit'?'输入稿':'语言审校')}</h3>
 ${lines.map((t,i)=>`<p class="${n&&t!==r.baseline[i]?'changed':''}">${esc(t)} <small>〔E${i+1}〕</small></p>`).join('')}</section>`).join('')}</div>
 <details><summary>查看语言审校前的文字</summary><p class="textblock">${esc(r.initial.join('\n\n'))}</p></details>`)
}
async function dispatch(cmd){
 if(!cmd||busy)return;
 const [a,b]=cmd.split(':');
 switch(a){
 case 'close':modal.close();return;
 case 'back':newQuestion();window.scrollTo(0,0);return;
 case 'tools':return toolsMenu();
 case 'example':$('askStatus').hidden=true;$('question').value=cfg.articles[+b].title;$('question').focus();return;
 case 'ask':return confirmQuestion();
 case 'writeQuestion':return writeQuestion();
 case 'topic':changeTopic(b);return;
 case 'pick':return pickArticle(+b);
 case 'source':return articleSource(+b);
 case 'articleExport':return articleExport();
 case 'useSources':return chooseSources();
 case 'reviseArticle':return chooseSources(true);
 case 'writeFromSources':return writeFromSources();
 case 'editArticle':{
  const previous=result;
  home();
  $('question').value=previous.task.title;
  $('reader').value=previous.task.reader;
  $('excerpts').value=previous.supplied.join('\n');
  document.querySelector('.addExcerpts').open=!!previous.supplied.length;
  privacy();$('question').focus();return}
 case 'mode':{
  modal.close();
  if(view.querySelector('.toolName'))return changeMode(b);
  const question=view.querySelector('.ask #question')?.value.trim();
  mode=b;kind='oled';home();
  if(question&&mode==='article'){$('question').value=question;privacy()}
  window.scrollTo(0,0);return
 }
 case 'memorize':case 'forget':{
  cfg.reader=(await api('remember',{reader:a==='forget'?'':$('reader').value})).reader;
  $('mem').textContent=cfg.reader?'已保存受众 · '+cfg.reader:'已清除偏好';return}
 case 'offline':
  $('online').checked=$('live').checked=false;privacy();$('start').focus();return;
 case 'start':return startTask(false);
 case 'authorize':return startTask(true);
 case 'ver':version=+b;idx=0;draw();return;
 case 'claim':idx=+b;draw();if(innerWidth<=790)$('detail').scrollIntoView({block:'start'});return;
 case 'compare':return compare();
 case 'steps':return dialog('运行记录',`<p class="callout">${result.replay?'这份记录来自已经完成的实测，打开时不会重新调用接口。':'此处显示本轮任务记录。'}　${esc(result.model)} · ${result.calls} 次请求</p>${result.outline.length?'<div class="doc">提纲　'+result.outline.map(esc).join('　')+'</div>':''}${steps(result.log)}`);
 case 'export':{
  const r=result;
  dialog('阅读与导出',`<h2>${esc(r.task.title)}</h2><p class="note">${esc(r.source)}　·　${esc(r.status)}</p>
   ${r.status!=='核查通过'?'<p class="callout warn">这份稿件仍需复核。导出仅用于保存草稿。</p>':''}
   ${r.versions.at(-1).lines.map((l,i)=>`<div class="doc">${r.outline.length?'<h3>'+esc(r.outline[i])+'</h3>':''}<p>${esc(l)} <b>〔E${i+1}〕</b></p></div>`).join('')}
   <p class="small">将导出 Markdown 文件，包含稿件、证据摘述及逐句核查记录。不会自动发布。</p>`,btn('确认下载 Markdown','download','primary')+btn('取消','close'));return}
 case 'download':{
  const data=await api('export',{rid:result.rid,confirmed:true});
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data.text],{type:'text/markdown;charset=utf-8'}));
  a.download=(result.referenceDraft?'SciWrite-待核实-':'SciWrite-')+result.key+'-'+result.rid.slice(0,7)+'.md';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1500);modal.close();return}
 case 'replay':return dialog('实测回放',`<p class="note">读取随项目保存的公开样例和模型实测结果。本次查看不会联网。</p>
 ${cfg.factCase?'<button class="file" data-cmd="load:facts">海水 · 事实核查对照<span>用新版规则复查千问实测稿，查看原句、证据和修订建议</span></button>':''}
 ${cfg.partialReplay?'<button class="file" data-cmd="load:salt_partial">海水 · 部分采纳实测稿<span>375 字符 · 已有三条资料，可继续退修</span></button>':''}
 ${cfg.autoRevision?'<button class="file" data-cmd="load:salt">海水 · 五节实测原稿<span>海水为什么是咸的？ · 可直接退修</span></button>':''}${Object.entries(cfg.replays).map(([k,t])=>`<button class="file" data-cmd="load:${k}">${esc(t)}<span>${esc(k==='mercury'?'水星的一年、自转周期和太阳日有什么不同？':cfg.library[k==='create'?'oled':k].title)}</span></button>`).join('')||'未找到样例。'}`);
 case 'load':{const rec=await api('replay',{key:b});if(b==='facts')return showFactCase(rec);modal.close();show(rec);return}
 }
}
modal.addEventListener('close',()=>{if(!modal.open)modal.replaceChildren()});
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 dispatch(b.id==='home'?'back':b.id==='replay'?'replay':b.dataset.cmd).catch(e=>tell(e.message))
});
api('config').then(c=>{
 cfg=c;
 // 更新文件后，旧的本机进程仍可能为上一次练习提供服务。
 if(c.direct&&!c.referenceDraft)document.title='SciWrite · 旧版工作室';
 if(!c.articles||typeof articleAction!=='function'){
  delete modeName.article;mode='study';
  tell('这是旧版会话。请在新启动的工作室里体验完整创作。')
 }
 newQuestion()
}).catch(e=>tell(e.message));
