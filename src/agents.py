"""六个角色。语言判断由模型提出，本机保留数值、来源与发布条件的否决权。"""
import re
from repository import LIB, AUDIENCES
import prompts
from tools import calc, numbers, sensitive, retrieve, fetch, match_topic

LABELS={"S":"有依据","C":"与证据矛盾","U":"证据不足","M":"来源不可用","R":"待人工复核"}

# 每个公开条目要求出现的测量对象或关系词，斜线两侧的同义表述任一即可。
# 它能否决遗漏关键概念的结论，但不能单凭命中关键词就标记通过。
CONCEPTS={
    "moon":[["距离|相距|相隔"],["绕|公转"],["自转|旋转","公转|绕","同一|同样|一面|朝向"]],
    "mars":[["自转|旋转","小时"],["火星太阳日|火星日|sol"],["地球日|地球天|地球上的天"]],
    "oled":[["亮度","节|省|降|减少"],["亮度","节|省|降|减少"],["秒","续航|翻倍|电池时间"]],
}


def line_list(obj,k,n):
    values=obj.get(k)
    return isinstance(values,list) and len(values)==n and all(
        isinstance(x,str) and 2<=len(x.strip())<=360 and not sensitive(x) for x in values)


def paragraphs(call,who,prompt,items,context=None):
    """为每条输入分配独立字段。以键回收结果，避免模型把多段合成一句。"""
    keys=[f"p{i+1}" for i in range(len(items))]
    payload={"要求":context or {}, "逐项处理":dict(zip(keys,items))}
    schema=str(dict.fromkeys(keys,"中文文本")).replace("'",'"')
    prompt+="\n按要求处理每一项，p1 等键仅用于对齐。输出严格采用 "+schema+"。不得合并，不得嵌套。"
    result=call(who,prompt,payload,lambda o:set(o)==set(keys) and
                line_list({"fields":list(o.values())},"fields",len(keys)))
    return [result[k].strip() for k in keys] if result else None


def split_facts(text):
    # 以中文句末标点、分号和换行为界。复合句内若有无依据的分句，整句进入复核。
    fragments=[x.strip() for x in re.findall(r"[^。！？；\n]+[。！？；]?",text) if x.strip()]
    return fragments or [text]


class Planner:
    def prepare(self, key, question, reader, excerpts):
        if not question or not reader:
            raise ValueError("请补充具体问题和目标读者。")
        if reader not in AUDIENCES or len(question)>100 or sensitive(question):
            raise ValueError("请使用预设读者，并去掉私人信息、网址或密钥。")
        if excerpts:
            if not 2<=len(excerpts)<=5 or any(not 5<=len(s)<=200 or sensitive(s) for s in excerpts):
                raise ValueError("请提供 2 至 5 条可分享的公开摘录，每条 5 至 200 字。")
            return "custom",dict(title=question,title_en="输入材料",publisher="自备公开摘录",
                provided=True,url="",cards=[[s,s,s] for s in excerpts],draft=excerpts)
        detected=match_topic(question)
        if key and key!="lab" and question!=LIB.get(key,{}).get("title") and detected!=key:
            raise ValueError("具体想讨论哪个主题？请写明深色模式、火星或月球，或选择自备摘录。")
        key=key or detected
        if key not in LIB:
            raise ValueError("具体想讨论哪个主题？请指定一个主题，或提供 2 至 5 条公开摘录。")
        return key,LIB[key]

    def outline(self,task,briefs,call):
        data={"问题":task["title"],"读者":task["reader"]}
        questions=paragraphs(call,"策划",prompts.OUTLINE,briefs,data)
        result=[]
        for i,q in enumerate(questions or [""]*len(briefs)):
            # 允许题面复用资料里的条件，例如“亮度 100% 时能省多少电？”
            if q.endswith(("？","?")) and len(q)<=32 and set(numbers(q))<=set(numbers(briefs[i])):
                result.append(q)
            else:
                result.append(["从哪里看起？","换个条件会怎样？","能得出什么结论？",
                               "还有哪些依据？","有哪些限制？"][i])
        return result


class Researcher:
    def __init__(self, get=fetch):
        self.get=get

    def collect(self,pack,live,log,missing):
        return retrieve(pack,live,log,self.get,missing)

    def revisit(self,card,log):
        # 补查同来源的关联条件。绝不从其他指标推算缺失数字。
        log("检索","回查证据 E"+str(card["id"]),card["location"]+" · "+card["quote"])
        return card["brief"] if card["location"]!="来源不可用" else ""


class Writer:
    def compose(self,task,briefs,outline,call):
        data=dict(问题=task["title"],受众=task["reader"],全文目标字数=task["length"])
        items=[{"要点":o,"唯一依据":b} for o,b in zip(outline,briefs)]
        lines=paragraphs(call,"撰稿",prompts.WRITE,items,data) or list(briefs)
        # 单独保留提纲，去掉模型在正文开头照抄的小标题。若整段只有问句则交给核查员。
        return [s.removeprefix(q).strip() or s for s,q in zip(lines,outline)]

    def revise(self,draft,flags,cards,call):
        items=[dict(原句=draft[i],问题=x["reason"],证据=cards[i]["brief"]) for i,x in flags.items()]
        r=paragraphs(call,"撰稿",prompts.REVISE,items)
        lines=draft[:]
        for j,i in enumerate(flags):
            lines[i]=r[j] if r else cards[i]["brief"]
        return lines


