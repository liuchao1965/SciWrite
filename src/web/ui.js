'use strict';
const $=id=>document.getElementById(id),view=$('view'),modal=$('dialog');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const types={S:'ok',U:'weak',C:'bad',R:'pending',M:'lost'};
const modeName={study:'对照实验',create:'创作短文',audit:'核查初稿'};
const tone=r=>r.status==='核查通过'?'ok':'weak';
const topics={oled:'深色模式',mars:'火星计时',moon:'月球自转',lab:'虚构样屏',custom:'自备摘录'};
const btn=(t,a,cl='outline')=>`<button class="${cl}" data-cmd="${a}">${esc(t)}</button>`;
const badge=(s,cl)=>`<span class="pill ${cl}">${esc(s)}</span>`;
let cfg,kind='oled',mode='study',result,idx=0,version=0,busy=false,timer;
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
function home(){
 if(busy)return;
 state("本机处理");result=null;
 view.innerHTML=`<section class="intro between"><div><div class="eyebrow">科普写作　/　新建任务</div>
 <h1>写一篇经得起追问的科普短文</h1>
 <p>先选题，再逐句核对证据。你可以对照两个版本，查看哪些改动有依据。</p></div>${$('illustration').innerHTML}</section>
 <div class="layout"><section class="card formcard">
 <div class="line"><h2>写作任务</h2><span class="tag">默认离线</span></div>
 <div class="tabs" id="modes">${Object.entries(modeName).map(([k,t])=>btn(t,'mode:'+k,k===mode?'active':'')).join('')}</div>
 <div class="note" id="description"></div>
 <div id="topics" class="chips"></div>
 <label>核心问题<input id="question" maxlength="100" autocomplete="off" placeholder="写出这篇文章想回答的具体问题"></label>
 <div class="fields"><label>目标读者<select id="reader">${cfg.readers.map(t=>`<option ${cfg.reader===t?'selected':''}>${t}</option>`).join('')}</select></label>
 <label>目标篇幅<select id="length"><option value="100">约 100 字</option><option selected value="150">约 150 字</option><option value="200">约 200 字</option></select></label>
 <label>退修上限<select id="limit"><option value="0">只核查</option><option value="1">1 轮</option><option selected value="2">2 轮</option></select></label></div>
 <div class="line"><span class="small" id="mem">${cfg.reader?'已保存受众 · '+esc(cfg.reader):'未保存偏好'}</span><div>${btn("记住读者","memorize","text")}${btn('清除','forget','text')}</div></div>
 <label id="draftLabel" class="mt">待核查稿件<textarea id="draft" rows="4" spellcheck="false"></textarea></label>
 <p class="note" id="draftNote"></p>
 <div class="topline mt">
 <label class="check" id="webOpt"><input type="checkbox" id="live">联网回读原始网页，核对证据位置</label>
 <label class="check" id="qOpt"><input type="checkbox" id="online">使用千问处理本次文字</label>
 <p class="small mt" id="privacy"></p>
 </div>
 <div class="finish"><span id="sendHint" class="small"></span><button class="primary" id="start" data-cmd="start">开始核查 →</button></div>
 </section><section class="card formcard sticky"><div id="material"></div></section></div>`;
 changeTopic(kind);
 $('online').onchange=$('live').onchange=privacy
}
function changeMode(m){
 mode=m;
 document.querySelectorAll('#modes button').forEach(b=>b.classList.toggle('active',b.dataset.cmd==='mode:'+m));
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
 let remote=$('online').checked||$('live').checked;
 $('privacy').textContent=$('online').checked?'使用 '+cfg.model+'。发送前将展示本轮所用材料。':'仅使用本机规则。无法判定的改写保留待复核。';
 $('sendHint').textContent=remote?'先确认发送范围':'不发送数据';
 $('start').textContent=remote?'确认范围 →':({audit:'开始核查',create:'整理短文',study:'运行对照'})[mode]+' →'
}
const lines=id=>$(id).value.split('\n').map(x=>x.trim()).filter(Boolean);
function input(){
 const d={key:kind,question:$('question').value.trim(),reader:$('reader').value,length:+$('length').value,limit:+$('limit').value,
  live:$('live').checked,online:$('online').checked,mode};
 if(!d.question)throw Error('请补充要回答的具体问题。');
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
function confirmInput(){
 const d=input();if(!d.online&&!d.live)return launch(d);
 dialog('核对本次发送范围',`${d.live?'<p class="callout">本机只向资料网站请求指定公开网页，不携带稿件或密钥。</p><p class="note">'+esc(cfg.library[kind].url)+'</p>':''}
 ${d.online?`<div class="doc"><b>硅基流动 · ${esc(cfg.model)}</b><p>以下文字及后续生成的提纲、修订稿、核查意见会按需发送。服务端可能处理或保留请求内容，请勿输入私人信息。</p>
 <pre>${esc([d.question,d.reader+' · '+modeName[mode],...(d.excerpts||cfg.library[kind].cards.map(x=>x[2])),...(d.draft||[])].join('\n'))}</pre>
 ${cfg.configured?'<p class="small">已配置本机服务密钥，不向浏览器显示。</p>':'<label>本次使用的 API 密钥<input id="key" type="password" autocomplete="off" placeholder="仅当前任务使用"></label>'}</div>`:''}
 <label class="check"><input id="allow" type="checkbox">我已查看并同意本次联网范围</label><p id="err" class="note"></p>`,btn('确认运行','proceed','primary')+btn('取消','close'))
}
function steps(log){
 return log.map(([a,w,o],i)=>`<div class="entry"><b>${String(i+1).padStart(2,'0')}</b><span>${esc(a)}</span><span><strong>${esc(w)}</strong>　${esc(o)}</span></div>`).join('')
}
async function launch(d){
 if(busy)return;busy=true;state("运行中");
 const submit=$('start');submit.disabled=true;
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
 }catch(e){if(saved)view.replaceChildren(saved);state("本机处理");throw e}
 finally{delete d.password;busy=false;submit.disabled=false}
}

