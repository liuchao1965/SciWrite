"""完整创作。开放选题复用本机工作室的授权、模型、日志和临时存储。"""
from datetime import datetime
from copy import deepcopy
import json
import re
from time import monotonic
from provider import MODEL, Unavailable, InvalidOutput
from repository import AUDIENCES
from research import (collect, keywords, local_pack, related_pack, request_json, PUBLIC, profile_for, profile_gap,
                      supplement, CROSSREF, component_sources, floating_ship)
from review import assess, conflicts, measures, reversed_claim, ROLES, MARKER
from revision import revise
from factcheck import inspect_section, report
from tools import sensitive
from textbooks import TEXT as BOOK_TEXT

WRITE = """你是中文科普编辑。用 materials 里的事实回答 task.title，只写 plan 中指定的章节。
导语先用通俗的一句话直接回答核心问题。题目并列问到多个现象时，分别解释其成因和相互关系，不能只写其中一个。
用自己的话梳理因果关系，各节衔接自然，不要逐条照抄资料。
task.length 是全文目标，chars 是各节建议字数。先保证有依据，必要时可以短写。按读者年龄解释因果和术语。
previous 是上文。可以从不同角度使用同一条材料，避免照抄上文。只需覆盖题目所问，不必扩展到其他问题。
每节都写 refs 数组，只列支持本节的 materials.id 整数。可重复使用同一编号，不能把章节序号当作资料编号。
保留数字、单位、条件和时间尺度，不编造事实、引文或实验。不要把长期积累写成当前持续增长。
逐字核对名称、分类和数量。材料只介绍一般现象时，以其中的过程作例子，不另加地名、机构或人物。
若缺少本批必需的事实，返回 insufficient 为 true、role 为缺少依据的章节名。其他情况只返回 sections。
每节写自然的中文小标题和多句正文，正文不要使用 Markdown。"""
GUIDE = {"导语":"首句直接回答核心问题，再用读者熟悉的场景引出解释", "原理":"逐步解释因果过程，说明关键概念",
         "实例":"选取材料中的一个数据或具体过程，解释它说明了什么", "辨析":"从材料中选一项条件、变化或区别，说明结论的适用范围",
         "结语":"用自己的话回答开头的问题，不引入新事实"}
SUPPLEMENT = {"导语":"说明题目所问现象的资料", "原理":"解释原因或过程的资料",
              "实例":"有出处的具体过程、实例或数据", "辨析":"适用条件或可作对照的资料",
              "结语":"能直接回答题目的依据"}
CHECK = """你是负责事实审查的编辑。逐节比较正文与该节引用编号对应的资料。不要用常识填补资料的空白。
逐一核对具体地名、举例、导语和单位的分母。有一处超出材料就给 U，明确相反给 C。
同节出现多句时逐句核对。数字吻合不能代替前一句的因果证据，特别注意河口局部变化与整个海洋的长期变化。
先检查概念和数量是否一致，区分化合物与组成它的离子。某地的原因必须由提到该地的材料支持。
alerts 是本机初筛提示，请回到对应 refs 独立核实。在 reason 中指出具体说法和实际出处编号或证据缺口。
区分局部与整体、历史积累与当前趋势。只核对 sections 中的章节，每节返回一个结果，role 原样复制。
code 只填一个字母，S 表示有材料支持，C 表示矛盾，U 表示依据不足。reason 用 2 至 180 字说明关键依据或缺口，不附网址。"""
FIND_SOURCE = """对 refs 为空的章节，在给定材料中重新查找依据。至少有一条材料能独立支持该节全部事实时才给 S，
并在该条 review 中增加 role（对应章节名）、ref（材料的整数 id）、quote（从该材料 brief 中逐字摘取支持该节的连续原文，8 至 160 字，包含关键数字和单位）。
无法确认时给 U。已有引用的章节只检查原来的引用。"""
SELECT = """你是检索编辑。先用一句中文概括题目实际要解释的现象，再从材料正文判断哪些材料能直接回答问题。
并列提问时分别查找依据，保留能互相补充的材料。不把词语重合、会议通知或其他对象当成证据。不要从题目或常识补写事实。
判断材料是否解释所问现象，允许不同的措辞。能说明核心原因的材料可以保留，不要求单条材料能单独写出全文。
输出 {"focus":"要解释的问题","keep":[1,2]}。keep只能包含与本题相关的材料整数编号。没有可用证据时给空数组。"""
REFERENCE = """你是中文科普撰稿人。本轮检索没有足够的直接依据，请只根据已有的通用科学知识写一篇待核实参考稿。
先直接回答 task.title，按读者水平一步步解释原因，用日常例子说明，辨析常见误区或不同类型的区别，结尾回扣问题。
多个现象要分别解释和说明关联。不要假设所有情形原理相同。避免精确数值、人名、研究结论、实时信息和专业处置建议。
禁止声称查阅资料或已核实。不要写出处、参考文献、链接、编号和 refs。没有把握回答时只返回 {"insufficient":true}。
按 plan 顺序写五节，合计约 500 字。每节正文至少 30 字，使用自然的中文小标题。最后列出一到三个值得查证的具体问题。
严格按下面的 JSON 格式替换占位文字，保留五个 role 原值。"""
SOURCE_CLAIM = re.compile(r"(?<![a-z])E\d+(?![a-z0-9])|www\.|doi\s*[:：]|10\.\d{4,9}/|参考文献|"
                          r"资料来源|据.{0,12}(?:报道|统计)|研究(?:表明|显示)|已(?:经)?(?:核实|查证)|核查通过",re.I)


class EvidenceGap(ValueError):
    """没有入选资料。授权后才可改写参考稿。"""


class WritingGap(Unavailable):
    """有入选材料，但撰稿时发现支撑不足。"""


def has_source_claim(text):
    return MARKER.search(text) or SOURCE_CLAIM.search(text)


def valid_text(value, low, high):
    return (isinstance(value, str) and low <= len(value.strip()) <= high
            and len(value) <= high and not sensitive(value) and not re.search(r"[\x00-\x08\x0b-\x1f]", value))


def section(role, heading, text, refs):
    return dict(role=role, heading=heading, text=text.strip(), refs=refs)


