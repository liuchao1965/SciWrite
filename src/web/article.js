'use strict';
function flightArt(){
 return `<svg class="art" viewBox="0 0 260 116" fill="none" aria-hidden="true">
 <path d="M22 87C75 124 165 87 116 63S47 72 70 91C94 112 150 73 183 50" stroke="#80a69b" stroke-width="1.5" stroke-dasharray="5 5"/>
 <circle cx="40" cy="47" r="12" fill="#efd49b"/><circle cx="231" cy="84" r="4" fill="#75ad9c"/>
 <path d="M117 40L237 8L181 92L168 58Z" fill="#fff" stroke="#297763" stroke-width="2" stroke-linejoin="round"/>
 <path d="M237 8L168 58L157 83L156 54Z" fill="#94d9be" stroke="#297763" stroke-width="2" stroke-linejoin="round"/>
 <path d="M157 83L174 73L168 58Z" fill="#297763"/></svg>`
}
function selectedPack(){
 const norm=s=>s.replace(/[\s，,。！？!?、]+/g,'').toLowerCase();
 const q=norm($('question').value);
 return cfg.articles.find(p=>[p.title,...p.aliases].some(s=>norm(s)===q))
}
function matchedPack(){
 const exact=selectedPack();
 if(exact)return exact;
 const question=$('question').value.replace(/[\s，,。！？!?、]+/g,'').toLowerCase();
 const related=cfg.articles.filter(p=>p.topics.some(k=>question.includes(k)));
 return related.length===1?related[0]:null
}
function pickArticle(index){
 $('question').value=cfg.articles[index]?.title||'';
 $('online').checked=$('live').checked=false;
 privacy();
 if(index<0)$('question').focus()
}
function articleAction(){
 if(mode!=='article')return '';
 if($('online').checked)return '创作全文';
 return selectedPack()?($('live').checked?'检索资料':'生成示范稿'):($('live').checked?'检索资料':'整理资料初稿')
}
let planTimer;
function planPreview(q){
 clearTimeout(planTimer);
 if(!cfg.researchV2||!$('live').checked||!q)return;
 const box=$('preview');
 planTimer=setTimeout(async()=>{
  try{
   const plan=await api('plan',{question:q});
   if($('preview')!==box||!$('live').checked||$('question').value.trim()!==q)return;
   const sites=plan.sites.length?'优先核对　'+plan.sites.join('、')+'\n':'';
   box.textContent+='\n\n'+sites+plan.queries.map((pair,i)=>(i?'不足时补检':'候选检索词')+'　'+pair.join(' / ')).join('\n')
   for(const [topic,queries] of Object.entries(plan.subqueries||{})){
    box.textContent+='\n若缺少「'+topic+'」的资料，可改用　'+queries.map(pair=>pair.join(' / ')).join(' 或 ')
   }
  }catch{ /* 本地预览不影响已有授权范围 */ }
 },180)
}
function articlePreview(){
 const pack=matchedPack(),demo=selectedPack(),live=$('live').checked,online=$('online').checked;
 const extra=lines('excerpts'),q=$('question').value.trim();
 const examples=cfg.articles.slice(0,3);
 $('topics').innerHTML=examples.map((p,i)=>btn(p.name,'pick:'+i,p===demo?'on':'')).join('')+btn('自选题目','pick:-1',examples.includes(demo)?'':'on');
 $('length').disabled=!online;
 $('length').options[0].textContent=online?'约 500 字':'约 500 字 · 本地';
 if(!online)$('length').value='500';
 const rounds=online&&cfg.autoRevision?+$('limit').value:0;
 $('draftNote').textContent=rounds?'发现问题后只修改相关章节，再次复核评分。'+(live?'缺证时可联网补查。':'只使用已有材料。'):online?'按目标篇幅分节撰写，资料不足时会提示补证。':'';
 $('privacy').textContent=demo?'离线示范使用已编写的科普内容和本地资料。':pack?'匹配到相关的本地资料。离线将按句整理，保留引文。':'离线整理至少需要两条公开摘录，系统按句提取并标明出处。';
 const sourceInfo=pack?`<div class="line"><h2>选题资料</h2><span class="counter">本地 ${pack.cards.length} 条</span></div>
 ${pack.cards.map((c,i)=>`<div class="doc"><b>E${i+1}　${esc(c.publisher)}</b><p>${esc(c.brief)}</p>
 <a class="small" target="_blank" rel="noreferrer noopener" href="${esc(c.url)}">${esc(c.title)} ↗</a></div>`).join('')}`:
 `<h2>为新主题找资料</h2><div class="doc"><b>01　准备资料</b><p>勾选联网检索，或补充公开摘录。检索会自动筛选和去重。生僻主题可以在题目末尾加上英文关键词，帮助查找论文。</p></div>
 <div class="doc"><b>02　选择写法</b><p>本地整理保留材料原句。选择千问后，系统根据资料分节创作，再对照引用复核正文。</p></div>
 <div class="doc"><b>03　查看评价</b><p>查看结构缺口、长句和待核实的内容。点击文中的证据编号，可以回查原始摘录。</p></div>`;
 $('material').innerHTML=sourceInfo+`<div class="callout"><b>写作提纲</b><p class="note">导语　→　原理　→　实例　→　辨析　→　结语</p>
 ${extra.length?'已补充 '+extra.length+' 条摘录。':''}${live?'将筛选能回答问题的材料。':''}${demo&&!online&&(extra.length||live)?'示范正文保持原样，新增材料供对照。':''}</div>`;
 const parts=[];
 if(live)parts.push('检索范围　openstax.org · api.crossref.org\n'+(pack?'检索词　'+pack.terms.join(' / '):'从这个主题提取中英文关键词　'+q));
 if(online){
  parts.push('模型　'+cfg.model+'\n题目　'+q+'\n读者　'+$('reader').value+'\n目标篇幅　'+$('length').value+' 字');
  parts.push('参考材料\n'+[...(pack?.cards||[]).map(c=>c.brief),...extra,live?'另含本次检索保留的机构摘述、教材节选和论文摘要。':''].join('\n'));
  parts.push('后续还将发送提纲、已写的章节和引用编号。密钥仅用于向硅基流动验证身份。')
  if(rounds)parts.push('最多退修 '+rounds+' 轮，发送问题清单、修订稿'+(live?'及补查入选的摘述。':'。'));
 }
 $('preview').textContent=parts.join('\n\n');
 planPreview(q)
}
function articleEvidence(c){
 return `<div class="doc"><b>E${c.id}　${esc(c.publisher)}　·　${esc(c.kind)}</b><p>${esc(c.brief)}</p>
 ${c.anchors?`<p class="note">预编中文摘述 · 访问时已定位原文词组　${c.anchors.map(esc).join(' / ')}</p>`:''}
 ${c.reason?`<p class="note">入选依据　${esc(c.reason)}</p>`:''}
 ${c.credit?`<p class="note">英文原文节选，已整理格式。<a href="${esc(c.credit)}" target="_blank" rel="noreferrer noopener">教材作者与许可 ↗</a></p>`:''}
 ${c.url?`<a class="small" href="${esc(c.url)}" target="_blank" rel="noreferrer noopener">${esc(c.title)} ↗</a>`:esc(c.title)}</div>`
}
function articleSource(id){
 const c=result.cards.find(x=>x.id===id);
 const roles=parts=>parts.filter(p=>p.refs.includes(id)).map(p=>esc(p.role)).join('、')||'未引用';
 const related=result.originalCalls
  ?`原稿引用　${roles(result.parts)}<br>修订建议引用　${roles(result.factReview.filter(p=>p.after))}`
  :'对应章节　'+roles(result.parts);
 dialog('核对引用 · E'+id,articleEvidence(c)+`<div class="note">${related}</div>`)
}
function revisionHistory(r){
 const turns=r.revisions||[];
 if(!turns.length)return r.rounds&&r.reviewed?'<p class="callout">检查完成，未发现需要修改的问题。</p>':'';
 const adopted=new Set(turns.flatMap(t=>t.changed||[]));
 const pending=turns.at(-1).pending||[];
 const points=q=>`<b>${q.total}</b> 分`;
 const refs=p=>p.refs.length?p.refs.map(id=>'E'+id).join(' · '):'待补引用';
 const version=(label,p)=>`<div class="copy"><b>${label} · ${esc(p.heading)}</b><p>${esc(p.text)}</p><small>${refs(p)}</small></div>`;
 return `<section class="card revisions"><div class="line"><h2>自动检查与修改</h2><span>${points(turns[0].before)} → ${points(r.quality)}</span></div>
 <p class="note">已执行 ${turns.length} 轮，授权上限 ${r.rounds||turns.length} 轮 · 已采纳 ${adopted.size} 个章节的修改 · 新增 ${turns.reduce((n,t)=>n+t.added.length,0)} 条材料 · 仍需人工复核</p>
 ${pending.length?`<p class="callout warn">仍需处理　${esc(pending.join('、'))}</p>`:''}
 ${turns.map((t,i)=>{
   const current=turns[i+1]?.original||r.parts;
   const retained=t.retained||{};
   const label=t.state||(t.accepted?'已采纳':'保留上一版');
   return `<details><summary>第 ${t.number} 轮 · ${t.reviewOnly?'分组复核 · ':''}${esc(label)}　${t.changed.length} / ${Object.keys(t.issues).length} 节${Object.keys(retained).length?'　保留原文　'+esc(Object.keys(retained).join('、')):''}</summary>
   <p>${esc(t.reason)} 本轮请求 ${t.calls} 次。${t.added.length?'新增资料 '+t.added.map(id=>btn('E'+id,'source:'+id,'cite')).join(' '):''}</p>
   ${t.after?`<p class="note">修改前 ${points(t.before)} · 候选稿 ${points(t.candidate||t.after)} · 实际保留 ${points(t.after)}</p>
   <p class="note">保留稿复评　${t.before.metrics.map((m,j)=>esc(m.label)+' '+m.score+' → '+t.after.metrics[j].score).join('　·　')}</p>`:''}
   ${t.pending?.length?`<p class="note">本轮后仍需处理　${esc(t.pending.join('、'))}</p>`:''}
   ${t.deferred?.length?`<p class="note">待事实问题解决后再润色　${esc(t.deferred.join('、'))}</p>`:''}
   ${t.original.map((p,n)=>t.issues[p.role]?`<div class="doc"><b>${esc(p.role)}</b>　${t.changed.includes(p.role)?badge('已采纳','ok'):badge('保留原文','weak')}<p class="note">${esc(t.issues[p.role].join('。'))}</p>
   ${retained[p.role]?`<p class="note caution">未采纳原因　${esc(retained[p.role])}</p>`:''}
   ${t.accepted&&t.changed.includes(p.role)?`<div class="columns">${version('修改前',p)}${version('修改后',current[n])}</div>`:''}</div>`:'').join('')}</details>`
 }).join('')}</section>`
}
function factRows(r,preview=false){
 const labels={};
 for(const c of r.cards)labels[c.id]=c.publisher;
 return r.factReview.map(row=>`<section class="factRow">
  <div class="between"><h3>${esc(row.role)}</h3>${badge(row.state,preview||row.state==='仍需核对'?'weak':'ok')}</div>
  ${row.findings.map(f=>`<div class="factIssue">
  <p><b>${esc(f.kind)}</b>　${esc(f.claim)}</p>
  <p class="note caution">${esc(f.reason)}</p>
  ${f.evidence?`<details><summary>核对 E${f.evidence.id} 摘述 · ${esc(labels[f.evidence.id])}</summary>
  <p class="note">${esc(f.evidence.quote)}</p></details>`:''}</div>`).join('')}
  ${row.after?`<div class="factAnswer"><b>${preview?'建议改为':'实际保留'}</b>
  <p>${esc(row.after)} ${row.refs.map(id=>btn('E'+id,'source:'+id,'cite')).join(' ')}</p></div>`:''}
 </section>`).join('')
}
function showFactCase(r){
 modal.close();result=r;mode='article';state('本地复查');
 const n=r.factReview.reduce((s,row)=>s+row.findings.length,0);
 view.innerHTML=`<section class="factCase"><div class="intro"><div class="eyebrow">实测回放　/　事实核查</div>
 <h1>${esc(r.task.title)}</h1><p>原稿由千问生成，原任务请求 ${r.originalCalls} 次。本次只用归档的 ${r.cards.length} 条材料复查，没有联网。</p></div>
 <article class="card formcard"><h2>发现 ${n} 处需要核对的说法</h2>
 <p class="note">以下建议由本机生成，尚未经千问复核。新建创作时，修订内容通过复核后才会被采纳。</p>
 ${factRows(r,true)}
 <details><summary>查看原稿与来源</summary>
 ${r.parts.map(p=>`<h3>${esc(p.heading)}</h3><p>${esc(p.text)} ${p.refs.map(id=>btn('E'+id,'source:'+id,'cite')).join(' ')}</p>`).join('')}
 ${r.cards.map(articleEvidence).join('')}</details></article></section>`;
 window.scrollTo(0,0)
}
function showReferenceDraft(r){
 state('参考稿待核实');
 view.innerHTML=`<section class="intro"><div class="eyebrow flex">${esc(r.method)}　${badge(r.status,'weak')}</div>
 <h1>${esc(r.task.title)}</h1><p>${esc(r.task.reader)} · 正文 ${r.quality.size} 字符 · 模型请求 ${r.calls} 次</p></section>
 <div class="strip"><div class="controls">${btn('查看智能体协作过程','steps')}${btn('导出文章','articleExport','primary')}</div></div>
 <p class="callout warn" id="referenceNotice">${esc(r.notes[0])}</p>
 <div class="layout reading"><article class="card formcard story" id="story">
 ${r.parts.map(p=>`<section><h2>${esc(p.heading)}</h2><div class="textblock">${esc(p.text)}</div></section>`).join('')}
 </article><aside class="card formcard sticky appraisal" id="quality">
 ${r.questions.length?`<h2>建议核实的问题</h2><ol>${r.questions.map(s=>`<li>${esc(s)}</li>`).join('')}</ol>`:''}
 <h2>本机文字检查</h2>
 ${r.quality.metrics.map(m=>`<div class="doc"><b>${esc(m.label)}</b><p class="small">${esc(m.detail)}</p></div>`).join('')}
 <p class="callout warn">${esc(r.quality.warning)}</p>
 </aside></div>`;
 window.scrollTo(0,0)
}
function showArticle(r){
 if(r.referenceDraft)return showReferenceDraft(r);
 const q=r.quality;
 const canRevise=cfg.autoRevision&&r.reviewed&&r.parts.length===5&&r.judgments;
 const followup=canRevise?btn('退修这篇稿','reviseArticle',r.direct?'':'primary'):
  cfg.researchV2&&(r.method!=='千问创作'||r.status==='待补引用')?btn('用这批资料写全文','useSources',r.direct?'':'primary'):'';
 const actions=r.direct?
  btn('查看智能体协作过程','steps')+btn('导出文章','articleExport','primary'):
  btn('运行记录','steps')+btn('导出文章','articleExport')+followup;
 state(r.replay?'本地回放':r.calls?'已请求模型':r.live?'检索结束':'本机处理');
 view.innerHTML=`<section class="intro"><div class="eyebrow flex">完整创作　/　${esc(r.method)}　${badge(r.status,'weak')}</div>
 <h1>${esc(r.task.title)}</h1><p>${esc(r.task.reader)} · 正文 ${q.size} 字符 · ${r.cards.length} 条材料 · ${r.replay?'历史模型请求':'联网取得 '+r.fetched+' 条 · 模型请求'} ${r.calls} 次</p></section>
 <div class="strip">${r.direct?'':btn('调整选题与资料','editArticle')}<div class="controls">${actions}</div></div>
 ${r.factReview?.length?`<details class="card factPanel"><summary>事实核查与纠错 · ${r.factReview.length} 节　查看原句和处理结果</summary>${factRows(r)}</details>`:''}
 ${r.direct?'':revisionHistory(r)}
 ${r.notes.map(s=>`<p class="callout warn note">${esc(s)}</p>`).join('')}
 <div class="layout reading"><article class="card formcard story" id="story">
 ${r.parts.map((p,i)=>`<section>${p.heading?`<h2>${esc(p.heading)}</h2>`:''}
 <div class="textblock">${esc(p.text)} ${p.refs.length?p.refs.map(n=>btn('E'+n,'source:'+n,'cite')).join(' '):badge('待补引用','weak')}</div>
 ${q.checks[i].ok?'':`<p class="note caution">${esc(q.checks[i].reasons.join(' · '))}</p>`}</section>`).join('')}
 ${r.direct?revisionHistory(r):''}
 <details id="bibliography" ${r.direct?'':'open'}><summary>参考资料与摘述　${r.cards.length}</summary>
 ${r.reselected?'<p class="note">这里只列出补查后的资料，首批未通过的材料已排除。</p>':r.live?`<p class="note">${r.log.filter(row=>row[1].endsWith('入选')).map(row=>esc(row[1]+' '+row[2])).join('　·　')}</p>`:''}
 ${r.cards.map(articleEvidence).join('')}</details>
 ${r.direct?`<details><summary>更多操作</summary><div class="controls mt">${btn('调整选题与资料','editArticle')}${followup}</div></details>`:''}</article>
 <aside class="card formcard sticky appraisal" id="quality">
 <div class="line"><h2>综合评价</h2><strong>${q.total}<small> / 100</small></strong></div>
 ${q.topic?`<div class="callout ${q.topic.score<100?'warn':''}"><b>主题匹配　${q.topic.score} / 100</b><p>正文${esc(q.topic.body)} · 引用${esc(q.topic.evidence)}</p><small>按主题与解释线索初筛，请自行确认是否答题。</small></div>`:''}
 ${q.metrics.map(m=>`<div class="metric"><div class="line"><b>${esc(m.label)}</b><b>${m.score}</b></div>
 <progress value="${m.score}" max="100" aria-label="${esc(m.label)}"></progress><p class="small">${esc(m.detail)}</p></div>`).join('')}
 <p class="callout">${esc(q.warning)}</p>
 ${q.suggestions.length?`<h3>建议修改</h3>${q.suggestions.map(s=>`<p class="note">· ${esc(s)}</p>`).join('')}`:''}
 <details><summary>逐节复核</summary>${q.checks.map(c=>`<div class="doc"><b>${esc(c.role)}</b>　${esc(c.reasons.join(' · ')||'未触发风险提示')}
 ${c.comment?`<p class="note">模型意见　${esc(c.comment)}</p>`:''}</div>`).join('')}</details>
 <details><summary>评分依据</summary><p class="note">${q.topic?'主题匹配分别检查正文和引用材料，各占 50 分，限制总分与科学准确性上限。':''}完整性占 30%，检查五项结构和篇幅。可读性占 30%，按目标受众检查长句和重复句。科学准确性占 40%，检查引文对应、数字和单位、来源链接及模型复核意见。含未核实摘录或检索摘要时，此项最高 75 分。</p></details>
 </aside></div>`;
 window.scrollTo(0,0)
}
function articleExport(){
 if(result.referenceDraft)return dialog('导出待核实参考稿',`<h2>${esc(result.task.title)}</h2>
 <p class="callout warn">${esc(result.notes[0])}</p><p>下载的 Markdown 文件会保留“待核实”标记，不会自动发布。</p>`,
 btn('确认下载 Markdown','download','primary')+btn('取消','close'));
 dialog('导出文章',`<h2>${esc(result.task.title)}</h2><p class="note">正文、引用、资料摘述与综合评价将一起保存到本机 Markdown 文件。${result.revisions?.length?'包含自动检查与修改记录和各轮原稿。':''}</p>
 <p class="callout warn">稿件仍需人工复核，下载不会自动发布。</p>`,btn('确认下载 Markdown','download','primary')+btn('取消','close'))
}
function chooseSources(revise=false){
 const r=result;
 const cards=revise?r.cards.filter(c=>r.selectedIds.includes(c.id)):r.cards;
 dialog(revise?'退修这篇稿':'用这批资料写全文',`<h2>${esc(r.task.title)}</h2>
 <p class="note">${revise?'通过复核的修改按节保留，下一轮只处理剩余问题。若复核格式出错，下一轮将沿用改稿分组复核。':'沿用当前材料，先选材，再分节写作和复核。退修时按章节采纳。'}</p>
 <div class="fields pair"><label>目标篇幅<select id="writeLength" ${revise?'disabled':''}>${[500,800,1200].map(n=>`<option value="${n}" ${n===r.task.length?'selected':''}>约 ${n} 字</option>`).join('')}</select></label>
 ${cfg.autoRevision?`<label>自动检查与修改<select id="writeRounds">${revise?'':'<option value="0">只核查</option>'}<option selected value="1">最多 1 轮</option><option value="2">最多 2 轮</option></select></label>`:''}</div>
 ${cfg.autoRevision?`<label class="check" id="extraOpt"><input type="checkbox" id="extraSearch" ${revise?'checked':''}>缺少依据时联网补查一次</label>`:''}
 <div class="scope mt"><b>仅授权本轮 · ${esc(cfg.model)}</b><p id="writeScope"></p><p class="note">模型可能计费，请先确认账号权限与<a href="https://www.siliconflow.cn/models/Qwen%2FQwen2.5-7B-Instruct" target="_blank" rel="noreferrer noopener">当前价格</a>。</p>
 <details><summary>核对发送材料</summary>${revise?r.parts.map(p=>`<p><b>${esc(p.role)} · ${esc(p.heading)}</b>　${esc(p.text)}</p>`).join(''):''}${cards.map(c=>`<div class="doc">E${c.id}　${esc(c.brief)}</div>`).join('')}</details></div>
 ${cfg.configured?'<p class="note">使用本机配置的密钥验证身份。</p>':'<label class="mt">硅基流动 API 密钥<input type="password" id="writeKey" autocomplete="off" placeholder="仅用于本次身份验证"></label>'}
 <p class="note" role="alert" id="writeError"></p>`,
 btn(revise?'同意并开始退修':'同意并创作全文','writeFromSources','primary')+btn('取消','close'));
 function update(){
  const rounds=+($('writeRounds')?.value||0),length=+$('writeLength').value;
  if($('extraOpt'))$('extraOpt').hidden=!rounds;
  const extra=!!(rounds&&$('extraSearch')?.checked);
  const cap=(revise?0:8)+rounds*(length===500?4:6);
  $('writeScope').textContent=(rounds?'本次最多退修 '+rounds+' 轮。':'只核查，不退修。')+'硅基流动会收到题目、读者（'+r.task.reader+'）、篇幅、提纲、材料、正文和引用'+(rounds?'、退修意见和修订稿':'')+'。含重试最多 '+cap+' 次模型请求。'+(extra?publicScope+researchScope+'新入选摘述会发给千问。':'不访问检索站点。');
  $('writeScope').dataset.settings=[length,rounds,extra].join('/')
 }
 $('writeLength').onchange=update;
 if($('writeRounds'))$('writeRounds').onchange=$('extraSearch').onchange=update;
 update()
}
function writeFromSources(){
 const key=$('writeKey'),r=result;
 if(key&&!key.value.trim()){
  $('writeError').textContent='请在本机填写本次使用的 API 密钥。';key.focus();return
 }
 const d={key:'article',mode:'article',sourceRid:r.rid,online:true,live:false,consent:true,
          question:r.task.title,reader:r.task.reader,length:+$('writeLength').value};
 if(cfg.autoRevision){
  d.reviseOnly=$('writeLength').disabled;
  d.rounds=+$('writeRounds').value;
  d.supplement=!!(d.rounds&&$('extraSearch').checked);
  if($('writeScope').dataset.settings!==[d.length,d.rounds,d.supplement].join('/')){
   $('writeError').textContent='设置已改变，请重新打开确认窗口。';return
  }
 }
 if(key){d.password=key.value.trim();key.value=''}
 modal.close();return launch(d)
}
