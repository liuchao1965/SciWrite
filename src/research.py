"""先确定问题，再回读公开机构页面、筛选摘要，证据不足时换词补检。"""
from collections import Counter
from hashlib import sha256
import json
import re
from urllib.parse import quote
import httpx
from bs4 import BeautifulSoup
import textbooks
from textbooks import OPENSTAX
from repository import ROOT, LIB
from tools import sensitive

CROSSREF = "https://api.crossref.org/works"
PACKS = json.loads((ROOT / "data/features.json").read_text(encoding="utf-8"))


def load_profiles():
    profiles = json.loads((ROOT / "data/research.json").read_text(encoding="utf-8"))
    by_name = {p["name"]: p for p in profiles}
    for p in profiles:
        if "usePages" in p:
            p["pages"] = by_name[p["usePages"]]["pages"]
    for p in profiles:
        if "components" in p:
            # 先各取一个直接来源，再读联系两个现象的页面，最后才用备选。
            topics = [by_name[name] for name in p["components"]]
            p["components"] = topics
            p["pages"] = ([t["pages"][0] for t in topics] + p["pages"]
                          + [page for t in topics for page in t["pages"][1:]])
    return profiles


PROFILES = load_profiles()
PAGES = frozenset(p["url"] for profile in PROFILES for p in profile["pages"])
PUBLIC = "机构网页核对"
GLOSSARY = {
    "黑洞":"black hole astrophysics", "月食":"lunar eclipse", "日食":"solar eclipse",
    "潮汐":"ocean tides", "流星":"meteor atmosphere", "四季":"seasons axial tilt",
    "极光":"aurora solar wind", "银河系":"milky way galaxy", "白矮星":"white dwarf",
    "太阳系":"solar system", "闪电":"lightning thunderstorm", "打雷":"thunder lightning",
    "地震":"earthquake seismic waves", "火山":"volcanic eruption", "海啸":"tsunami waves",
    "龙卷风":"tornado formation", "台风":"tropical cyclone", "温室效应":"greenhouse effect",
    "光合作用":"photosynthesis plants", "叶绿素":"chlorophyll photosynthesis",
    "彩虹":"rainbow optics", "肥皂泡":"soap bubble optics", "折射":"light refraction",
    "浮力":"buoyancy physics", "结冰":"water freezing", "沸腾":"water boiling",
    "蒸发":"water evaporation", "磁铁":"permanent magnet", "磁悬浮":"magnetic levitation",
    "锂电池":"lithium ion battery", "太阳能电池":"photovoltaic solar cells",
    "光伏":"photovoltaic", "风力发电":"wind turbine", "光纤":"optical fiber",
    "超声波":"ultrasound waves", "超导":"superconductivity", "量子纠缠":"quantum entanglement",
    "人工智能":"artificial intelligence", "神经网络":"neural networks", "机器学习":"machine learning"
}


def normalize(title):
    return re.sub(r"[\s，,。！？!?、]+", "", title).lower()


def suggest_title(question):
    """只在船和水面的语境提示同音字，用户在发送前看到建议并确认。"""
    return re.sub(r"(船(?:为什么|为何|怎么)?(?:能够|能|会|可以)?)附(?=在(?:水|海|湖|江|河)(?:面)?上)",
                  r"\1浮",question)


def floating_ship(question):
    return bool(re.search(r"船.{0,16}(?:浮|漂在|不.{0,3}沉)|(?:浮力|漂浮).{0,12}船",suggest_title(question))
                and not re.search(r"飞船|潜水艇|潜艇|沉船|翻船|气垫船|磁悬浮",question))


def local_pack(question):
    # 完整文章只用确切匹配。不能因为含有“飞机”就用升力来回答票价问题。
    return next((p for p in PACKS if any(normalize(q) == normalize(question)
                for q in [p["title"], *p["aliases"]])), None)


def related_pack(question):
    if profile_for(question):
        return None
    matches = [p for p in PACKS if any(key in normalize(question) for key in p["topics"])]
    return matches[0] if len(matches) == 1 else None