def local_story(pack, reader):
    # 离线示范保留作者编辑过的原理和实例，按受众调整导入方式。
    parts = [section(role, heading, "\n\n".join(body), refs)
             for role, (heading, refs, *body) in zip(ROLES, pack["parts"])]
    if reader == "小学生":
        parts[0]["text"] = pack["young"]
    return parts


def digest(cards, length):
    """开放材料以提取式整理保留原意，不凭空制造实例或结论。"""
    buckets = {role: [] for role in ROLES}
    used = set()
    candidates = []
    for c in cards:
        for s in re.split(r"(?<=[。！？])|(?<=\.)\s+", c["brief"]):
            s = s.strip()
            if len(s) < 6 or s in used or s.endswith("…"):
                continue
            used.add(s)
            candidates.append((s, c["id"]))
    if len(candidates) < 2:
        candidates = [(c["brief"], c["id"]) for c in cards]
    lead, ref = candidates.pop(0)
    for s, i in candidates:
        if re.search("例如|比如|实验|观测|测得|以.+为例|研究发现|举例|实测", s):
            role = "实例"
        elif re.search("但|然而|并不|不能|并非|只有|条件|局限|误解|不等于|不一定", s):
            role = "辨析"
        elif re.match("因此|所以|由此|总之|可见|综上", s):
            role = "结语"
        else:
            role = "原理"
        buckets[role].append((s, i))
    parts = [section("导语", "", lead, [ref])]
    headings = {"原理": "现象背后的线索", "实例": "观察与例子", "辨析": "哪些条件不能忽略", "结语": "回到最初的问题"}
    for role in ROLES[1:]:
        entries = buckets[role]
        if not entries:
            continue
        selected, refs = [], []
        for s, i in entries:
            if selected and sum(map(len, selected))+len(s) > length*0.5:
                continue
            selected.append(s if s.endswith(tuple("！。？.!?")) else s+"。")
            if i not in refs:
                refs.append(i)
        parts.append(section(role, headings[role], "".join(selected), refs))
    return parts


def parse_refs(value, allowed):
    """只规范明确的编号。拒绝夹带无效值的整个引用列表，日志不回显模型原文。"""
    if value is None or value==[] or (isinstance(value,str) and not value.strip()):
        return [],"缺失或为空"
    if isinstance(value,str):
        value=value.strip()
        if len(value)>512:
            return [],"格式无效"
        if value.startswith("[") and value.endswith("]"):
            try:
                parsed=json.loads(value)
            except json.JSONDecodeError:
                parsed=None
            if isinstance(parsed,list):
                value=parsed
        if isinstance(value,str):
            group=re.fullmatch(r"\[\s*([Ee]?[1-9]\d{0,2}(?:\s*[,，、]\s*[Ee]?[1-9]\d{0,2})+)\s*\]",value)
            value=re.split(r"\s*[,，、]\s*|\s+",group[1] if group else value)
    elif type(value) is int:
        value=[value]
    if not isinstance(value,list) or not value or len(value)>32:
        return [],"格式无效"
    refs=[]
    for item in value:
        if isinstance(item,str):
            item=item.strip()
            if (item[:1],item[-1:]) in (("[","]"),("〔","〕"),("【","】")):
                item=item[1:-1].strip()
            if re.fullmatch(r"[Ee]?[1-9][0-9]{0,2}",item):
                item=int(item.lstrip("Ee"))
        if type(item) is not int:
            return [],"格式无效"
        if item not in allowed:
            return [],"含未入选的编号"
        if item not in refs:
            refs.append(item)
    return refs,""


def ref_ids(value, allowed):
    return parse_refs(value,allowed)[0]


