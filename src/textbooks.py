"""OpenStax 教材检索。只在本机查词，网络请求限于索引列出的固定章节。"""
from collections import Counter
import math
import re

import httpx
from bs4 import BeautifulSoup

from repository import ROOT

OPENSTAX = "https://openstax.org/books/"
TEXT = "OpenStax 教材节选"
BOOKS = {"college-physics-2e", "physics", "chemistry-2e", "biology-2e", "astronomy-2e",
         "psychology-2e", "anatomy-and-physiology-2e", "university-physics-volume-1",
         "university-physics-volume-2", "university-physics-volume-3"}
STOP = set("the of for and how from why can what does with this that using into causes cause "
           "mechanism mechanisms explain explanation review underlying formation examples "
           "measurements overview physics process effects effect".split())
FORMS = {"boats":"ship", "boat":"ship", "ships":"ship", "buoyant":"buoyancy",
         "upthrust":"buoyancy", "flotation":"float", "floating":"float", "floats":"float",
         "displaced":"displacement", "displaces":"displacement", "displace":"displacement",
         "leaves":"leaf", "magnets":"magnet", "magnetic":"magnet", "magnetism":"magnet",
         "lunar":"moon", "phases":"phase", "solar":"sun", "electrical":"electric",
         "echoes":"echo", "ferromagnetic":"ferromagnet", "ferromagnetism":"ferromagnet",
         "evaporates":"evaporation", "evaporating":"evaporation", "evaporate":"evaporation",
         "evaporative":"evaporation", "cooling":"cool", "cooled":"cool", "cools":"cool",
         "heating":"heat", "atmospheric":"atmosphere", "reflection":"reflect",
         "refraction":"refract", "refracted":"refract", "reflected":"reflect"}


def words(text):
    return {FORMS.get(w,w[:-1] if len(w)>4 and w.endswith("s") and not w.endswith(("ss","us","is","es")) else w)
            for w in re.findall("[a-z]{3,}",text.lower()) if w not in STOP}


def read_index():
    for row in (ROOT/"data/openstax.tsv").read_text(encoding="utf8").splitlines():
        book,slug,terms=row.split("\t")
        if book not in BOOKS or not re.fullmatch(r"\d+-\d+-[a-z0-9-]+",slug):
            raise ValueError("教材章节路径不符合索引格式")
        title=words(slug)
        yield f"{book}/pages/{slug}", (title, title | words(terms))


INDEX=dict(read_index())
FREQ=Counter(w for _,keys in INDEX.values() for w in keys)


def chapters(query, omit=()):
    """稀有术语比通用词更能定位章节。目录命中不作为答案依据。"""
    keys=words(query)
    hints=set()
    if "ship" in keys and keys & {"float","displacement","buoyancy","sink"}:
        hints.add("buoyancy")
    if "magnet" in keys and "iron" in keys:
        hints.add("ferromagnet")
    ranked=[]
    for path,(title,terms) in INDEX.items():
        if path in omit:
            continue
        matched=(keys | hints) & terms
        if not matched or len(matched)==1 and min(FREQ[k] for k in matched)>12:
            continue
        score=sum(math.log(1+len(INDEX)/FREQ[k])*(1.5 if k in title else 1) for k in matched)
        score+=4*len(matched)+6*len(hints & matched)
        ranked.append((score,path))
    return [path for _,path in sorted(ranked,reverse=True)[:2]]


def excerpt(html,query):
    doc=BeautifulSoup(html,"html.parser")
    main=doc.select_one("main [data-type=page]")
    if main is None:
        raise ValueError("教材页面缺少正文")
    for tag in main.select("script, style, nav, footer, aside, figure, table, [hidden], "
                           "[data-type=exercise], [data-type=example], [data-type=solution], [aria-hidden=true]"):
        tag.decompose()
    keys=words(query)
    best=(-1,"")
    definitions=[]
    for p in main.select("p"):
        text=" ".join(p.get_text(" ",strip=True).split())
        if len(text)<50 or "\\" in text or "http" in text or re.search(
                r"\b(?:calculate|exercise|homework|practice problems?|legends?|myths?|anecdote)\b",text,re.I):
            continue
        sentences=re.split(r"(?<=[.!?])\s+",text)
        for s in sentences:
            if (40<=len(s)<=190 and keys & words(s) and
                    re.search(r"\b(?:equals the|is defined as|is proportional to|states that|refers to)\b",s,re.I)):
                definitions.append(s)
        for i in range(len(sentences)):
            brief=sentences[i]
            for nxt in sentences[i+1:i+6]:
                if len(brief)+1+len(nxt)>420:
                    break
                brief+=" "+nxt
            if not 50<=len(brief)<=420:
                continue
            hits=len(keys & words(brief))
            if hits<min(2,len(keys)) or not hits:
                continue
            score=10*hits+3*bool(EXPLAINS.search(brief))+len(brief)/420
            if re.search(r"\b(because|as a result|due to|leads? to|causes?|produces?|therefore|so that|equal to)\b",brief,re.I):
                score+=5
            if score>best[0]:
                best=score,brief
    brief=best[1]
    # 保留同一章中交代原理的完整句子，省略号明确标示两段并不相邻。
    for sentence in definitions:
        if brief and sentence not in brief and len(brief)+len(sentence)+5<=420:
            return sentence+" […] "+brief
    return brief


EXPLAINS=re.compile(r"\b(?:because|caus(?:es?|ed)|leads? to|due to|depends? on|results? (?:in|from)|"
                    r"therefore|thus|so that|as a result|when|if|since|produces?|forms?|occurs?|"
                    r"creates?|happens?|allows?|explains?|is called|equal to|makes?|as long as)\b",re.I)


def search(query,omit=()):
    rows=[]
    failures=0
    paths=chapters(query,omit)
    for path in paths:
        try:
            with httpx.stream("GET",OPENSTAX+path,timeout=httpx.Timeout(7,connect=4),
                              headers={"User-Agent":"SciWrite/2.0 (local educational science writing tool)"},
                              follow_redirects=False,trust_env=False) as response:
                if response.status_code in (403,429):
                    if rows:
                        return rows
                    raise ValueError("教材网站暂不可用")
                response.raise_for_status()
                body=bytearray()
                for chunk in response.iter_bytes(chunk_size=16384):
                    body.extend(chunk)
                    if len(body)>2500000:
                        raise OSError("教材页面过大")
            brief=excerpt(bytes(body),query)
            if brief:
                rows.append((path,brief))
        except (httpx.HTTPError,OSError):
            failures+=1
    if paths and failures==len(paths):
        raise OSError("教材页面暂不可用")
    return rows


def source(path):
    if path not in INDEX:
        raise ValueError("未知教材章节")
    book,slug=path.split("/pages/")
    number,section,heading=slug.split("-",2)
    return ("OpenStax · "+book.replace("-"," ").title(),
            f"{number}.{section} "+heading.replace("-"," ").capitalize(), OPENSTAX+path)
