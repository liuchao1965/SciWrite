"""对正文和实际引用做可复算的检查。数字是编辑指标，不是事实正确率。"""
import re
from research import keywords, normalize, answer_fit, local_pack, related_pack, component_sources, profile_for, profile_gap
from factcheck import inspect_section, check_trend
from textbooks import TEXT as BOOK_TEXT

ROLES = ("导语", "原理", "实例", "辨析", "结语")
LIMITS = {"小学生": 24, "高中生": 35, "普通读者": 38, "大学生": 45}
MEASURE = re.compile(r"\d+(?:\.\d+)?(?:\s*(?:%|％|℃|°C|千米|公里|米|小时|分钟|秒|个?地球日|个?火星太阳日|天|千克|毫升|毫克|克|升|倍|kg|mg|mL|g|L)(?:\s*[/／]\s*(?:千克|公斤|毫升|升|kg|mL|L|秒|小时))?)?")
MARKER = re.compile(r"(?:\[\s*[Ee]?\d+(?:\s*[,，、]\s*[Ee]?\d+)*\s*\]|〔[Ee]?\d+〕|【[Ee]?\d+】)")
PER = re.compile(r"每(?:一|1)?(千克|公斤|升|毫升)[^。！？；，\d]{0,14}(\d+(?:\.\d+)?)\s*(毫克|克)")
WARNING = "科学准确性只检查引用、数值和材料一致性。资料本身及因果关系仍需人工核实，分数不代表事实正确率。"


def measures(text):
    text=MARKER.sub("",text)
    result={re.sub(r"\s","",m).replace("％","%").replace("个","").replace("／","/").replace("公斤","千克")
            for m in MEASURE.findall(text)}
    for unit,n,mass in PER.findall(text):
        result.add(n+mass+"/"+unit.replace("公斤","千克"))
        result.discard("1"+unit)
    return result


def conflicts(cards):
    """同一表述只改动数值或单位时，不让模型替用户选择结论。"""
    groups = {}
    bad = set()
    for c in cards:
        brief = c["brief"]
        values = MEASURE.findall(brief)
        if not values:
            continue
        key = normalize(MEASURE.sub("#", brief))
        prev = groups.setdefault(key, (c["id"], values))
        if values != prev[1]:
            bad.update((prev[0], c["id"]))
    return sorted(bad)


def reversed_claim(content, basis):
    """限定在同一短句只改变否定词的情况，避免把任意改写都当成矛盾。"""
    def clauses(text):
        return [normalize(s) for s in re.split(r"[，。！？；\n]", text) if len(s.strip())>=5]
    negation = re.compile("并非|并不|没有|不会|不能|不是|不|未")
    for claim in clauses(content):
        for fact in clauses(basis):
            if (claim != fact and negation.sub("",claim)==negation.sub("",fact)
                    and bool(negation.search(claim))!=bool(negation.search(fact))):
                return True
    return False


def sentences_of(text):
    clean=MARKER.sub("",text)
    return [s.strip() for s in re.split(r"[。！？!?\n]|(?<!\d)\.(?!\d)",clean) if s.strip()]


def opposite_effect(text, basis):
    """仅提示同一对象的明确反向变化，不对不同地区或不同指标做方向推断。"""
    def claims(passage):
        for sentence in re.split(r"[。！？；\n]",passage):
            if re.search(r"并不|不会|不一定|未必|不等于|不能|并非|没有|无法",sentence):
                continue
            sentence=re.sub(r"^(?:例如|比如|以|在|如)[，, ]*","",sentence.strip())
            subject=re.match(r"[\u3400-\u9fff]{2,7}?(?:河|江|湖|海|洋|湾|流域|水库|地区)",sentence)
            if not subject:
                continue
            for metric,higher,lower in (
                ("盐度",r"更咸|变咸|盐度(?:会)?(?:升高|上升|增加)|提高.{0,6}盐度",
                        r"变淡|盐度(?:会)?(?:降低|下降|减少)|降低.{0,6}盐度"),
                ("温度",r"升温|温度(?:升高|上升)",r"降温|温度(?:降低|下降)")):
                up,down=bool(re.search(higher,sentence)),bool(re.search(lower,sentence))
                if up!=down:
                    yield (subject[0],metric),up
    evidence={}
    for key,up in claims(basis):
        evidence.setdefault(key,set()).add(up)
    for key,up in claims(text):
        if evidence.get(key)=={not up}:
            return key[0]+"的"+key[1]+"变化方向与所引材料不一致，请核对地点、时间和原因"
    return ""