class CopyEditor:
    def edit(self,lines,reader,call):
        r=paragraphs(call,"审校",prompts.EDIT,lines,{"读者":reader})
        return r or [re.sub(r"\s+"," ",s.strip()) for s in lines]


def canonical(text):
    text=re.sub(r"[\s。]","",text)
    return re.sub(r"节省(约?[\d.]+%至[\d.]+%)的电力",r"节电\1",text)


def guard(key,i,text,card):
    """限制高风险的误判。未命中规则时，仍须有逐句依据。"""
    if card["location"]=="来源不可用":
        return "M","原文无法定位，暂时不能判定对错。"
    if card.get("conflict"):
        return "R","来源之间存在冲突，需人工比较口径。"
    clean=re.sub(r"\s+","",text)
    certain=re.search(r"所有|保证|一定|必然|任何|每一|全部|肯定|只要|必定|都能",clean)
    neg=re.search(r"不能|无法|并不|不足以|没有|不等于|不能保证|不能说明|不意味着",clean)
    if certain and not neg and not re.search(r"所有|保证|一定|必然|任何|每一|全部|肯定|只要|必定",card["brief"]):
        return "U","原文仅覆盖特定样本或条件，缺乏普遍结论所需的依据。"
    if key in ("lab","oled") and "续航" in text and not neg and re.search("翻|倍|延长|提高|增加",text):
        return "U","没有对应的整机续航测量。"
    if key=="mars" and re.search(r"687个?火星(?:太阳)?日|668\.6个?地球日",clean):
        return "C","两个计时单位被混用。687 对应地球日，668.6 对应火星太阳日。"
    if key in CONCEPTS:
        missing=[term.split("|")[0] for term in CONCEPTS[key][i] if not re.search(term,clean,re.I)]
        if missing:
            return "U","对应证据的关键概念缺失，请回到资料说明"+"、".join(missing)+"。"
    if key=="mars" and i==1 and "687" in clean and not "668.6" in clean:
        return "U","缺少这一段要解释的火星太阳日数量。"
    if key=="lab" and i<2:
        m=re.search(r"(\d+(?:\.\d+)?)\s*%",text)
        if m and float(m[1])!=[50,10][i]:
            return "C","按两次读数复算得到 "+calc(key,i+1)
    src={float(n) for n in numbers(card["brief"])}
    seen={float(n) for n in numbers(text)}
    if seen-src:
        return ("C","同一指标的数值与对应记录不符。") if src and not seen.issuperset(src) else ("U","出现原始证据未提供的新数字。")
    if src and not src.issubset(seen) and not (key=="lab" and i<2 and ("50%" if i==0 else "10%") in text):
        return "U","缺少本段关键数值或适用条件。"
    if key=="moon" and i==0 and not ("平均" in text or "均值" in text):
        return "U","距离必须保留平均值的限定。"
    if key=="oled" and i<2 and "亮度" not in text:
        return "U","缺少亮度条件。"
    return None


class Verifier:
    def audit(self,key,lines,cards,call):
        if len(cards)!=len(lines) or not lines or any(not s.strip() for s in lines):
            raise ValueError("必要段落缺失。")
        facts=[(i,s) for i,line in enumerate(lines) for s in split_facts(line)]
        data=[{"陈述":s,"证据":cards[i]["brief"]} for i,s in facts]
        def valid(o):
            checks=o.get("checks")
            return isinstance(checks,list) and len(checks)==len(facts) and all(
                isinstance(x,dict) and x.get("verdict") in ("S","U","C") and
                isinstance(x.get("reason"),str) and 1<len(x["reason"])<260 and not sensitive(x["reason"])
                for x in checks)
        res=call("核查",prompts.CHECK,data,valid)
        checks=res["checks"] if res else [None]*len(facts)
        rows=[]
        for (i,text),model in zip(facts,checks):
            card=cards[i]
            flag=guard(key,i,text,card)
            if flag:
                code,reason=flag
                method="本机复核"
            elif (re.sub(r"[\s。]","",text)==re.sub(r"[\s。]","",card["brief"])
                  or (not model and canonical(text)==canonical(card["brief"]))):
                code,reason,method="S","与对应中文证据卡一致。","摘录核对"
            elif model:
                code,reason,method=model["verdict"],model["reason"],"千问判读"
            else:
                code,reason,method="R","与摘录表述不同，本机无法独立确认其含义。","保守复核"
            rows.append(dict(index=i,text=text,code=code,label=LABELS[code],reason=reason,
                             method=method,model=model["verdict"] if model else "",formula=calc(key,i+1)))
        return rows


class Chief:
    @staticmethod
    def decide(checks,round_no,limit,failed=False):
        flagged={x["index"]:x for x in checks if x["code"]!="S"}
        if failed or any(x["code"] in ("M","R") for x in checks):
            return "待人工复核",flagged
        if not flagged and checks:
            return "核查通过",{}
        if round_no>=limit or not checks:
            return "待人工复核",flagged
        return "退修",flagged