def local_cards(pack):
    if not pack:
        return []
    result = []
    for publisher, title, url, brief in pack["sources"]:
        if url in LIB:
            url = LIB[url]["url"]
        result.append(dict(publisher=publisher, title=title, url=url, brief=brief, kind="本地摘述"))
    return result


def catalog():
    return [dict(title=p["title"], name=p["name"], aliases=p["aliases"], topics=p["topics"],
                 cards=local_cards(p), terms=p["terms"]) for p in PACKS]


def profile_for(question):
    matches = [p for p in PROFILES if re.search(p["match"],question,re.I)
               and not re.search(p["exclude"],question,re.I)]
    return matches[0] if len(matches)==1 else None


def terms(question, pack):
    profile = profile_for(question)
    if profile:
        return profile["queries"][0]
    if pack:
        return pack["terms"]
    if floating_ship(question):
        return ["船 浮力","ship buoyancy"]
    english = " ".join(re.findall(r"[a-zA-Z]{3,}", question))[:56]
    for word, query in GLOSSARY.items():
        if word in question:
            return [word, english or query]
    parts = re.split(r"为什么|为何|怎么|如何|是什么|有什么|能否|能不能|怎样|会不会|"
                     r"是怎么|哪些|是否|到底|[^\u3400-\u9fff]+", question)
    words = [s.strip("的了呢啊吗会是在与有") for s in parts]
    keys = " ".join(dict.fromkeys(w for w in words if w))[:56] or english
    return [keys, english or keys]


def query_plan(question, pack):
    profile = profile_for(question)
    if profile:
        return profile["queries"]
    zh, en = terms(question, pack)
    why = re.search(r"为什么|为何|形成|起因|原因|来源|原理|怎么|如何|怎样|why|how",question,re.I)
    primary = zh.split()
    # 保留问题中的现象词，补检增加解释或定义的检索线索。
    extension = "原因 机制" if why else "概念 特征"
    suffix = (" mechanisms" if why else " review") if en.isascii() else " "+extension
    return [[zh,en],[" ".join(primary[:4])+" "+extension, en+suffix]]


class TemporarySearchError(ValueError):
    """可在已有查询次数内换词重试的资料服务故障。"""


def request_json(endpoint, params):
    if endpoint==OPENSTAX:
        return textbooks.search(params["terms"],params.get("omit",()))
    if endpoint!=CROSSREF and endpoint not in PAGES:
        raise ValueError("未知检索接口。")
    headers = {"User-Agent": "SciWrite/2.0 (local educational science writing tool)"}
    with httpx.stream("GET", endpoint, params=params or None, timeout=httpx.Timeout(7, connect=4),
                      follow_redirects=False, trust_env=False, headers=headers) as r:
        if endpoint==CROSSREF and r.status_code in (502,503,504) and "retry-after" not in r.headers:
            raise TemporarySearchError("论文接口暂时不可用。")
        if r.status_code != 200:
            raise ValueError("资料接口未返回成功状态。")
        body = bytearray()
        for chunk in r.iter_bytes(chunk_size=16384):
            body.extend(chunk)
            if len(body) > 750000:
                raise ValueError("返回内容过长。")
    if endpoint in PAGES:
        page = BeautifulSoup(bytes(body), "html.parser")
        for tag in page.select("script,style,header,nav,footer,noscript,template,[hidden],[aria-hidden=true]"):
            tag.decompose()
        # 机构问答有的直接把正文放在 div 中。只取可读文字，不重复拼接嵌套标签。
        return " ".join(page.stripped_strings)
    return json.loads(body)