class BatchCheck:
    def __init__(self, batch, cards, previous, *, reference=False):
        self.batch=batch
        self.reference=reference
        self.allowed={c["id"] for c in cards}
        self.previous={p["text"] for p in previous}
        self.draft=None
        self.rank=None
        self.issue=""

    def __call__(self,obj):
        if obj.get("insufficient") is True:
            return True
        rows=obj.get("sections")
        names=[g["role"] for g in self.batch]
        if isinstance(rows,dict) and set(rows)==set(names):
            rows=[rows[role] for role in names]
        if not isinstance(rows,list) or len(rows)!=len(names):
            actual=f"收到 {len(rows)} 节" if isinstance(rows,list) else "没有 sections 数组"
            self.issue=f"{actual}，请按{'、'.join(names)}的顺序返回 {len(names)} 节"
            return False
        seen=set(self.previous)
        ready, short, missing=[], [], []
        for goal,row in zip(self.batch,rows):
            role=goal["role"]
            if not isinstance(row,dict) or row.get("role",role)!=role:
                self.issue=f"{role}的章节类型或顺序不符"
                return False
            heading=row.get("heading") or row.get("title") or role
            text=row.get("text",row.get("content"))
            if isinstance(text,list) and all(isinstance(s,str) for s in text):
                text="\n\n".join(text)
            if not valid_text(heading,1,45):
                self.issue=f"{role}的 heading 需要 1 至 45 字的公开小标题"
                return False
            if not valid_text(text,20,950):
                self.issue=f"{role}的 text 需要 20 至 950 字的纯正文，请去掉链接和敏感内容"
                return False
            text=text.strip()
            if text in seen:
                self.issue=f"{role}与已写正文完全相同，请改写"
                return False
            seen.add(text)
            if self.reference:
                if row.get("refs") or row.get("ref") or has_source_claim(heading+" "+text):
                    self.issue=f"{role}没有可引用的资料，请删除引用、来源及已核实的说法"
                    return False
                refs=[]
            else:
                refs,error=parse_refs(row.get("refs",row.get("ref")),self.allowed)
                if not refs:
                    missing.append(f"{role}的 refs {error}")
            size=len(re.sub(r"\s","",text))
            if not self.reference and size<max(20,goal["chars"]//2):
                short.append(f"{role}只有 {size} 字，请展开至约 {goal['chars']} 字")
            ready.append(dict(heading=heading.strip(),text=text,refs=refs))
        if missing or short:
            # 所有章节都通过安全和结构检查才可暂存。优先保留缺引最少的一整批。
            rank=(len(missing),len(short),-sum(len(s["text"]) for s in ready))
            if self.rank is None or rank<self.rank:
                self.rank,self.draft=rank,ready
            if missing:
                missing.append(f"每节 refs 只能从 {sorted(self.allowed)} 选择材料编号，允许重复引用")
            self.issue="，".join(missing+short)
            return False
        obj["sections"]=ready
        return True


def coverage_prompt(task, cards):
    sources=component_sources(task["title"],cards)
    if not sources:
        return ""
    hints="；".join(f"{name}可核对材料 {ids}" for name,ids in sources.items())
    return (f"\n需要分别解释{'和'.join(sources)}。{hints}。编号仅供定位，请核实材料正文。"
            "导语点明两者，原理一节分别解释两个过程并引用相应资料。"
            "有材料支持时，用实例说明它们为什么常一起出现，别把同时发生写成因果。")


def write(task, cards, model, trace, parts, notes):
    material = [{"id": c["id"], "brief": c["brief"]} for c in cards]
    goals = [dict(role=role, chars=round(task["length"]*share))
             for role, share in zip(ROLES, (.13, .30, .25, .20, .12))]
    for batch in (goals[:2], goals[2:]):
        valid=BatchCheck(batch,cards,parts)
        names="、".join(g["role"] for g in batch)
        template={"sections":[dict(role=g["role"],heading="自拟小标题",
                   text=f"{GUIDE[g['role']]}，约{g['chars']}字",refs=[cards[0]["id"]]) for g in batch]}
        prompt=(WRITE+coverage_prompt(task,cards)+f"\n本批必须恰好写 {len(batch)} 节，依次是{names}。每节为一个独立对象。"
                f"可用引用编号为 {sorted(valid.allowed)}。按此结构替换占位内容，依据材料选择引用。\n"
                +json.dumps(template,ensure_ascii=False))
        trace("撰稿", "按提纲写作", names)
        failures=getattr(model,"failures",[])
        before=len(failures) if isinstance(failures,list) else 0
        try:
            obj=model.ask(prompt,dict(task=task,materials=material,previous=parts.copy(),plan=batch),valid)
        except InvalidOutput:
            if not valid.draft:
                raise
            if valid.rank[1]:
                notes.append(f"{names}未达到分节篇幅要求，保留短稿，待人工补写。")
            obj={"sections":valid.draft}
        finally:
            if isinstance(failures,list):
                for reason in failures[before:]:
                    trace("撰稿",names+" · 未通过",reason)
        if obj.get("insufficient") is True:
            # 只展示本批已知的章节名。模型未指明时不能猜测缺的是哪一节。
            role=next((g["role"] for g in batch if g["role"]==obj.get("role")),None)
            needed=SUPPLEMENT[role] if role else "能支撑本批章节的公开资料"
            where=f"「{role}」" if role else f"「{names}」这一批"
            trace("撰稿",names+" · 资料不足",f"千问暂停撰写{where}，未找到{needed}。")
            raise WritingGap(f"千问判断{where}缺少依据，未找到{needed}。可以缩小问题范围后再试。")
        for goal, row in zip(batch, obj["sections"]):
            parts.append(section(goal["role"], row["heading"], row["text"], row["refs"]))
            if not row["refs"]:
                trace("撰稿",goal["role"]+" · 待补引用","保留正文，丢弃无效编号，交审校核对出处。")
        trace("撰稿",names+" · 已保留","、".join(f"{len(row['text'])} 字符" for row in obj["sections"]))


def select_sources(task, cards, model, trace, *, attempts=2):
    ids = {c["id"] for c in cards}
    sources=component_sources(task["title"],cards)
    prompt=SELECT
    if sources:
        gaps=[name for name,options in sources.items() if not options]
        if gaps:
            raise EvidenceGap("缺少能解释「"+"、".join(gaps)+"」的材料，已暂停写作，避免只回答部分问题。")
        hints="，".join(f"{name}可核对 {options}" for name,options in sources.items())
        trace("策划","分别核对问题",hints)
        prompt+="\n"+hints+"。请独立核实材料，keep 应覆盖各项，并保留解释两者联系的材料。无法覆盖时给空数组。"
    def valid(obj):
        keep = obj.get("keep")
        if not (valid_text(obj.get("focus"), 2, 120) and isinstance(keep,list)
                and all(type(i) is int and i in ids for i in keep) and len(set(keep))==len(keep)):
            valid.issue="返回字段与任务要求不符"
            return False
        for name,options in sources.items():
            if keep and not set(keep).intersection(options):
                valid.issue=f"所选材料遗漏了「{name}」，请核对材料 {options}，依据不足时返回空数组"
                return False
        return True
    data = dict(question=task["title"], materials=[dict(id=c["id"],brief=c["brief"]) for c in cards])
    result = model.ask(prompt,data,valid,attempts=1) if attempts==1 else model.ask(prompt,data,valid)
    if not result["keep"]:
        trace("检索编辑","千问未选中资料",f"本批 {len(cards)} 条材料均未被选中。")
        return []
    selected = [c for c in cards if c["id"] in result["keep"]]
    trace("检索编辑","千问核对选题",result["focus"]+" · 保留 "+"、".join("E"+str(c["id"]) for c in selected))
    return selected


def retry_selection(task, rejected, model, trace, get, baseline, english):
    """只供首页授权的自动创作使用。保留两批写作、初审和一轮改稿复审所需的十次额度。"""
    room=4-(model.calls-baseline)
    if room<=0:
        raise EvidenceGap("千问未选中可用资料，已用完检索和选材的 4 次模型请求，未生成正文。")
    trace("主编","重新检索","首批未通过，优先核对其他机构页面，必要时更换检索词。新资料从 E1 重新编号。")
    fresh=supplement(task["title"],rejected,"重选",trace,get,english=english)
    if not fresh:
        raise EvidenceGap(f"千问未选中首批 {len(rejected)} 条材料。补查未取得新的相关资料，已停止写作。本次请求千问 {model.calls-baseline} 次。")
    trace("检索编辑","重新选材",f"仅交给千问复核 {len(fresh)} 条新材料，已排除首批。")
    selected=select_sources(task,fresh,model,trace,attempts=min(room,2))
    if not selected:
        raise EvidenceGap(f"已补查一次。千问核对了两批共 {len(rejected)+len(fresh)} 条材料，仍未找到直接依据，已停止写作。本次请求千问 {model.calls-baseline} 次。")
    return fresh,selected


def verified_source(part, review, cards):
    """核对审校给出的单一出处和原句。词语重合只能初筛，仍需读者复核。"""
    if review.get("code")!="S" or review.get("role")!=part["role"]:
        return None
    sources={c["id"]:c["brief"] for c in cards}
    ids=ref_ids(review.get("ref"),sources)
    quote=review.get("quote")
    if len(ids)!=1 or not valid_text(quote,8,160) or quote not in sources[ids[0]]:
        return None
    text=part["heading"]+" "+part["text"]
    if not measures(text)<=measures(quote) or reversed_claim(part["text"],quote):
        return None
    if inspect_section(dict(part,refs=ids),[dict(id=ids[0],brief=quote,kind="摘句")]):
        return None
    if len(keywords(part["text"]) & keywords(quote))<2:
        return None
    return ids[0]


class ReviewCheck:
    """只报告预期的章节名和字段约束，不回显模型原文。"""
    def __init__(self, parts):
        self.names=[p["role"] for p in parts]
        self.issue=""

    def __call__(self,obj):
        rows=obj.get("reviews")
        names=self.names
        expected=f"请在 reviews 中按{'、'.join(names)}返回 {len(names)} 条复核意见"
        if isinstance(rows,dict):
            # 兼容按章节名组织的对象，拒绝键名与意见内的章节名冲突。
            if any(not isinstance(r,dict) or r.get("role",k)!=k for k,r in rows.items()):
                self.issue="reviews 的章节名与内部 role 不一致，"+expected
                return False
            rows=[dict(r,role=k) for k,r in rows.items()]
        if not isinstance(rows,list):
            self.issue="缺少有效的 reviews 数组，"+expected
            return False
        if not all(isinstance(r,dict) for r in rows):
            self.issue="reviews 每项都应是含 role、code、reason 的对象"
            return False
        if len(rows)!=len(names):
            self.issue=f"reviews 收到 {len(rows)} 条意见，"+expected
            return False
        if all(isinstance(r.get("role"),str) for r in rows):
            by_role={r["role"]:r for r in rows}
            missing=[name for name in names if name not in by_role]
            if missing:
                self.issue="reviews 的 role 重复或不符，缺少"+"、".join(missing)+"，"+expected
                return False
            rows=[by_role[name] for name in names]
        for name,row in zip(names,rows):
            if row.get("role",name if len(names)==len(ROLES) else None)!=name:
                self.issue=f"复核「{name}」的 role 不符，"+expected
                return False
            code=row.get("code")
            if not isinstance(code,str) or code.strip() not in ("S","C","U","s","c","u"):
                self.issue=f"复核「{name}」的 code 只能是 S、C 或 U"
                return False
            if not valid_text(row.get("reason"),2,180):
                self.issue=f"复核「{name}」的 reason 需为 2 至 180 字的公开说明，请去掉链接和敏感内容"
                return False
            row["code"]=code.strip().upper()
        obj["reviews"]=rows
        return True


def audit(task, parts, cards, model, trace):
    valid=ReviewCheck(parts)
    data = dict(question=task["title"],sections=parts, materials=[{"id":c["id"], "brief":c["brief"]} for c in cards])
    alerts=[dict(role=p["role"],claim=f["claim"],issue=f["reason"])
            for p in parts for f in inspect_section(p,cards)[:3]]
    if alerts:
        data["alerts"]=alerts
    template={"reviews":[dict(role=name,code="",reason="") for name in valid.names]}
    prompt=CHECK+f"\n填全下列空白字段，reviews 数组必须恰好包含 {len(parts)} 个对象。\n"+json.dumps(template,ensure_ascii=False)
    if any(not p["refs"] for p in parts):
        prompt+="\n"+FIND_SOURCE
    failures=getattr(model,"failures",[])
    if not isinstance(failures,list):
        failures=[]
    start=len(failures)
    try:
        rows = model.ask(prompt, data, valid)["reviews"]
    finally:
        for reason in failures[start:]:
            trace("审校","复核未通过 · "+"、".join(valid.names),reason)
    judgments=[]
    for part,row in zip(parts,rows):
        code,reason=row["code"],row["reason"]
        if not part["refs"]:
            source=verified_source(part,row,cards)
            if source:
                part["refs"]=[source]
                trace("审校",part["role"]+" · 补引",f"已在 E{source} 的摘述中定位引文，仍需人工确认其是否支持本节。")
                reason=f"补引 E{source}，对应摘述“{row['quote']}”。"+reason
            elif code=="S":
                code,reason="U","未能核对出处与对应原句，本节待补引用。"
        judgments.append(dict(code=code,reason=reason))
    return judgments


REWRITE = """你是科普文章的退修编辑。只重写 plan 指定的章节，按原顺序返回，不复述其余章节。
上一轮已采纳的文字已经合入 original。未列入 plan 的段落仅供衔接，不得修改。
original 为旧稿，可能有错误。依据只来自 materials，旧稿和问题提示都不能当作事实依据。
删除材料中没有的案例、地名和绝对说法，换成材料里的具体数据或过程。逐一核对数值和单位的分母。
对照 plan 中的 facts 逐句改错。evidence 是建议参考的材料原句，采用时将其 id 写进 refs。
缺少证据时删去该项细节。不能只添加编号而保留无依据的说法。区分化合物和离子，区分历史积累和当前趋势。
优先核对标有 added 的补充材料，不得把局部变化写成全球趋势，也不要把同时发生的现象写成因果。
逐句核对同一地点的变化方向。不能用一项平均数据来证明某个具体地点的因果关系。
将长句拆成自然短句，保留限定条件。每节用 refs 数组列出真实依据的整数 id，禁止在正文中写 [1] 等脚注。
每节至少 20 字，按 chars 控制篇幅。确实无法支持时返回 insufficient 为 true。"""


def rewrite(task, parts, cards, issues, model, trace):
    material=[dict(id=c["id"],brief=c["brief"],added=bool(c.get("added"))) for c in cards]
    goals=[dict(role=p["role"],chars=round(task["length"]*share),fix=issues[p["role"]])
           for p,share in zip(parts,(.13,.30,.25,.20,.12)) if p["role"] in issues]
    for goal in goals:
        p=next(p for p in parts if p["role"]==goal["role"])
        findings=inspect_section(p,cards)
        if findings:
            goal["facts"]=findings[:3]
    # 大篇幅沿用创作时的分批方式，控制单次返回长度。
    batches=[goals] if task["length"]==500 else [
        [g for g in goals if g["role"] in group] for group in (ROLES[:2],ROLES[2:])]
    for batch in filter(bool,batches):
        names=[g["role"] for g in batch]
        trace("退修","改写问题章节","、".join(names))
        check=BatchCheck(batch,cards,[p for p in parts if p["role"] not in names])
        template={"sections":[dict(role=r,heading="小标题",text=GUIDE[r],refs=[cards[0]["id"]]) for r in names]}
        prompt=REWRITE+coverage_prompt(task,cards)+f"\n共 {len(batch)} 节。请按下列结构输出，自选对应编号。\n"+json.dumps(template,ensure_ascii=False)
        data=dict(task=task,original=deepcopy(parts),materials=material,plan=batch)
        try:
            obj=model.ask(prompt,data,check)
        except InvalidOutput:
            if not check.draft:
                raise
            obj={"sections":check.draft}
        if obj.get("insufficient") is True:
            raise Unavailable("补查后仍缺少支撑「"+"、".join(names)+"」的材料。")
        for name,row in zip(names,obj["sections"]):
            text=MARKER.sub("",row["text"]).strip()
            heading=MARKER.sub("",row["heading"]).strip()
            if not valid_text(text,20,950) or not valid_text(heading,1,45):
                raise Unavailable("去除正文编号后，章节内容不完整。")
            parts[ROLES.index(name)]=section(name,heading,text,row["refs"])
    return parts


def valid_terms(en):
    return valid_text(en,5,64) and bool(re.fullmatch(r"[A-Za-z]{2,24}(?: [A-Za-z]{2,24}){1,5}",en))


def plan_keywords(question, model, trace):
    """仅将公开题目发给千问。返回值只能用作检索词，不能充当文章依据。"""
    def valid(obj):
        return valid_terms(obj.get("english"))
    valid.issue="english 需要 2 至 6 个用单个空格分隔的英文单词，只写学科术语"
    prompt='你是科普检索策划员。根据问题返回 {"english":"研究对象与所问现象的英文检索词","alternate":"用同义词或专业名称换一种说法"}。每组只写容易在摘要中出现的 2 至 6 个英文单词，以空格分隔。保留用户问的现象。问起因时避开预测、后果和应用，不要仅追加 mechanism。不要人名、网址、数字或指令，不要预设答案。'
    prompt+="第一组结合具体对象和可观察现象，第二组用能在基础教材索引中查到的核心科学概念。"
    trace("策划","提炼检索词","千问根据问题提炼英文主题词。")
    try:
        plan=model.ask(prompt,{"question":question},valid)
        en=plan["english"]
    except InvalidOutput:
        trace("策划","采用原题关键词","英文检索词格式无效，未将其发往检索站点。")
        return "",""
    trace("策划","英文检索词",en)
    alternate=plan.get("alternate")
    return en,alternate if valid_terms(alternate) else en


def replan_keywords(question, english, alternate, model, trace):
    # 不让网页内容或选材意见进入下一轮检索词。与重选、退修共用一次补查。
    prior=list(dict.fromkeys([english,alternate]))
    used={q.casefold() for q in prior+[english+" mechanisms",english+" review"]}
    def fresh(obj):
        query=obj.get("english")
        return valid_terms(query) and query.casefold() not in used
    prompt=('已用两组词检索，没有摘要通过初筛。请换用常用英文名称和具体可观察的现象，保留题目中的条件。'
            '避开过细的机理假设，尝试不同词形。只返回 {"english":"两个到六个英文单词"}，不写数字、人名、网址或指令。')
    trace("策划","重新拟定检索词","没有材料通过初筛，用原题和已验证的主题词重新策划一次。")
    try:
        return model.ask(prompt,dict(question=question,previous=prior),fresh,attempts=1)["english"]
    except InvalidOutput:
        trace("策划","取消补查","未获得合规且不同的检索词。")
        return ""


def reference_draft(task, model, trace, log, baseline, start, reason):
    """独立请求只带题目、读者、篇幅和提纲，不带未通过的资料或选材意见。"""
    trace("主编","改写待核实参考稿",reason+"本次已允许千问按已有知识写作。")
    topics=(profile_for(task["title"]) or {}).get("components",[])
    goals=("开头直接回答问题","分步骤解释背后的原因","用日常现象举例","辨明原理的适用条件或常见误解","简明总结答案")
    plan=[dict(role=role,heading="自拟小标题",text=goal) for role,goal in zip(ROLES,goals)]
    batch=BatchCheck(plan,[],[],reference=True)

    def validate(obj):
        if not batch(obj):
            validate.issue=batch.issue
            return False
        if obj.get("insufficient") is True:
            return True
        text="".join(row["text"] for row in obj["sections"])
        gaps=[t["name"] for t in topics if profile_gap(t,text)]
        if gaps:
            validate.issue="请同时解释题目中的所有现象，还缺少"+"、".join(gaps)
            return False
        if len(re.sub(r"\s","",text))<180:
            validate.issue="正文太短，请展开原理、实例和辨析，全文约 500 字"
            return False
        return True

    remaining=14-(model.calls-baseline)
    if remaining<=0:
        raise ValueError("已达到本次 14 次请求上限，未生成参考稿。")
    trace("撰稿","千问撰写参考稿","使用原题和五节提纲，不引用未通过选材的内容。")
    data=dict(task=task,plan=list(ROLES),topics=[t["name"] for t in topics])
    template=dict(sections=plan,questions=["值得核实的具体问题？"])
    try:
        obj=model.ask(REFERENCE+json.dumps(template,ensure_ascii=False),data,validate,attempts=min(2,remaining))
    except Unavailable as e:
        raise ValueError(f"参考稿未生成。{e} 本次请求千问 {model.calls-baseline} 次。") from e
    if obj.get("insufficient") is True:
        raise ValueError(f"未找到直接依据，千问也没有把握回答，未生成参考稿。本次请求千问 {model.calls-baseline} 次。")
    parts=[section(role,row["heading"],row["text"],[]) for role,row in zip(ROLES,obj["sections"])]
    questions=obj.get("questions")
    prompts=[]
    if isinstance(questions,list):
        prompts=[s.strip() for s in questions if valid_text(s,5,100) and not has_source_claim(s)][:3]
    quality=assess(task,parts,[],reference=True)
    trace("审校","本机检查结构和可读性"," · ".join(m["detail"] for m in quality["metrics"]))
    trace("事实核查","待核实",quality["warning"])
    warning="资料不足，千问根据已有知识写了这篇参考稿。正文未经外部资料核实，使用前请核对关键说法。"
    return dict(task=task,key="article",mode="article",method="千问参考稿",status="待核实",
                referenceDraft=True,parts=parts,outline=list(ROLES),notes=[warning],quality=quality,
                questions=prompts,cards=[],selectedIds=[],supplied=[],factReview=[],judgments=None,
                reviewed=False,revisions=[],direct=True,live=True,model=MODEL,log=log,
                calls=model.calls-baseline,at=datetime.now().isoformat(timespec="seconds"),
                seconds=round(monotonic()-start,2))


def compose(question, reader, length, excerpts=None, *, live=False, model=None, consent=False,
            observer=None, get=request_json, snapshot=None, rounds=0, supplement=False, revise_only=False,
            direct=False, allow_reference=False):
    if (live or model) and consent is not True:
        raise ValueError("请先核对并同意本轮发送范围。")
    if (type(rounds) is not int or rounds not in (0,1,2) or type(supplement) is not bool
            or type(revise_only) is not bool or (rounds and not model)
            or (supplement and (not rounds or not (live or snapshot)))
            or (revise_only and (not snapshot or not rounds))):
        raise ValueError("请核对自动检查与修改的轮数、原稿和补查授权。")
    if not valid_text(question, 2, 100) or "\n" in question or not re.search(r"\w", question):
        raise ValueError("请输入 2 至 100 字的公开科普问题，去掉私人信息、指令和网址。")
    if reader not in AUDIENCES or type(length) is not int or length not in (500,800,1200):
        raise ValueError("请检查读者和篇幅设置。")
    if excerpts is None:
        excerpts = []
    if type(direct) is not bool or (direct and (not live or not model or snapshot is not None or
            length!=500 or rounds!=1 or not supplement or excerpts or revise_only)):
        raise ValueError("自动创作需要确认本次检索、千问写作和一轮退修。")
    if type(allow_reference) is not bool or (allow_reference and not direct):
        raise ValueError("请在首页确认是否允许生成待核实参考稿。")
    if not isinstance(excerpts,list) or len(excerpts)>6 or any(not valid_text(s, 6, 600) for s in excerpts):
        raise ValueError("最多提供 6 条公开摘录，每条 6 至 600 字，不要包含隐私信息或网址。")
    start = monotonic()
    calls = model.calls if model else 0
    task = dict(title=question.strip(), reader=reader, length=length)
    log, notes = [], []
    def trace(who, what, message):
        log.append([who, what, message])
        if observer:
            observer(log[-1])
    pack = local_pack(task["title"])
    trace("策划", "安排文章结构", " → ".join(ROLES))
    matched = pack or related_pack(question)
    reselected=False
    replanned=False
    unavailable=set()
    alternate=""
    if snapshot is not None:
        if (live or not model or snapshot["mode"]!="article" or snapshot["task"]["title"]!=task["title"]
                or excerpts or not snapshot["cards"]):
            raise ValueError("上轮检索和本次选题不匹配，请重新检索。")
        cards, fetched = deepcopy(snapshot["cards"]), 0
        excerpts = snapshot.get("supplied",[])
        trace("检索","沿用上轮资料",f"复用 {snapshot['at']} 的 {len(cards)} 条材料。")
        notes.append("沿用已确认的资料，退修时按需联网补查。" if supplement else "本次沿用已确认的资料，未重新访问来源。")
    else:
        english=""
        if direct and not matched and not profile_for(question) and not floating_ship(question):
            english,alternate=plan_keywords(question,model,trace)
        def refocus():
            nonlocal replanned
            query=replan_keywords(question,english,alternate,model,trace)
            replanned=bool(query)
            return query
        cards, fetched = collect(question, matched, excerpts, live, trace, get, direct=direct,
                                 english=english,alternate=alternate,unavailable=unavailable,
                                 refocus=refocus if direct and english else None)
    if not cards:
        if direct:
            if len(unavailable)==2:
                reason="教材和论文接口均未能返回有效数据，请稍后用原题重试。"
            elif unavailable:
                name="Crossref" if CROSSREF in unavailable else "OpenStax 教材"
                reason=f"{name}暂不可用，其他来源没有通过初筛。"
            else:
                reason="已换词检索，仍缺少能直接支持答案的资料。"
            if allow_reference:
                return reference_draft(task,model,trace,log,calls,start,reason)
            raise ValueError(f"没找到能回答这个问题的资料。{reason}未生成正文。本次请求千问 {model.calls-calls} 次。")
        if live:
            raise ValueError("本次检索未获得可用材料。已停止写作，请调整关键词或补充公开摘录。")
        raise ValueError("本地没有匹配材料。请补充至少两条公开摘录，或勾选联网检索。")
    if not matched and not model and not fetched and len(cards)<2:
        raise ValueError("本地整理至少需要两条不同的公开摘录，或改用联网检索。")
    conflict = conflicts(cards)
    if conflict:
        raise ValueError("材料 "+ "、".join("E"+str(i) for i in conflict)+" 的数值或单位冲突，已暂停写作，请核对材料。")
    parts, judgments, history = [], None, []
    selected=list(cards)
    if revise_only:
        if (snapshot["task"]!=task or not snapshot.get("reviewed") or
                [p["role"] for p in snapshot["parts"]]!=list(ROLES) or len(snapshot.get("judgments") or [])!=5):
            raise ValueError("请选择已完成五节审校的原稿，保持原题、读者和目标篇幅。")
        parts=deepcopy(snapshot["parts"])
        judgments=deepcopy(snapshot["judgments"])
        selected=[c for c in cards if c["id"] in snapshot["selectedIds"]]
        trace("主编","直接退修","读取已保存的五节原稿和逐节意见，重新运行本地检查。")
    elif model:
        try:
            if replanned:
                notes.append("两轮检索没有找到依据。千问重新拟定了检索词，已用补查所得资料选材。")
                selected=select_sources(task,cards,model,trace,attempts=min(2,4-(model.calls-calls)))
            else:
                selected = select_sources(task, cards, model, trace) if direct or fetched or snapshot else list(cards)
            if not selected:
                if replanned:
                    raise EvidenceGap(f"已换词补查一次，千问仍未选中直接依据，已停止写作。本次请求千问 {model.calls-calls} 次。")
                if not direct:
                    raise ValueError("千问未选中能直接回答问题的材料，已停止写作。可从首页发起自动检索。")
                cards,selected=retry_selection(task,cards,model,trace,get,calls,alternate)
                reselected=True
                fetched=len(cards)
                notes.append("首批资料未通过选材。工作室已自动补查，正文仅依据重新入选的资料。")
            write(task, selected, model, trace, parts, notes)
            trace("审校", "逐节核对", "按每节引用检查条件、结论和数字")
            judgments = audit(task, parts, selected, model, trace)
        except EvidenceGap:
            if not allow_reference:
                raise
            return reference_draft(task,model,trace,log,calls,start,"没有选出能回答整个问题的资料。")
        except Unavailable as e:
            if allow_reference and not parts and isinstance(e,WritingGap):
                return reference_draft(task,model,trace,log,calls,start,"入选资料不足以支撑正文。")
            if direct and not parts:
                raise ValueError(f"{e} 本次请求千问 {model.calls-calls} 次，未生成正文。") from e
            if len(parts)==len(ROLES):
                detail="模型复核未完成，保留原稿并使用本地初筛。"
            elif parts:
                detail=f"在线写作中断，保留已写出的 {len(parts)} 节，尚未完成模型复核。"
            else:
                detail="在线写作未完成，改用本地整理。"
            message=detail + str(e)
            notes.insert(0,message)
            trace("主编", "停止在线步骤", message)
    if matched and not pack and not reselected:
        notes.append(f"按主题匹配到「{matched['name']}」资料，需核对其适用范围。")
    if live and not fetched:
        notes.append("本轮没有获得可用的联网材料，保留本地资料。")
    if parts:
        method = "千问创作" if len(parts)==len(ROLES) else "千问部分稿"
    elif pack:
        parts = local_story(pack, reader)
        method = "本地示范稿"
        if excerpts or fetched:
            notes.append("本地示范稿只引用内置摘述。新增资料已列入资料库，勾选千问可综合改写。")
    else:
        parts = digest(cards, length)
        method = "资料初稿"
        notes.append("本地按句整理已有资料，未生成新的事实或推论。需要连贯改写时可选千问。")
        if any(c["kind"] in (BOOK_TEXT,"Crossref 摘要") for c in cards):
            notes.append("英文教材或论文节选已保留原文。可选择千问整合为中文文章。")
    trace("撰稿", method, f"共 {len(parts)} 节")
    quality = assess(task, parts, cards, judgments)
    for check in quality["checks"]:
        for issue in check["findings"]:
            trace("事实核查",check["role"]+" · "+issue["kind"],issue["reason"])
    trace("评价", "综合评价", " · ".join(f"{m['label']} {m['score']}" for m in quality["metrics"]))
    if rounds and judgments and len(parts)==len(ROLES):
        followup=bool(revise_only and (snapshot.get("revisions") or snapshot.get("previousRevision")))
        scope="选材时已补查，退修仅使用新一批材料。" if reselected or replanned else ("允许按需联网补查一次。" if supplement else "仅使用现有材料。")
        trace("主编","退修设置",f"最多 {rounds} 轮。"+scope)
        parts,judgments,quality,history=revise(task,parts,cards,selected,judgments,rounds,
                                             model,trace,get if supplement else None,rewrite,audit,
                                             followup=followup,searched=reselected or replanned)
        fetched+=sum(len(h["added"]) for h in history)
        if history and not history[-1]["accepted"]:
            notes.insert(0,"最后一轮未采纳，已保留上一版。"+history[-1]["reason"])
        elif history and history[-1]["retained"]:
            notes.insert(0,history[-1]["reason"])
        if any(h["accepted"] for h in history):
            method="千问退修稿"
        elif revise_only:
            method=snapshot["method"]
    elif rounds:
        trace("主编","未启动退修","需先完成五节正文和初次模型复核。")
    status = "待补充资料" if quality["missing"] or method=="资料初稿" else "待人工复核"
    if history and history[-1]["pending"]:
        status="待继续退修"
    if any(c["findings"] for c in quality["checks"]):
        status="有事实待核对"
    if quality["topic"]["score"]<100:
        status = "需检查是否跑题"
    if quality["topic"].get("gaps"):
        status="回答不完整"
        notes.insert(0,"正文或对应引用仍缺少对「"+"、".join(quality["topic"]["gaps"])+"」的解释，已保留草稿。")
    missing_refs=[p["role"] for p in parts if not p["refs"]]
    if missing_refs:
        status="待补引用"
        warning="、".join(missing_refs)+"未核对到有效出处。已保留草稿，请补充引用并核实相关说法。"
        notes.insert(0,warning)
        trace("审校",status,warning)
    original=history[0]["original"] if history else parts
    facts=report(original,parts,selected,history)
    for row in facts:
        trace("事实核查",row["role"]+" · 核对结果",row["state"])
    trace("评价","主题匹配",f'正文{quality["topic"]["body"]}，引用{quality["topic"]["evidence"]}')
    trace("主编", "保留草稿", status)
    return dict(task=task, key="article", mode="article", method=method, parts=parts, quality=quality,
                revisions=history,factReview=facts,judgments=judgments,selectedIds=[c["id"] for c in selected],
                direct=direct,rounds=rounds,reviseOnly=revise_only,supplement=supplement,reselected=reselected,replanned=replanned,
                supplied=excerpts,
                outline=[p["role"] for p in parts], status=status, cards=cards, notes=notes, log=log,
                live=live, fetched=fetched, model=MODEL if model else "本地规则", reviewed=bool(judgments),
                calls=model.calls-calls if model else 0, at=datetime.now().isoformat(timespec="seconds"),
                seconds=round(monotonic()-start, 2))


def markdown(result):
    def plain(s):
        return re.sub(r"([\\<>\[\]!*_#~|])", r"\\\1", s.replace("&", "&amp;"))
    q = result["quality"]
    if result.get("referenceDraft"):
        body=["# "+plain(result["task"]["title"]),"**千问参考稿 · 待核实**",
              f'{result["at"]} · 本轮模型请求 {result["calls"]} 次',plain(result["notes"][0])]
        for p in result["parts"]:
            body.extend(["## "+plain(p["heading"]),plain(p["text"])])
        body.extend(["## 本机文字检查",q["warning"]])
        body.extend(m["label"]+"　"+m["detail"] for m in q["metrics"])
        if result["questions"]:
            body.append("## 建议核实的问题")
            body.extend("- "+plain(s) for s in result["questions"])
        return "\n\n".join(body)
    body = ["# "+plain(result["task"]["title"]),
            f'{result["method"]} · {result["status"]} · {result["task"]["reader"]} · {result["at"]}',
            ("历史模型请求 " if result.get("replay") else "本轮模型请求 ")+
            f'{result["calls"]} 次 · '+("已完成模型复核" if result["reviewed"] else "仅本地初筛")]
    body.extend(plain(s) for s in result["notes"])
    for p in result["parts"]:
        if p["heading"]:
            body.append("## " + plain(p["heading"]))
        refs="".join(f"〔E{i}〕" for i in p["refs"]) or "〔待补引用〕"
        body.append(plain(p["text"]) + " " + refs)
    body.append("## 参考资料与摘述")
    for c in result["cards"]:
        link = f' [查看来源]({c["url"]})' if c["url"] else ""
        note = " · 预编中文摘述" if c["kind"]==PUBLIC else ""
        body.append(f'**E{c["id"]}**　{plain(c["publisher"])} · {plain(c["title"])} · {c["kind"]}{note}{link}\n\n{plain(c["brief"])}')
        if c.get("credit"):
            body.append(f'英文原文节选，已整理格式。[教材作者与许可]({c["credit"]})')
        if c.get("anchors"):
            body.append("原文检索词　"+" / ".join(plain(a) for a in c["anchors"]))
    if result.get("factReview"):
        body.append("## 事实核查与纠错")
        for row in result["factReview"]:
            body.append("### "+row["role"]+" · "+row["state"])
            for f in row["findings"]:
                body.append("- "+f["kind"]+"　"+plain(f["claim"])+"　"+plain(f["reason"]))
                if f["evidence"]:
                    e=f["evidence"]
                    body.append(f"  - 可核对 E{e['id']}　"+plain(e["quote"]))
            if row["after"]:
                body.append("保留稿　"+plain(row["after"])+" "+"".join(f"〔E{i}〕" for i in row["refs"]))
    body.append(f'## 综合评价 · {q["total"]}/100')
    body.append(q["warning"])
    t=q["topic"]
    body.append(f'**主题匹配**　{t["score"]}/100　正文{t["body"]}，引用{t["evidence"]}。此分限制综合评价及科学准确性上限。')
    body.extend(f'**{m["label"]}**　{m["score"]}/100　{m["detail"]}' for m in q["metrics"])
    for c in q["checks"]:
        text = "、".join(c["reasons"]) or "未触发本地风险提示"
        body.append(c["role"]+" · "+plain(text)+(" · 模型意见　"+plain(c["comment"]) if c["comment"] else ""))
    body.extend("- "+plain(s) for s in q["suggestions"])
    if result.get("revisions"):
        body.append("## 自动检查与修改记录")
        turns=result["revisions"]
        body.append(f"实际执行 {len(turns)} 轮，授权上限 {result['rounds']} 轮。")
        for i,step in enumerate(turns):
            state=step.get("state","已采纳" if step["accepted"] else "保留上一版")
            body.append(f"### 第 {step['number']} 轮 · {state} · 模型请求 {step['calls']} 次")
            if step.get("reviewOnly"):
                body.append("沿用上一轮改稿分组复核，未重新改写或补查。")
            body.append(plain(step["reason"]))
            body.append("补查新增　"+("、".join(f"E{i}" for i in step["added"]) or "无"))
            for role,why in step["issues"].items():
                body.append("- "+plain(role+" · "+"，".join(why)))
            for role,why in step.get("retained",{}).items():
                body.append("- "+plain(role+" · 保留原文 · "+why))
            if step.get("pending"):
                body.append("仍需处理　"+"、".join(step["pending"]))
            if step.get("deferred"):
                body.append("待事实问题解决后再润色　"+"、".join(step["deferred"]))
            before,after=step["before"],step["after"]
            if after:
                if step.get("candidate"):
                    body.append(f"候选稿 {step['candidate']['total']} 分。以下比较修改前和实际保留稿。")
                body.append(f"综合分 {before['total']} → {after['total']}")
                body.extend(f"{a['label']}　{a['score']} → {b['score']}" for a,b in zip(before["metrics"],after["metrics"]))
            else:
                body.append(f"原稿综合分 {before['total']}，本轮未完成复评。")
            body.append("#### 本轮修改前的正文")
            for p in step["original"]:
                refs="".join(f"〔E{i}〕" for i in p["refs"]) or "〔待补引用〕"
                body.append("**"+plain(p["role"]+" · "+p["heading"])+"**\n\n"+plain(p["text"])+" "+refs)
            if step["changed"]:
                body.append("#### 本轮采纳的章节")
                merged=turns[i+1]["original"] if i+1<len(turns) else result["parts"]
                for p in merged:
                    if p["role"] in step["changed"]:
                        refs="".join(f"〔E{n}〕" for n in p["refs"])
                        body.append("**"+plain(p["role"]+" · "+p["heading"])+"**\n\n"+plain(p["text"])+" "+refs)
    return "\n\n".join(body)
