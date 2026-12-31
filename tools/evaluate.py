"""用独立标注文件核对固定快照。遇到其他输入或版本直接停止，不沿用旧评分。"""
import json
from pathlib import Path
from collections import Counter

D=Path(__file__).resolve().parents[1]/"evidence"

def stats():
    annotations=json.loads((D/"review.json").read_text(encoding="utf8"))
    rows=[]
    for name in ("oled","mars","moon","mercury"):
        r=json.loads((D/(name+".json")).read_text(encoding="utf8"))
        gold=annotations[name]
        A,B=r["versions"][0],r["versions"][-1]
        for label,v in (("A",A),("B",B)):
            if v["lines"]!=gold[label]["lines"] or len(v["checks"])!=len(gold[label]["labels"]):
                raise ValueError("记录已改变，必须重新逐条标注。")
        true=gold["A"]["labels"]
        flags=[c["code"] for c in A["checks"]]
        actual=list(zip(true,flags))
        rows.append(dict(name=name,problems=sum(t!="S" for t in true),
            hit=sum(t!="S" and x in ("U","C") for t,x in actual),
            false=sum(t=="S" and x!="S" for t,x in actual),
            A=Counter(true),B=Counter(gold["B"]["labels"]),calls=r["calls"],seconds=r["seconds"]))
    return rows

if __name__=="__main__":
    rows=stats()
    for x in rows:
        print(x["name"],"A",dict(x["A"]),"B",dict(x["B"]),"检出",x["hit"],"/",x["problems"],"误报",x["false"])
    main=rows[:3]
    print("主对照 3 题",sum(x["calls"] for x in main),"次请求",round(sum(x["seconds"] for x in main),2),"秒")
    print("水星另计。标注依据及局限见 docs/03-实测与复核.md。")