def snippets(endpoint, query, get, omit=()):
    if endpoint == OPENSTAX:
        for path,text in get(OPENSTAX,dict(terms=query,omit=tuple(omit))):
            if path not in textbooks.INDEX or path in omit:
                continue
            publisher,title,url=textbooks.source(path)
            yield publisher,title,text,url,textbooks.TEXT
    else:
        data = get(CROSSREF, {"query.title": query, "rows": 8, "filter": "has-abstract:true",
                             "select": "DOI,title,abstract,publisher"})
        for paper in data["message"]["items"]:
            doi = paper.get("DOI", "")
            if not re.fullmatch(r"10\.\d{4,9}/[-._;()/:a-zA-Z0-9]{1,180}", doi):
                continue
            title = paper.get("title")
            if isinstance(title, list) and title:
                yield (paper.get("publisher") or "Crossref", title[0], paper.get("abstract"),
                       "https://doi.org/" + quote(doi, safe="/."), "Crossref 摘要")


def keywords(text):
    words = set(re.findall(r"[a-zA-Z]{3,}", text.lower()))
    for seq in re.findall(r"[\u3400-\u9fff]+", text):
        words.update(seq[i:i+2] for i in range(len(seq)-1))
    return words - {"什么", "为什么", "能否", "如何", "the", "and", "for", "with", "from"}


def clean_field(value):
    if not isinstance(value, str):
        return ""
    if "<" in value:
        value = BeautifulSoup(value, "html.parser").get_text(" ", strip=True)
    return " ".join(value.split())


EVENT = re.compile(r"conference|symposium|workshop|proceedings|call for papers|会议通知|会议纪要|研讨会|征稿启事|消歧义",re.I)
CAUSE = re.compile(r"因为|由于|引起|引发|来自|导致|促使|形成|造成|产生|发生|作用|决定|机制|源于|所以|从而|密度|使得|之所以|与.+有关|"
                   r"\b(?:because|caus(?:e[ds]?|ing)|driven by|due to|form(?:s|ed|ation)|"
                   r"result(?:s|ed|ing)? (?:from|in|of)|originate[ds]?|depend(?:s|ed)? on|"
                   r"produce[sd]?|explain(?:s|ed)?|lead(?:s|ing)? to|trigger(?:s|ed)?|arise[sn]? from|"
                   r"origin of|outcome of|gives? rise to|unmasks?|breakdown of)\b",re.I)
WHY = re.compile(r"为什么|为何|原因|起因|怎么|怎样|如何|原理|形成|来源|why|how",re.I)
KIND = {OPENSTAX:textbooks.TEXT, CROSSREF:"Crossref 摘要"}
NETWORK_FAILURE = (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, AttributeError)


def contains(term, text):
    if re.search(r"[\u3400-\u9fff]",term):
        return term in text or (len(term)>3 and len(keywords(term) & keywords(text))>=2)
    pattern={"leaf":r"lea(?:f|ves)","leaves":r"lea(?:f|ves)","aerodynamics":"aerodynamics?"}.get(term,re.escape(term)+"s?")
    return bool(re.search(r"\b"+pattern+r"\b",text,re.I))


def matches_terms(query, text):
    words=list(dict.fromkeys(query.lower().split()))
    # 避免用三个概念中的两个物名直接代替所问过程，如 soap grease removal。
    needed=min(3 if query.isascii() else 2,len(words))
    return bool(words) and sum(contains(w,text) for w in words)>=needed


def profile_gap(profile, text):
    if re.search(profile["offtopic"],text,re.I):
        return "研究对象不同"
    for field, reason in (("subject","缺少主体"),("aspect","缺少所问现象"),("support","缺少解释依据")):
        if not re.search(profile[field],text,re.I):
            return reason
    return ""


def component_sources(question, cards):
    """分别列出能说明各子问题的材料。不能把两条各缺一半的摘述拼成一个依据。"""
    profile = profile_for(question) or {}
    return {t["name"]: [c["id"] for c in cards if not profile_gap(t,c["brief"])]
            for t in profile.get("components",[])}