function show(r){
 result=r;idx=0;version=0;kind=r.key;mode=r.mode;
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
 case 'back':home();window.scrollTo(0,0);return;
 case 'topic':changeTopic(b);return;
 case 'mode':changeMode(b);return;
 case 'memorize':case 'forget':{
  cfg.reader=(await api('remember',{reader:a==='forget'?'':$('reader').value})).reader;
  $('mem').textContent=cfg.reader?'已保存受众 · '+cfg.reader:'已清除偏好';return}
 case 'start':return confirmInput();
 case 'proceed':{
  if(!$('allow').checked){$('err').textContent='请先确认发送范围。';return}
  if($('key')&&!$('key').value.trim()){$('err').textContent='请填写本次使用的密钥。';return}
  const d={...input(),consent:true,password:$('key')?.value||''};
  modal.close();return launch(d)}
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
  a.download='SciWrite-'+result.key+'-'+result.rid.slice(0,7)+'.md';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1500);modal.close();return}
 case 'replay':return dialog('实测回放',`<p class="note">读取随项目保存的公开样例和模型实测结果。本次查看不会联网。</p>${Object.entries(cfg.replays).map(([k,t])=>`<button class="file" data-cmd="load:${k}">${esc(t)}<span>${esc(k==='mercury'?'水星的一年、自转周期和太阳日有什么不同？':cfg.library[k==='create'?'oled':k].title)}</span></button>`).join('')||'未找到样例。'}`);
 case 'load':{const rec=await api('replay',{key:b});modal.close();show(rec);return}
 }
}
modal.addEventListener('close',()=>{if(!modal.open)modal.replaceChildren()});
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 dispatch(b.id==='home'?'back':b.id==='replay'?'replay':b.dataset.cmd).catch(e=>tell(e.message))
});
api('config').then(c=>{cfg=c;home()}).catch(e=>tell(e.message));
