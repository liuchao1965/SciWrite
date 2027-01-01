"""逐句比对本节引用。规则可以否决模型的支持意见，不能替模型批准退修稿。"""
import re
from research import PROFILES, PUBLIC


TREND = re.compile(r"越来越[\u3400-\u9fff]{1,2}|(?:逐年|持续|一直|不断|逐渐|日益)"
                   r"(?:上升|下降|增长|增加|减少|变大|变小|升高|降低|变咸|变淡)")
NEGATED = re.compile(r"并不|不会|不能|不一定|不等于|未必|并非|无从|没有|难以|无法|尚不|不足以|不代表|不意味着")
HISTORICAL = re.compile(r"数[十百千万亿]+年|地质时期|地质年代|远古时期")
PLACE = re.compile(r"长江|黄河|珠江|亚马逊河|尼罗河|恒河|密西西比河|地中海|红海|黑海|死海|"
                   r"波罗的海|太平洋|印度洋|大西洋|北冰洋|南大洋|青海湖|贝加尔湖|"
                   r"(?:(?<=以)|(?<=例如，)|^(?!以))(?:[\u3400-\u9fff]{1,5}?(?:水库|河|江|湖|湾|冰川|火山))"
                   r"(?=流域|河口|沿岸|为例|附近|地区)")
TWO = re.compile(r"(?P<subject>[\u3400-\u9fffA-Za-z]{2,12}(?:中|里|的))"
                 r"(?P<label>(?:最常见的|主要的?|含量最多的|含量最高的)?(?:两种|两个)"
                 r"(?:元素|离子|气体|粒子|成分|行星|卫星|物质))(?:分别)?[是为]"
                 r"(?P<items>[^。；，！？]{1,28})(?=[。；，]|$)")
DRY = re.compile(r"(?:降雨|降水|雨水)(?:量)?(?:很|比?较|偏|稀|极|相对)?(?:少|低|缺乏|不足)")
PAIR = re.compile(r"([\u3400-\u9fff]{1,3}离子)[与和、及]([\u3400-\u9fff]{1,3}离子)"
                  r"(?:是|为)[^。；，]{0,18}两种离子")
COMPOUND = r"(?:氯化钠|氯化钾|氯化镁|硫酸钠|硫酸镁|碳酸钙|NaCl|KCl|MgCl2)"
ION_MIX = re.compile(r"(?:两种|两大|两个|主要|常见的?)?离子(?:主要)?(?:就是|是|为|包括|有)\s*"+COMPOUND+
                     r"(?!溶|中|里|的|解|电离|分解|形成)|"+COMPOUND+
                     r"(?:就是|是|为|属于)(?:一种|[^。；，]{0,16}两种)?离子(?!化合物|晶体|键)")
SOURCES = {(p["url"],p["brief"]) for profile in PROFILES for p in profile["pages"]}


def sentences(text):
    return [s.strip() for s in re.findall(r"[^。！？!?\n]+[。！？!?]?",text) if s.strip()]


def check_trend(text, basis):
    """同一变化词出现在别的对象上，或仅描述遥远过去，均不足以证明当前趋势。"""
    for sentence in sentences(text):
        if sentence.endswith(("？","?")):
            continue
        for m in TREND.finditer(sentence):
            prefix=sentence[:m.start()]
            if NEGATED.search(prefix.split("；")[-1]):
                continue
            subject=re.split(r"[，；、。]|使得?|导致|让|造成",prefix)[-1][-12:]
            # 说明具体条件下的局部效应，不能和无条件的整体趋势混为一谈。
            if ("蒸发" in prefix and re.search(r"海水|盐度",prefix) and
                    re.search("咸|升高|增加",m[0]) and not re.search(r"全球|逐年|一直|持续|不断",sentence)
                    and any("蒸发" in s and "更咸" in s and not NEGATED.search(s)
                            for s in re.split("[。；，]",basis))):
                continue
            if not any(m[0] in s and (not subject or subject in s)
                       and not NEGATED.search(s.split(m[0])[0])
                       and (HISTORICAL.search(sentence) or not HISTORICAL.search(s))
                       for s in sentences(basis)):
                return True
    return False


def evidence(cards, test, context=0):
    """只允许逐字提取项目内可核对的机构摘述。检索片段和用户文本不能自动替换正文。"""
    for c in cards:
        if c["kind"]!=PUBLIC or (c.get("url"),c["brief"]) not in SOURCES:
            continue
        lines=sentences(c["brief"])
        for i,line in enumerate(lines):
            if test(line):
                return {"id":c["id"],"quote":"".join(lines[max(0,i-context):i+1])}
    return None