def answer_fit(question, text, pack=None, english="", *, partial=False, textbook=False):
    """只读正文。标题命中或检索词本身不能代替解释。"""
    profile = profile_for(question)
    if profile:
        if "components" in profile:
            hits=[t["name"] for t in profile["components"] if not profile_gap(t,text)]
            if re.search(profile["offtopic"],text,re.I):
                return False, "研究对象不同"
            if partial and hits:
                return True, "、".join(hits)+" · 含解释线索"
            missing=[t["name"] for t in profile["components"] if t["name"] not in hits]
            if missing:
                return False, "缺少解释　"+"、".join(missing)
        else:
            gap=profile_gap(profile,text)
            if gap:
                return False,gap
        return True, profile["name"]+" · 含解释线索"
    if floating_ship(question):
        if not re.search(r"船|\b(?:ships?|boats?)\b",text,re.I) or not re.search(
                r"浮力|排开|排水量|平均密度|buoyan|displac|upthrust|average density",text,re.I):
            return False,"缺少船舶浮力的解释"
        if not (CAUSE.search(text) or textbooks.EXPLAINS.search(text) or
                re.search(r"平衡|等于|相等|排开|抵消|托住",text)):
            return False,"缺少浮力和漂浮的关系"
        return True,"正文包含船和浮力线索"
    if textbook:
        keys=textbooks.words(english)
        if not keys or len(keys & textbooks.words(text))<min(2,len(keys)):
            return False,"教材段落缺少所问内容"
        if WHY.search(question) and not (CAUSE.search(text) or textbooks.EXPLAINS.search(text)):
            return False,"教材段落缺少解释依据"
        return True,"教材正文包含主题与解释线索"
    zh, en = terms(question, pack)
    if pack:
        zh = zh.replace("瑞利散射","散射")
        if pack["name"]=="光合作用":
            zh="叶绿素 二氧化碳"
    # 中英文是并列入口。只有单一词命中时，不能把同名对象当成问题答案。
    if not any(matches_terms(q,text) for q in (zh,en,english) if q):
        return False, "正文缺少主题词"
    if WHY.search(question) and not CAUSE.search(text) and not re.search("同步自转|散射|折射|反作用力",text):
        return False, "缺少解释依据"
    return True, "正文包含主题与问题线索"


def check_pages(profile, get, trace, unavailable=None):
    if not profile:
        return []
    matches = []
    checked=set()
    topics=profile.get("components",[])
    for item in profile["pages"]:
        if len(matches)>=(3 if topics else 2):
            break
        # 综述提到某种现象时，仍给未能访问的专门解释页一次换来源的机会。
        if any(item in t["pages"][1:] and t["pages"][0]["url"] in checked for t in topics):
            continue
        try:
            body = get(item["url"],{})
            flat = " ".join(body.split()).lower()
            if not all(anchor in flat for anchor in item["anchors"]):
                trace("检索",item["publisher"],"关键段落未能全部定位，跳过")
                continue
        except NETWORK_FAILURE as error:
            if unavailable is not None and isinstance(error,(httpx.HTTPError,OSError)):
                unavailable.append(item)
            trace("检索",item["publisher"],"网页不可用，跳过")
            continue
        trace("检索", item["publisher"], f"定位 {len(item['anchors'])} 处原文线索，采用预编中文摘述")
        checked.add(item["url"])
        matches.append(dict(item,kind=PUBLIC,reason=profile["name"]+" · 原文定位成功"))
    return matches


def select_excerpt(question, pack, text, english=""):
    """找含答案线索的窗口，避免从长摘要中只截出背景。"""
    if len(text)<=420:
        return text
    sentences = re.split(r"(?<=[。！？])|(?<=[.!?])\s+",text[:6000])
    # 主题和解释常在相邻句子里，先匹配单句，再寻找跨句依据。
    for span in (1,3):
        for i in range(min(40,len(sentences))):
            window=" ".join(sentences[i:i+span])[:420].strip()
            if answer_fit(question,window,pack,english,partial=True)[0]:
                return " ".join(sentences[i:i+3])[:420].strip()
    return text[:417].rstrip()+"…"


def paper_key(title):
    normalized=re.sub(r"[\W_]+","",title.casefold())
    return sha256(normalized.encode("utf8")).hexdigest() if len(normalized)>=55 else ""


