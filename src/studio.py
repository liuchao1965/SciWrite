"""主编按观察结果决定补证、退修、停止。每次 run() 都创建全新会话。"""
from datetime import datetime
from time import monotonic
from agents import Planner,Researcher,Writer,Verifier,CopyEditor,Chief
from provider import MODEL,Unavailable
from tools import fetch, sensitive, numbers
from repository import LIB
from article import compose, markdown


def run(key="",question="",reader="",length=150,mode="audit",live=False,
        model=None,consent=False,excerpts=None,draft=None,limit=2,get=fetch,missing=(),observer=None,snapshot=None,
        rounds=0,supplement=False,revise_only=False,direct=False,allow_reference=False):
    if (model or live) and consent is not True:
        raise ValueError("请先核对并同意本轮发送范围。")
    if mode=="article":
        return compose(question, reader, length, excerpts, live=live, model=model,
                       consent=consent, observer=observer, snapshot=snapshot,
                       rounds=rounds, supplement=supplement, revise_only=revise_only,direct=direct,
                       allow_reference=allow_reference)
    if mode not in ("audit","create","study") or type(limit)!=int or not 0<=limit<=2:
        raise ValueError("模式或退修上限无效。")
    if type(length)!=int or not 80<=length<=450:
        raise ValueError("请选择 80 至 450 字的目标。")
    if not isinstance(question,str) or not isinstance(key,str) or not isinstance(excerpts or [],list):
        raise ValueError("输入格式无效。")
    question=question.strip() or LIB.get(key,{}).get("title","")
    planner,researcher,writer,editor,verifier,chief=Planner(),Researcher(get),Writer(),CopyEditor(),Verifier(),Chief()
    key,pack=planner.prepare(key,question,reader,excerpts)
    if key=="lab":live=False
    task=dict(title=question,reader=reader,length=length)
    log=[]
    start=monotonic()
    failed=False
    initial_calls=model.calls if model else 0
    def trace(who,what,result):
        log.append([who,what,result])
        if observer:observer(log[-1])
    def call(who,prompt,data,validate):
        nonlocal failed
        if not model or failed:
            trace(who,"本地处理" if not failed else "中止在线步骤","按固定资料和本地规则处理")
            return None
        try:
            count=model.calls
            result=model.ask(prompt,data,validate)
            trace(who,"千问调用",f"{model.calls-count} 次请求，字段检查通过")
            return result
        except Unavailable as e:
            failed=True
            trace(who,"模型不可用",str(e))
            return None
    trace("策划","确认写作要求",f"{reader} · 目标约 {length} 字 · {question}")
    trace("检索","选择来源",pack["title_en"])
    cards=researcher.collect(pack,live,trace,missing)
    if key=="lab" and 2 in missing:
        cards[2]["location"]="来源不可用"
    # 同一测量、同一单位出现两个值时，公开摘录要先厘清口径。
    if key=="custom":
        import re
        for i,a in enumerate(cards):
            for b in cards[:i]:
                if (numbers(a["brief"])!=numbers(b["brief"]) and
                    re.sub(r"\d+(?:\.\d+)?","#",a["brief"])==re.sub(r"\d+(?:\.\d+)?","#",b["brief"])):
                    a["conflict"]=b["conflict"]=True
    briefs=[c["brief"] for c in cards]
    if draft is None:
        draft=pack["draft"]
    if (not isinstance(draft,list) or len(draft)!=len(cards)
        or any(not isinstance(t,str) or not 2<=len(t.strip())<=260 or sensitive(t) for t in draft)):
        raise ValueError(f"需提供 {len(cards)} 个与证据同序的段落，每段 2 至 260 字，请去掉个人信息和链接。")
    blocked=any(c.get("conflict") or c["location"]=="来源不可用" for c in cards)
    if blocked:
        trace("主编","停止外发","存在来源缺失或冲突，不调用语言模型。")
        failed=True
    if mode=="create":
        outline=planner.outline(task,briefs,call)
        initial=writer.compose(task,briefs,outline,call)
        if not model:
            trace("撰稿","整理材料","按证据顺序组合中文卡片，未进行自由创作。")
        lines=editor.edit(initial,reader,call)
    else:
        outline=[]
        initial=draft[:]
        trace("撰稿","接收固定初稿",f"{len(initial)} 段，顺序与证据卡对应")
        lines=editor.edit(initial,reader,call) if mode=="study" else initial[:]
        if mode=="audit":trace("审校","保持原稿", "先核查，采纳退修后再审校")
    baseline=lines[:]
    versions=[]
    searched=set()
    for round_no in range(limit+1):
        checked=verifier.audit(key,lines,cards,call)
        action,flagged=chief.decide(checked,round_no,limit,failed)
        trace("主编",f"第 {round_no+1} 次核查",f"{len(checked)} 条陈述，{len(flagged)} 段需处理 · {action}")
        versions.append(dict(lines=lines[:],checks=checked,action=action))
        if action!="退修":break
        for i in flagged:
            if i not in searched:
                researcher.revisit(cards[i],trace)
                searched.add(i)
        updated=writer.revise(lines,flagged,cards,call)
        ids=list(flagged)
        # 只审校拟改写的段落，其他已核实部分不交给模型改动。
        revised=editor.edit([updated[i] for i in ids],reader,call)
        for i,text in zip(ids,revised):
            lines[i]=text
        trace("审校","提交复核","修改段落 "+", ".join(str(i+1) for i in ids))
    if action=="核查通过" and key=="custom":action="仅与输入材料一致"
    if failed and not blocked:
        action="待人工复核"
    trace("主编","归档到本次会话",action)
    return dict(task=task,key=key,mode=mode,outline=outline,initial=initial,baseline=baseline,
        cards=cards,versions=versions,status=action,log=log,source=pack["publisher"],
        source_title=pack["title_en"],url=pack["url"],live=bool(live and pack["url"]),
        model=MODEL if model else "本地规则",calls=model.calls-initial_calls if model else 0,
        incomplete=failed,seconds=round(monotonic()-start,2),at=datetime.now().isoformat(timespec="seconds"))


def export_md(r):
    if r["mode"]=="article":
        return markdown(r)
    tags=" · ".join((r["status"],r["model"],r["source"]))
    body=[f'# {r["task"]["title"]}',tags]
    if r["status"]!="核查通过":body.append("**待复核草稿，不能用作已核实的结论。**")
    if r["key"]=="lab":body.append("虚构教学数据，不能作为真实设备表现的依据。")
    last=r["versions"][-1]
    for i,text in enumerate(last["lines"],1):
        if r["outline"]:
            body.append("### "+r["outline"][i-1])
        body.append(f"{text} 〔E{i}〕")
    body+=["## 核查明细","以下判断仅供复核。模型给出的解释不可直接作为科学依据。"]+[
        f'段 {c["index"]+1} · {c["method"]} · {c["label"]}　{c["text"]}　{c["reason"]}' for c in last["checks"]]
    body+=["## 资料与定位",r["source_title"],r["url"],r["at"]]
    for c in r["cards"]:
        body.append(f'E{c["id"]}　{c["location"]}　{c["quote"]}　{c["brief"]}')
    return "\n\n".join(body)