def different_pair(line,basis):
    """只比较主语、限定词和类别都相同的明确列举，允许顺序变化。"""
    claim=TWO.search(line)
    if not claim:
        return False
    def names(m):
        return set(re.split(r"和|与|及|、",m["items"]))
    for fact in TWO.finditer(basis):
        if (fact["subject"]==claim["subject"] and fact["label"]==claim["label"]
                and len(names(fact))==2 and names(fact)!=names(claim)):
            return True
    return False


def inspect_section(part, cards):
    """先按本节引用判定，其他入选资料只用来推荐改法，不能为旧稿直接放行。"""
    cited=[c for c in cards if c["id"] in part["refs"]]
    basis=" ".join(c["brief"] for c in cited)
    issues=[]
    thunder=bool(re.search(r"雷声|打雷|雷鸣|雷响|闪电",part.get("text","")+basis))
    def warn(kind, reason, suggestion=None):
        issues.append(dict(kind=kind,claim=line,reason=reason,evidence=suggestion,field=field))

    for field,line in [(k,s) for k in ("heading","text") for s in sentences(part.get(k,""))]:
        if thunder and not line.endswith(("？","?")) and not NEGATED.search(line):
            # 传播距离影响到达顺序，不能据此排列闪电通道各处的受热顺序。
            if (re.search(r"(?:较?近|离我们近|靠近)[^。；]{0,14}先(?:被加热|受热|膨胀|放电)",line)
                    and re.search(r"远[^。；]{0,16}(?:加热|受热|膨胀|放电)",line)):
                proof=evidence(cards,lambda s:"声音先到" in s and "较远" in s,1)
                warn("先后顺序","距离能解释声音到达的先后，不能据此判断哪一段空气先受热",proof)
            if (re.search(r"声波|声速|雷声",line)
                    and re.search(r"(?:更快|较快|越快|较慢|更慢|越慢)[^。；]{0,19}(?:响亮|更响|越响|沉闷|响度)",line)
                    and not re.search(r"折射|逆温|反射|聚焦",line)):
                proof=evidence(cards,lambda s:"声波" in s and "暖空气" in s and "冷空气" in s)
                warn("因果外推","声速快慢不能直接推出雷声更响或更沉闷，请分别核对声速和听感的依据",proof)
            temp=re.search(r"几[百千万](?:摄氏)?度",line)
            if temp and re.search("闪电|放电",line) and temp[0] not in basis:
                proof=evidence(cards,lambda s:"闪电" in s and "加热" in s and "空气" in s)
                warn("温度依据","本节引用未说明“"+temp[0]+"”的温度，请核对量值和单位或只描述受热过程",proof)
        if ION_MIX.search(line) and not NEGATED.search(line) and not line.endswith(("？","?")):
            proof=evidence(cards,lambda s:"海水" in line and "海水" in s and bool(PAIR.search(s)))
            warn("概念混淆","请区分化合物与组成它的离子，不能把化合物名称当作离子名称",proof)
        elif different_pair(line,basis):
            warn("成分不符","同一对象列出的两项与所引材料不同，请核对类别和名称")
        if ("热液喷口" in line and re.search(r"(?:增加|增大|提高)(?:了)?海水的?(?:咸度|盐度)",line)
                and not NEGATED.search(line) and not any("热液喷口" in s and
                re.search(r"咸度|盐度",s) for s in sentences(basis))):
            proof=evidence(cards,lambda s:"热液喷口" in s and "岩石" in s,1)
            warn("因果外推","引文未说明热液喷口会使海水整体盐度升高，请只写资料支持的物质交换",proof)
        if check_trend(line,basis):
            proof=None
            if (re.search(r"(?:海水|海洋|大海).{0,15}(?:咸|盐)|盐度|盐分浓度",line)
                    and not PLACE.search(line) and not re.search(r"局部|附近|蒸发|降水|降雨量|河口",line)):
                if part["role"]=="导语":
                    proof=evidence(cards,lambda s:"咸味" in s and "溶解" in s)
                else:
                    proof=evidence(cards,lambda s:"已有" in s and "盐" in s and "新增" in s,1)
            warn("趋势外推","请核对持续变化的说法，确认引文支持相同的对象和时间跨度",proof)
        for place in dict.fromkeys(PLACE.findall(line)):
            if place in ("一条河","另一条河","这条河","某条河","一座水库"):
                continue
            named=[s for s in sentences(basis) if place in s]
            dry=DRY.search(line)
            missing_cause=dry and not any(DRY.search(s) for s in named)
            if named and not missing_cause:
                continue
            proof=None
            if ("盐" in line or "咸" in line) and "蒸发" in line:
                proof=evidence(cards,lambda s:place in s and "蒸发" in s and "咸" in s)
            if not named and place.endswith(("江","河")) and "岩石" in line and "矿物" in line:
                proof=evidence(cards,lambda s:"河流" in s and "离子" in s and "海洋" in s,1)
            reason="" if named else f"所引资料未提到{place}，不能将一般规律直接套用到该地点"
            if missing_cause:
                reason+=("。" if reason else "")+f"未找到{place}“{dry[0]}”的依据"
            if not named and not proof:
                other=[f"E{c['id']}" for c in cards if place in c["brief"]]
                if other:
                    reason+="。可核对"+"、".join(other)+"中该地点的实际情况"
            warn("地点与依据",reason,proof)
    return issues