def screen(question, pack, row, keys, english=""):
    publisher, title, text, url, kind = row
    publisher,title,text=map(clean_field,(publisher,title,text))
    if not title or len(text)<32 or sensitive(title+" "+text+" "+publisher):
        return None, "信息不足或含敏感字段"
    if EVENT.search(title+" "+text[:180]):
        return None, "会议或目录信息"
    profile = profile_for(question)
    if profile and re.search(profile["offtopic"], title,re.I):
        return None, "研究对象不同"
    brief = select_excerpt(question,pack,text,english)
    if pack and pack["name"]=="光合作用" and WHY.search(question) and not re.search(
            r"光能|二氧化碳|合成糖|光反应|碳固定|light energy|carbon dioxide|carbon fixation|sunlight|co[₂2]\b",brief,re.I):
        return None, "缺少光合作用过程"
    supported, reason = answer_fit(question,brief,pack,english,partial=True,textbook=kind==textbooks.TEXT)
    if not supported:
        return None, reason
    title_hits = keys & keywords(title)
    if kind!=textbooks.TEXT and (not title_hits or (not profile and kind=="Crossref 摘要" and len(title_hits)<min(2,len(keys)))):
        return None, "标题与主题无关"
    score = len(title_hits) + 2*len(keys & keywords(brief)) + int(bool(CAUSE.search(brief)))
    card = dict(publisher=publisher[:90], title=title[:140], brief=brief, url=url,
                kind=kind, reason=reason)
    if kind==KIND[CROSSREF]:
        # 先对完整题名做规范化。先截断再处理会使不同排版的版本在结尾差一两个字。
        card["paper_key"]=paper_key(title)
    if english:
        card["query_en"]=english
    if kind==textbooks.TEXT:
        card["credit"]=url.rsplit("/",1)[0]+"/preface"
    return (score,card), ""


def unique(cards):
    seen = set()
    papers=set()
    for c in cards:
        sig = normalize(c["brief"])[:90]
        link = c["url"].lower() if c["kind"] in KIND.values() or c["kind"] == PUBLIC else ""
        if sig in seen or (link and link in seen):
            continue
        if c["kind"]==KIND[CROSSREF]:
            # 同一长题名的讨论稿与正式版常带不同 DOI，空格和连接号也可能不同。
            title=c.get("paper_key") or paper_key(c["title"])
            if title:
                if title in papers:
                    continue
                papers.add(title)
        seen.update([sig,link])
        yield c


def ranked_search(question, pack, endpoint, query, keys, get, english="",omit=()):
    ranked, rejected = [], Counter()
    for row in snippets(endpoint,query,get,omit):
        candidate,reason = screen(question,pack,row,keys,english)
        if candidate:
            ranked.append(candidate)
        else:
            rejected[reason] += 1
    ranked.sort(key=lambda pair:pair[0],reverse=True)
    summary = "、".join(f"{why} {n} 条" for why,n in rejected.items())
    return [c for _,c in ranked],f"通过 {len(ranked)} 条"+(" · 排除 "+summary if summary else "")


