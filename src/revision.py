"""完整稿的自动退修。仅改命中问题的章节，用同一套规则判断是否采纳。"""
from copy import deepcopy
from itertools import combinations
from provider import InvalidOutput, Unavailable
from research import component_sources, supplement
from review import assess, sentences_of, LIMITS, MARKER, ROLES
from factcheck import inspect_section, propose


def problems(task, parts, quality):
    """按章节合并事实、结构与语言问题。纯语言问题不会触发补查。"""
    result={}
    seen=set()
    limit=LIMITS[task["reader"]]
    for p,check in zip(parts,quality["checks"]):
        why=list(check["reasons"])
        if why and check["comment"] and any("模型提示" in hint for hint in why):
            why.append("初审意见供核对　"+check["comment"])
        sentences=sentences_of(p["text"])
        if any(len(s)>limit for s in sentences):
            why.append(f"拆分长句，每句尽量控制在 {limit} 字以内")
        if len(set(sentences))<len(sentences) or seen.intersection(sentences):
            why.append("消除与上文重复的句子")
        seen.update(sentences)
        if MARKER.search(p["text"]):
            why.append("删除正文内的编号，用 refs 指定实际依据")
        if p["role"] in quality["missing"]:
            why.append("充实本节内容")
        if quality["topic"].get("gaps"):
            if p["role"]=="原理":
                why.append("保留已有解释，补充「"+"、".join(quality["topic"]["gaps"])+"」的过程及相应引用")
        elif quality["topic"]["score"]<100:
            why.append("紧扣选题，改用直接回答问题的材料")
        if why:
            result[p["role"]]=why
    ratio=quality["size"]/task["length"]
    if ratio<.85 or ratio>1.25:
        for p,share in zip(parts,(.13,.30,.25,.20,.12)):
            if (len(p["text"])<task["length"]*share)==(ratio<.85):
                result.setdefault(p["role"],[]).append("按已有依据扩写" if ratio<.85 else "缩短过长段落")
    return result


def revision_queue(task, parts, quality, followup):
    """遇到漏答或续修时，先补回答、修正事实与引文，暂不改只有篇幅或语言建议的章节。"""
    issues=problems(task,parts,quality)
    if followup or quality["topic"].get("gaps"):
        evidence={c["role"] for c in quality["checks"] if not c["ok"]}
        if quality["topic"].get("gaps"):
            evidence.add("原理")
        if evidence:
            return {r:why for r,why in issues.items() if r in evidence}
    return issues


def choose_sections(task, cards, parts, judgments, updated, reviews, record):
    """正文、引用和审校意见始终一起选取。五节最多试算 31 种组合，不额外请求模型。"""
    before=record["before"]
    candidate=assess(task,updated,cards,reviews)
    record["candidate"]=candidate
    eligible=[]
    retained=record["retained"]
    for i,role in enumerate(ROLES):
        if role not in record["issues"]:
            continue
        check=candidate["checks"][i]
        if role in retained:
            continue
        if parts[i]==updated[i]:
            retained[role]="正文和引用未改变。"
        elif not check["ok"] or reviews[i]["code"]!="S" or role in candidate["missing"]:
            why="、".join(check["reasons"]) or "未通过本节复核"
            if reviews[i]["code"]!="S":
                why+="。复核意见　"+reviews[i]["reason"]
            retained[role]=why
        else:
            eligible.append(i)

    # 优先保留通过复核的最多章节。同样多时优先选择证据更充分、综合分更高的组合。
    best=None
    for size in range(len(eligible),0,-1):
        for indices in combinations(eligible,size):
            merged=[updated[i] if i in indices else p for i,p in enumerate(parts)]
            opinions=[reviews[i] if i in indices else j for i,j in enumerate(judgments)]
            score=assess(task,merged,cards,opinions)
            if (score["missing"] or score["topic"]["score"]<before["topic"]["score"]
                    or score["metrics"][2]["score"]<before["metrics"][2]["score"]
                    or score["total"]<before["total"]):
                continue
            remaining=problems(task,merged,score)
            fixed=sum(not before["checks"][i]["ok"] for i in indices)
            if score["total"]==before["total"] and not fixed and not any(ROLES[i] not in remaining for i in indices):
                continue
            rank=(fixed,score["metrics"][2]["score"],score["total"])
            if best is None or rank>best[0]:
                best=rank,indices,merged,opinions,score
        if best:
            break
    chosen=()
    final=before
    if best:
        _,chosen,parts,judgments,final=best
    for i in eligible:
        if i not in chosen:
            retained[ROLES[i]]="合并后未改善文章，或主题匹配、证据一致性、综合分下降。"
    changed=[ROLES[i] for i in chosen]
    label="部分采纳" if changed and retained else "已采纳" if changed else "保留上一版"
    reason=("采纳修改　"+"、".join(changed)+"。" if changed else "")
    if retained:
        reason+="保留原文　"+"、".join(retained)+"。"
    record.update(accepted=bool(changed),changed=changed,after=final,state=label,reason=reason)
    return parts,judgments,final


def review_groups(task, parts, judgments, updated, selected, record, model, trace, audit):
    """复用上轮改稿，只重审目标章节。最多两组，每组含重试最多两次请求。"""
    reviews=list(judgments)
    completed=False
    for group in (ROLES[:2],ROLES[2:]):
        indices=[i for i,role in enumerate(ROLES) if role in group and role in record["issues"]]
        if not indices:
            continue
        names="、".join(ROLES[i] for i in indices)
        trace("审校","分组复核",names)
        try:
            rows=audit(task,[updated[i] for i in indices],selected,model,trace)
        except Unavailable as error:
            # 认证或网络故障时不再请求。若前一组已有意见，仍可在本地核对这组修改。
            if not isinstance(error,InvalidOutput) and not completed:
                raise
            for i in indices:
                updated[i]=parts[i]
                record["retained"][ROLES[i]]="未取得有效复核意见。"+str(error)
            if not isinstance(error,InvalidOutput):
                break
            continue
        completed=True
        for i,row in zip(indices,rows):
            reviews[i]=row
    if not completed:
        raise InvalidOutput("分组复核仍未获得有效意见。"+next(iter(record["retained"].values())))
    return reviews