def propose(part, cards, issues):
    """生成可复核的候选，不更改原稿。只在有明确对应原句时缩小断言范围。"""
    text=part["text"]
    refs=list(part["refs"])
    changes=[]
    if not issues or not refs or not set(refs)<={c["id"] for c in cards}:
        return part,[]
    for item in issues:
        proof=item["evidence"]
        old=item["claim"]
        if not proof or item["field"]!="text" or text.count(old)!=1:
            continue
        new=proof["quote"]
        if item["kind"]=="概念混淆":
            # 两种离子被错写为一种化合物时，保留同一句中的其他成分。
            pair=PAIR.search(new)
            match=ION_MIX.search(old)
            if pair and match and match[0].startswith("两种离子"):
                new=old[:match.start()]+"两种离子是"+pair[1]+"和"+pair[2]+old[match.end():]
        elif item["kind"]=="趋势外推" and part["role"]=="导语":
            # 保留已经解释了过程的前半句，只删掉没有时间依据的推断。
            prefix=re.split(r"，(?:使得|使|让|所以|因此|从而)",old)[0]
            if prefix!=old and len(prefix)>=12 and not check_trend(prefix,""):
                new=prefix+"。"
            elif new in text.replace(old,""):
                continue
        elif (item["kind"]=="地点与依据" and part["role"]=="实例" and "岩石" in old
              and "河流" in new and "离子" in new):
            # 地名已失去依据时，连同紧随其后、指代同一例子的句子一起核对。
            for follow in sentences(text.split(old,1)[1]):
                if (not re.match(r"[^，。]{0,6}(?:这些|该地的|当地的)(?:岩石|矿物质|离子)",follow)
                        or re.search(r"\d",follow) or PLACE.search(follow) or not re.search("海洋|海水|河流",follow)):
                    break
                old+=follow
            if old not in text:
                continue
        if new==old or new in text.replace(old,""):
            continue
        if old==text and new==proof["quote"]:
            refs=[]
        text=text.replace(old,new,1)
        if proof["id"] not in refs:
            refs.append(proof["id"])
        changes.append(dict(before=old,after=new,source=proof["id"],kind=item["kind"]))
    candidate=dict(part,text=text,refs=refs)
    if not changes or not 20<=len(text)<=950 or inspect_section(candidate,cards):
        return part,[]
    return candidate,changes


def report(original, final, cards, revisions=(), *, preview=False):
    """展示实际采纳结果。离线预览只给建议，不把它计入模型审校记录。"""
    rows=[]
    local={c["role"] for turn in revisions for c in turn["corrections"] if c["role"] in turn["changed"]}
    for before,after in zip(original,final):
        found=inspect_section(before,cards)
        if not found:
            continue
        if preview:
            after,_=propose(before,cards,found)
        changed=after!=before
        if not changed or inspect_section(after,cards):
            state="仍需核对"
        elif preview:
            state="本地修订建议"
        elif before["role"] in local:
            state="依据摘述纠正，千问复核后采纳"
        else:
            state="千问退修后采纳"
        rows.append(dict(role=before["role"],findings=found,state=state,
                         after=after["text"] if changed else "",refs=after["refs"]))
    return rows