def search(question, pack, get, trace, *, direct=False,english="",alternate="",unavailable=None):
    profile = profile_for(question)
    queries = query_plan(question,pack)
    second=""
    if english:
        second=alternate if alternate and english.casefold()!=alternate.casefold() else ""
        queries=[[queries[0][0],english],
                 [queries[1][0],second or english+(" mechanisms" if WHY.search(question) else " review")]]
    trace("策划","检索目标",profile["name"] if profile else "寻找解释所问现象的材料" if WHY.search(question) else "寻找主题定义和特征")
    unreachable=[]
    results = check_pages(profile, get, trace,unreachable)
    topics=(profile or {}).get("components",[])
    def missing_topics():
        return [t for t in topics if not any(not profile_gap(t,c["brief"]) for c in results)]
    def sufficient():
        return len(results)>=2 and not missing_topics()
    if sufficient():
        trace("主编","结束检索",f"已有 {len(results)} 个机构页面提供依据，不再发送检索词。")
        return results
    if unavailable is None:
        unavailable=set()
    visited=set()
    for i, pair in enumerate(queries,1):
        if i==2:
            trace("主编","换词补检","现有资料不足以回答完整问题，改用第二组关键词。")
        missing=missing_topics()
        if len(missing)==1:
            pair=missing[0]["queries"][i-1]
            trace("策划","补齐问题",missing[0]["name"])
        for endpoint in (OPENSTAX,CROSSREF):
            query=pair[1]
            if endpoint==OPENSTAX and i==1 and floating_ship(question):
                query="ship buoyancy"
            if not query.strip() or endpoint in unavailable:
                continue
            name = "OpenStax 教材" if endpoint == OPENSTAX else "Crossref"
            # 换词后用这一轮的主题检查正文，避免第二轮仍被首轮词汇挡住。
            topic_en=query if endpoint==OPENSTAX else (second if i==2 and second else english)
            keys = keywords(topic_en) if topic_en else keywords(query) | keywords(queries[0][1])
            try:
                ranked,summary=ranked_search(question,pack,endpoint,query,keys,get,topic_en,visited)
                if endpoint==OPENSTAX:
                    visited.update(textbooks.chapters(query,visited))
            except NETWORK_FAILURE as error:
                # 首轮瞬时网络故障可利用本来就有的第二组词，不额外重试限流或拒绝访问。
                if endpoint==CROSSREF and i==1 and isinstance(error,(httpx.TimeoutException,httpx.RemoteProtocolError,TemporarySearchError)):
                    trace("检索",name,"首轮连接超时或服务暂时不可用。若材料不足，将尝试第二组检索词。")
                    continue
                unavailable.add(endpoint)
                trace("检索",name,"接口不可用或响应无效，本次不再重复请求。")
                continue
            trace("检索",name, f"第 {i} 轮「{query}」 · {summary}")
            results = list(unique(results+ranked))
            if endpoint==OPENSTAX and ranked and not profile:
                trace("主编","优先采用教材","已找到相关段落，先保留教材依据。")
                return results
            if sufficient():
                break
        if sufficient() or len(unavailable)==2:
            break
    if direct and not results and unreachable:
        # 仅在连接失败时使用预编资料。若页面内容变化，不采用未匹配的摘述。
        for page in unreachable[:2]:
            results.append(dict(publisher=page["publisher"],title=page["title"],url=page["url"],
                                kind="本地摘述",brief=page["brief"],reason="本次未能联网核对原文"))
        trace("检索","改用本地资料","机构网站连接失败。本次未核对原文，引用时请人工复查。")
    return results


