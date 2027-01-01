"""在 SciWrite 根目录运行本脚本。只读原始导出文件，仅在内存里构造对照。"""
from pathlib import Path
import sys, re, json, hashlib
sys.path.insert(0,str(Path.cwd()/'src'))
from factcheck import inspect_section, PUBLIC
def cases():
    md=Path(__file__).resolve().with_name("SciWrite-article-68f197a.md")
    original=md.read_text(encoding="utf-8")
    final=original.split("## 参考资料与摘述")[0]
    instance=final.split("## 河流如何将盐分带入海洋\n\n")[1].split(" 〔待补引用〕")[0]
    instance=instance.replace(r"\[","[").replace(r"\]","]")
    cards=[dict(id=int(i),url=url,brief=brief,kind=PUBLIC) for i,url,brief in
           re.findall(r"\*\*E(\d+)\*\*.*?\[查看来源\]\((https?://[^\)]+)\)\n\n([^\n]+)",original)]
    assert len(cards)==3 and "长江" in instance and not any("长江" in c["brief"] for c in cards)
    example="落在陆地上的雨水呈弱酸性，侵蚀岩石时会释放出离子。溪流和河流把这些离子带进海洋。"
    assert example in cards[0]["brief"]
    rows=[]
    for label,s,refs,expected in [
        ("导出原句",instance,[],2),
        ("只给原句补上 E1",instance,[1],2),
        ("用 E1 中的一般过程替换原句",example,[1],0)]:
        part=dict(role="实例",heading="河流如何将盐分带入海洋",text=s,refs=refs)
        findings=inspect_section(part,cards)
        count=sum(x["kind"]=="地点与依据" for x in findings)
        rows.append(dict(case=label,part=part,expected=expected,observed=count,issues=findings))
        assert count==expected
    return dict(source=md.name,sha256=hashlib.sha256(md.read_bytes()).hexdigest(),model_calls=0,
                conditions="保留稿的三条摘述不变。后两行为人工设计的对照，未写回原稿。",comparison=rows)
if __name__=="__main__":
    print(json.dumps(cases(),ensure_ascii=False,indent=2))
