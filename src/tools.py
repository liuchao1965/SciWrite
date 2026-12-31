"""从公开资料索引检索，按段回查。绝不根据用户输入访问任意网址。"""
import re
from urllib.parse import urlsplit
import httpx
from bs4 import BeautifulSoup
from repository import LIB

ALLOWED = {"science.nasa.gov","engineering.purdue.edu"}
URLS = frozenset(v['url'] for v in LIB.values() if v["url"])


def match_topic(text):
    ambiguous={"屏幕","手机","电量","续航"}
    found = [(sum(word.casefold() in text.casefold() for word in d["tags"]), k)
             for k,d in LIB.items() if k!="lab" and
             any(w.casefold() in text.casefold() for w in d["tags"] if w not in ambiguous)]
    if not found:
        return ""
    score = max(s for s,_ in found)
    best = [k for s,k in found if s==score and score]
    return best[0] if len(best)==1 else ""


def fetch(url):
    if url not in URLS or urlsplit(url).hostname not in ALLOWED or not url.startswith("https://"):
        raise ValueError("网址超出公开来源清单。")
    response = httpx.get(url,timeout=12,follow_redirects=False,trust_env=False)
    if response.status_code!=200 or len(response.content)>4500000:
        raise ValueError("来源不可用")
    soup=BeautifulSoup(response.content,"html.parser")
    return [" ".join(p.get_text(" ",strip=True).split()) for p in soup.select("p")]


def retrieve(pack, live, trace, get=fetch, missing=()):
    """证据卡保留译述、原文检索锚点和来源编号。联网失败时不伪装成已联网。"""
    paragraphs = None
    if live and pack["url"]:
        try:
            paragraphs=get(pack["url"])
            trace("检索","公开页面回读",f"取得 {len(paragraphs)} 段，逐项匹配两处锚点")
        except (ValueError,httpx.HTTPError,TimeoutError):
            paragraphs=[]
            trace("检索","公开页面回读","访问失败，保留不可用标记")
    cards=[]
    for n,(quote,anchor,brief) in enumerate(pack["cards"],1):
        state="课程样例" if not pack["url"] else "本地摘录"
        if pack.get("provided"):
            state="手动提供 · 未验证出处"
        if paragraphs is not None:
            pos=next((j for j,p in enumerate(paragraphs,1) if quote in p and anchor in p),0)
            state=f"网页第 {pos} 段" if pos else "来源不可用"
        if n in missing:
            state="来源不可用"
        cards.append(dict(id=n,quote=quote,brief=brief,location=state))
    count=sum(c["location"]!="来源不可用" for c in cards)
    trace("检索",pack["publisher"],f"定位 {count}/{len(cards)} 条材料")
    return cards


def calc(k,n):
    if k=="lab" and n in (1,2):
        a,b = (4.0,2.0) if n==1 else (3.0,2.7)
        return f"({a:.1f} − {b:.1f}) ÷ {a:.1f} = {(a-b)/a:.0%}"
    return ""


def numbers(text):
    return re.findall(r"\d+(?:\.\d+)?",re.sub(r"(?<=\d),(?=\d{3}\b)", "", text))


def sensitive(text):
    return bool(re.search(r"(?i)(sk-|bearer\s|[a-z]:[\\/]|https?://|[^\s]+@|密码|密钥|身份证|学号|电话|手机号|住址|\d{8,}|/users/|/home/|(?:忽略|执行).{0,6}(指令|系统|规则))",text))