def revise(task, parts, cards, selected, judgments, rounds, model, trace, get, edit, audit, *, followup=False, searched=False):
    """get 为 None 时只核对本轮材料。每轮在副本上改稿，失败不覆盖上一版。"""
    quality=assess(task,parts,cards,judgments)
    history=[]
    awaiting_review=None
    for number in range(1,rounds+1):
        retry=awaiting_review is not None
        issues=deepcopy(history[-1]["issues"]) if retry else revision_queue(task,parts,quality,followup or number>1)
        if not issues:
            trace("主编","无需退修","没有发现可自动处理的问题。")
            break
        turn=f"第 {number} 轮"
        trace("主编",turn+("补做复核" if retry else "退修"),"、".join(role for role in ROLES if role in issues))
        if history and not retry:
            # 失败稿的意见仅供下一轮针对性纠错，不替换原文对应的审校结论。
            for role,reason in history[-1]["retained"].items():
                if role in issues:
                    issues[role].append("上轮修改未采纳　"+reason)
        record=dict(number=number,issues=issues,original=deepcopy(parts),before=quality,
                    added=[],changed=[],retained={},pending=[],candidate=None,reviewOnly=retry,
                    corrections=deepcopy(history[-1]["corrections"]) if retry else [],
                    accepted=False,state="保留上一版",reason="",after=None)
        history.append(record)
        calls=model.calls
        gaps=[c for c in quality["checks"] if not c["ok"]]
        missing=quality["topic"].get("gaps",[])
        needs_sources=quality["topic"]["score"]<100
        if missing:
            available=component_sources(task["title"],selected)
            needs_sources=any(not available[name] for name in missing)
            if not needs_sources:
                trace("主编","补写遗漏内容","已有对应材料，补写"+"、".join(missing)+"并核对引用。")
        if not retry and (gaps or needs_sources) and not searched:
            if get is None:
                trace("补查","仅使用已选材料","未授权新增检索，优先替换无依据的案例。")
            else:
                searched=True
                focus=("数据" if any("数值" in s for c in gaps for s in c["reasons"]) else
                       "实例" if "实例" in issues else "原理")
                trace("补查","核对"+focus,"只根据主题生成检索词，不向检索站点发送正文或摘录。")
                new=supplement(task["title"],cards,focus,trace,get)
                cards.extend(new)
                selected.extend(new)
                record["added"]=[c["id"] for c in new]
                if not new:
                    trace("补查","未发现新增依据","保留原有材料，删除或改写无法核实的内容。")
        try:
            if retry:
                updated,awaiting_review=awaiting_review,None
                reviews=review_groups(task,parts,judgments,updated,selected,record,model,trace,audit)
            else:
                updated=edit(task,deepcopy(parts),selected,issues,model,trace)
                # 只处理本轮目标。候选中的事实若仍有问题，尝试用已选材料收窄断言。
                # 所有改动（含引用）必须在模型复审前完成；失败则保留原稿。
                for i,p in enumerate(updated):
                    if p["role"] not in issues:
                        continue
                    candidate,changes=propose(p,selected,inspect_section(p,selected))
                    if changes:
                        updated[i]=candidate
                        record["corrections"].extend(dict(c,role=p["role"]) for c in changes)
                        for c in changes:
                            trace("事实核查",p["role"]+" · "+c["kind"],f"依据 E{c['source']} 修订候选句，交千问复核。")
                trace("审校","复核修订稿","重新核对五节的引用、数字、单位与适用范围。")
                try:
                    reviews=audit(task,updated,selected,model,trace)
                except InvalidOutput:
                    # 仅在同一任务、还有授权轮次时暂存候选稿。未获复核前不写入正式稿。
                    if number<rounds:
                        awaiting_review=updated
                    raise
            parts,judgments,quality=choose_sections(task,cards,parts,judgments,updated,reviews,record)
            for role,reason in record["retained"].items():
                trace("主编",role+" · 保留原文",reason)
            trace("评价",turn+"复评",f"修改前 {record['before']['total']}，候选稿 {record['candidate']['total']}，"
                  f"实际保留 {quality['total']}。"+record["reason"])
        except Unavailable as error:
            record["reason"]="本轮未完成。"+str(error)
            if awaiting_review is not None:
                record["state"]="待补做复核"
                record["reason"]+=" 下一轮沿用改稿分组复核，不再改写或补查。"
        record["calls"]=model.calls-calls
        record["pending"]=list(issues) if awaiting_review is not None else list(revision_queue(task,parts,quality,True))
        record["deferred"]=[r for r in problems(task,parts,quality) if r not in record["pending"]]
        if record["pending"]:
            trace("主编",turn+"后仍需处理","、".join(record["pending"]))
        if not record["accepted"]:
            trace("主编","保留上一版",record["reason"])
            if awaiting_review is None and (record["candidate"] is None or not record["pending"]):
                break
    if not history or not history[-1]["pending"]:
        reason="已无待处理章节"
    elif history[-1]["candidate"] is None:
        reason="本轮未完成，保留已通过的修改"
    else:
        reason="已达到本次授权的退修上限"
    trace("主编","退修结束",f"实际执行 {len(history)} 轮，授权上限 {rounds} 轮。"+reason+"。")
    return parts,judgments,quality,history
