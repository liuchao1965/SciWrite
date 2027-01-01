"""对在线任务保存的实例节做原样回查和两项对照，不改动在线稿。"""
import sys,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'src'))
from factcheck import inspect_section
from research import component_sources
from review import assess
base=Path(__file__).resolve().parent
def run():
    path=base/'降雨雷声-191627.json'
    r=json.loads(path.read_text(encoding="utf8"))
    q=assess(r['task'],r['parts'],r['cards'],r['judgments'])
    assert q==r["quality"]
    part=next(p for p in r["parts"] if p["role"]=="实例")
    ref=next(c for c in r["cards"] if c["id"]==1)
    quote='距离近的那一段产生的声音先到，较远部分的声音随后传来，雷声就可能持续一段时间。'
    assert quote in ref['brief'] and "较近的部分首先产生雷声" in part["text"]
    rows=[]
    for name,text in (("实际保留稿",part["text"]),("构造的先受热错误句","距离近的部分先受热膨胀，随后远处的部分受热膨胀。"),("材料 E1 原句",quote)):
        flags=inspect_section(dict(part,text=text),r["cards"])
        rows.append(dict(case=name,text=text,flags=[item["kind"] for item in flags]))
    return dict(model_calls=0,file=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        comparison="固定同一批材料与实例节引用，仅在内存中替换文字。第一行没有触发警告，但原资料仅支持到达的先后。",
        sources=component_sources(r["task"]["title"],r["cards"]),same_assessment=True,checks=rows)
if __name__=="__main__": print(json.dumps(run(),ensure_ascii=False,indent=2))