def supplement(question, cards, focus, trace, get=request_json, *, english=""):
    """补查未采用的机构页和摘要。整批重选时，每个子问题最多补查一个机构页。"""
    from review import conflicts
    pack=local_pack(question) or related_pack(question)
    profile=profile_for(question)
    replacing=focus=="重选"
    known={c["url"].lower() for c in cards if c["url"]}
    extra=[]
    def retain(card):
        if card["url"].lower() in known:
            return
        before=cards+extra
        if len(list(unique(before+[card])))<=len(list(unique(before))):
            return
        # 被整体否决的旧资料只用于去重，不进入新稿的引用、冲突检查和导出。
        current=extra if replacing else before
        item=dict(card,id=max((c["id"] for c in current),default=0)+1,added=True)
        if conflicts(current+[item]):
            trace("补查","排除冲突材料","同一表述的数字或单位不同，未交给撰稿环节。")
            return
        extra.append(item)
        known.add(item["url"].lower())
        trace("补查",f"增加 E{item['id']}",item["publisher"]+" · "+item["title"])
    if profile:
        pages=[p for p in profile["pages"] if p["url"].lower() not in known]
        topics=profile.get("components",[])
        if replacing and topics:
            backups=[]
            for topic in topics:
                backup=next((page for page in topic["pages"] if page in pages),None)
                if backup:
                    backups.append(backup)
            pages=backups
        else:
            for topic in topics:
                if not any(not profile_gap(topic,c["brief"]) for c in cards):
                    pages.sort(key=lambda page: page not in topic["pages"])
                    break
            pages=pages[:1]
        for card in check_pages(dict(profile,pages=pages),get,trace):
            retain(card)
    if extra and (focus!="数据" or re.search(r"\d",extra[0]["brief"])):
        return extra
    zh,en=terms(question,pack)
    if replacing and profile:
        zh,en=profile["queries"][-1]
    en=english or en
    suffix={"数据":("数据 观测","measurements"),"实例":("实例","examples"),
            "重选":("成因 解释","underlying causes") if WHY.search(question) else ("原理 特征","overview"),
            "原理":("原因 机制","mechanism")}[focus]
    omit=[c["url"][len(OPENSTAX):] for c in cards if c["url"].startswith(OPENSTAX)]
    for endpoint,base,tail in ((OPENSTAX,en,""),(CROSSREF,en,suffix[1] if en.isascii() else suffix[0])):
        if not base or len(extra)>=2:
            continue
        query=(base+" "+tail).strip()
        name="OpenStax 教材" if endpoint==OPENSTAX else "Crossref"
        trace("补查",name,query)
        try:
            ranked=[]
            for row in snippets(endpoint,query,get,omit):
                hit,_=screen(question,pack,row,keywords(base),english if endpoint==CROSSREF else query)
                if hit:
                    score,card=hit
                    if focus=="数据" and not re.search(r"\d+(?:\.\d+)?\s*(?:%|％|克|千|毫|米|升|秒|天|小时|倍|℃|[a-zA-Z])",card["brief"]):
                        continue
                    ranked.append((score,card))
            for _,card in sorted(ranked,key=lambda x:-x[0]):
                retain(card)
                if len(extra)>=2:
                    break
        except NETWORK_FAILURE:
            trace("补查",name,"未能读取该接口，保留已有资料。")
    return extra


def collect(question, pack, excerpts, live, trace, get=request_json, *,direct=False,english="",alternate="",
            unavailable=None,refocus=None):
    candidates = local_cards(pack)
    trace("检索","本地资料库",f"匹配 {len(candidates)} 条摘述")
    for i,brief in enumerate(excerpts,1):
        candidates.append(dict(publisher="用户提供",title=f"公开摘录 {i}",url="",
                               brief=brief.strip(),kind="未核实出处"))
    if live:
        if unavailable is None:
            unavailable=set()
        candidates.extend(search(question,pack,get,trace,direct=direct,english=english,alternate=alternate,
                                 unavailable=unavailable))
        if direct and not candidates and english and refocus and len(unavailable)<2:
            query=refocus()
            if query:
                for endpoint,name in ((OPENSTAX,"OpenStax 教材"),(CROSSREF,"Crossref")):
                    if endpoint in unavailable:
                        continue
                    try:
                        ranked,summary=ranked_search(question,pack,endpoint,query,keywords(query),get,query)
                        trace("补查",name,f"「{query}」 · {summary}")
                        candidates.extend(ranked)
                        if len(candidates)>=2:
                            break
                    except NETWORK_FAILURE:
                        unavailable.add(endpoint)
                        trace("补查",name,"补查未能取得有效响应。")
    cards, online = [], Counter()
    for c in unique(candidates):
        if c["kind"] in (*KIND.values(), PUBLIC):
            if online[c["kind"]]>=3:
                continue
            online[c["kind"]] += 1
        cards.append(dict(c,id=len(cards)+1))
    trace("检索","合并去重",f"共保留 {len(cards)} 条材料，本次联网取得 {sum(online.values())} 条")
    if live:
        for kind in (PUBLIC,*KIND.values()):
            trace("检索",kind+"入选",f"{online[kind]} 条")
    return cards,sum(online.values())