def assess(task, parts, cards, judgments=None, *, reference=False):
    text = "".join(p["text"] for p in parts)
    size = len(re.sub(r"\s", "", text))
    sentences = [s for p in parts for s in sentences_of(p["text"])]
    limit = LIMITS[task["reader"]]
    long = [s for s in sentences if len(s) > limit]
    repeated = len(sentences) - len(set(sentences))
    n = max(1, len(sentences))
    readable = max(0, round(100*(1-(len(long)+repeated)/n)))
    counts = {p["role"] for p in parts if p["role"] in ROLES and len(p["text"].strip()) >= 20}
    missing = [r for r in ROLES if r not in counts]
    ratio = size/task["length"]
    coverage = min(1, ratio/.85, 1.25/max(.01, ratio))
    structure = round(14*len(counts) + 30*coverage)
    metrics = [
        dict(label="完整性", score=structure,
             detail=f"结构 {len(counts)}/5 项 · 正文 {size} 字符，目标约 {task['length']} 字"),
        dict(label="可读性", score=readable,
             detail=f"{len(sentences)} 句中 {len(long)} 句超过 {limit} 字，重复 {repeated} 句")]
    if reference:
        # 没有证据时只做文本检查，不产生科学准确性分和综合分。
        return dict(size=size,metrics=metrics,needs_review=True,
                    warning="缺少可核对的出处，科学准确性和综合评价暂不评分。")
    sources = {c["id"]: c for c in cards}
    used, checks, bilingual = set(), [], []
    for i, p in enumerate(parts):
        refs = [sources[j] for j in p["refs"] if j in sources]
        used.update(c["url"] for c in refs if c["url"])
        basis = " ".join(c["brief"] for c in refs)
        content = p["heading"]+" "+p["text"]
        available = measures(basis if refs else " ".join(c["brief"] for c in cards))
        # “687”可回指“687 个地球日”，但“687 个火星太阳日”不能。
        available.update(re.match(r"[\d.]+", x).group() for x in list(available))
        extra = measures(content) - available
        reasons = []
        if not refs or len(refs) != len(p["refs"]):
            reasons.append("缺少有效引用")
        if extra:
            reasons.append(("所引材料" if refs else "已有材料")+"未找到相同数值和单位 " + "、".join(sorted(extra)[:5]))
        if reversed_claim(p["text"], basis):
            reasons.append("与材料中的肯定或否定表述相反")
        effect=opposite_effect(p["text"],basis)
        if effect:
            reasons.append(effect)
        findings=inspect_section(p,refs)
        reasons.extend(dict.fromkeys(f["reason"] for f in findings))
        if refs and not keywords(content) & keywords(basis):
            # 纯英文摘要与中文段落无法直接比词。仍要求题目匹配、逐节复核和人工核对译意。
            if (judgments and judgments[i]["code"]=="S" and not re.search(r"[\u3400-\u9fff]",basis)
                    and keywords(task["title"]) & keywords(p["text"])
                    and all(c["kind"] in (BOOK_TEXT,"Crossref 摘要") and c.get("query_en") and
                            answer_fit(task["title"],c["brief"],english=c["query_en"],partial=True,textbook=c["kind"]==BOOK_TEXT)[0] for c in refs)):
                bilingual.append(p["role"])
            else:
                reasons.append("与引文缺少关键词重合，请检查关联")
        if re.search(r"百分之百|绝对不会|必然导致|保证所有|无一例外|一定能|(?<!不)总是(?!那么|这么)", content):
            reasons.append("存在绝对化断言")
        if judgments and judgments[i]["code"] != "S":
            reasons.append("模型提示" + ("矛盾" if judgments[i]["code"] == "C" else "依据不足"))
        checks.append(dict(role=p["role"], ok=not reasons, reasons=reasons, findings=findings,
                           comment=judgments[i]["reason"] if judgments else ""))
    clear = sum(c["ok"] for c in checks)
    science = round(60*clear/max(1,len(parts)) + 10*min(2,len(used))) if clear else 0
    if judgments:
        science += round(20*sum(c["code"] == "S" and check["ok"]
                                for c, check in zip(judgments,checks))/len(parts))
    if any(c["kind"] in ("未核实出处", BOOK_TEXT, "Crossref 摘要")
           for c in cards if any(c["id"] in p["refs"] for p in parts)):
        science = min(science, 75)
    suggestions = []
    if bilingual:
        suggestions.append("、".join(bilingual)+"引用了英文资料，已由模型复核，请人工核对译意。")
    if missing:
        suggestions.append("补写或充实" + "、".join(missing) + "。")
    if ratio < .85:
        suggestions.append("篇幅偏短，建议补入有出处的例子或对照数据。")
    if ratio > 1.25:
        suggestions.append("篇幅偏长，精简重复的解释。")
    if long:
        suggestions.append("可以拆短这句开头为“" + long[0][:18] + "…”的长句。")
    if repeated:
        suggestions.append("合并重复句，突出各节的新信息。")
    if len(used) < 2:
        suggestions.append("独立出处有限，建议补查其他机构的资料。")
    for c in checks:
        if not c["ok"]:
            suggestions.append(c["role"]+" · "+"，".join(c["reasons"])+"。")
    metrics.append(dict(label="科学准确性", score=science,
                        detail=f"证据一致性初筛 {clear}/{len(parts)} 节未见异常 · 引用 {len(used)} 个不同链接 · " +
                               ("已用模型复核" if judgments else "仅本地筛查，最高 80 分")))
    question = task["title"]
    pack = local_pack(question) or related_pack(question)
    cited = {j for p in parts for j in p["refs"]}
    evidence = " ".join(c["brief"] for c in cards if c["id"] in cited)
    body_ok, body_reason = answer_fit(question, text, pack)
    translated=next((c["query_en"] for c in cards if c["id"] in cited and c.get("query_en")),"")
    refs_ok, refs_reason = answer_fit(question, evidence, pack,translated)
    # 子问题要在同一节里找到解释和对应出处。标题、其他章节挂着的编号都不能代替。
    if not refs_ok and any(c["id"] in cited and c["kind"]==BOOK_TEXT and
                           answer_fit(question,c["brief"],pack,c.get("query_en",""),textbook=True)[0]
                           for c in cards):
        refs_ok=True
    gaps=[]
    topics=(profile_for(question) or {}).get("components",[])
    if topics:
        options=component_sources(question,cards)
        unanswered=[]
        for t in topics:
            name=t["name"]
            explained=[p for p in parts if not profile_gap(t,p["text"])]
            if not explained:
                unanswered.append(name)
            if not any(set(p["refs"]).intersection(options[name]) for p in explained):
                gaps.append(name)
        answered=len(topics)-len(unanswered)
        metrics[0]["detail"]+=f" · 已解释 {answered}/{len(topics)} 个问题"
        if unanswered:
            body_ok=False
            body_reason="缺少解释　"+"、".join(unanswered)
            structure=min(structure,round(100*answered/len(topics)))
            metrics[0]["score"]=structure
        if gaps:
            refs_ok=False
            refs_reason="缺少对应依据　"+"、".join(gaps)
    topic = dict(score=50*int(body_ok)+50*int(refs_ok),
                 body="已匹配" if body_ok else body_reason,
                 evidence="已匹配" if refs_ok else refs_reason)
    if gaps:
        topic["gaps"]=gaps
    if topic["score"]<100:
        suggestions.insert(0,("请补充对「"+"、".join(gaps)+"」的解释和对应引用。") if gaps else
                           "正文或引用缺少回答题目的线索，请复查是否跑题。主题匹配分限制总分和科学准确性分。")
        metrics[2]["score"]=min(metrics[2]["score"],topic["score"])
    total = min(topic["score"], round(.3*structure + .3*readable + .4*metrics[2]["score"]))
    return dict(size=size, total=total, metrics=metrics, checks=checks, missing=missing,
                topic=topic, suggestions=suggestions, warning=WARNING,
                needs_review=bool(bilingual) or clear != len(parts) or topic["score"]<100)
