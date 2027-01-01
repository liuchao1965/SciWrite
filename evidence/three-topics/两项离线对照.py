"""离线对照。以独立检索结果验证并列问题，以预设回复验证参考稿授权。"""
import sys,json
from pathlib import Path
from unittest.mock import Mock,patch
from copy import deepcopy
sys.path[:0]=[str(Path.cwd()/"src"),str(Path.cwd()/"tests")]
from article import select_sources,compose,markdown
from review import assess
from provider import Qwen
from test_revision import reply
from test_joint_topics import sections
from test_reference_draft import lamp_lookup,lamp_draft,SEARCH
base=Path(__file__).resolve().parent
def run():
    lookup=json.loads((base/"三题检索记录.json").read_text(encoding="utf-8"))
    record=lookup["rows"][1]
    task=dict(title=record["question"],reader="普通读者",length=500)
    rain=record["components"]["降雨的形成"][0]
    thunder=record["components"]["雷声的产生"][0]
    cards=record["cards"]
    answers=[dict(focus=task['title'],keep=ids) for ids in [[thunder],sorted([rain,thunder])]]
    post=Mock(side_effect=[reply(row) for row in answers])
    with patch("provider.time.sleep"):
        chosen=select_sources(task,cards,Qwen("mock",post),lambda *args:None)
    msg=post.call_args_list[1].kwargs['json']['messages'][-1]['content']
    assert '降雨的形成' in msg and len(chosen)==2
    parts=deepcopy(sections())
    for p in parts: p["refs"]=[thunder]
    cases=[]
    for phase in ("仅解释打雷","补上降雨解释但缺少对应引用","补上降雨解释及对应引用"):
        if phase.startswith("补上降雨解释但"):
            parts[1]['text']+=next(c["brief"] for c in cards if c["id"]==rain)
        if phase.endswith("及对应引用"):
            parts[1]['refs']=sorted([rain,thunder])
        outcome=assess(task,parts,cards)
        cases.append(dict(case=phase,part=deepcopy(parts[1]),topic=outcome['topic'],coverage=outcome['metrics'][0]['detail']))
    assert [e["topic"].get("gaps",[]) for e in cases]==[["降雨的形成"],["降雨的形成"],[]]
    assert [e["topic"]["score"] for e in cases]==[0,50,100]
    lamp=[]
    for allow in [False,True]:
        post=Mock(side_effect=[reply(o) for o in SEARCH+[lamp_draft()]])
        try:
            with patch("provider.time.sleep"):
                r=compose(lookup["rows"][2]["question"],"普通读者",500,direct=True,live=True,rounds=1,
                    model=Qwen("mock",post),consent=True,supplement=True,allow_reference=allow,get=lamp_lookup)
        except ValueError as err:
            assert not allow and post.call_count==3 and "停止写作" in str(err)
            lamp.append(dict(allow=allow,simulated_requests=post.call_count,status="停止写作",sections=0))
        else:
            text=markdown(r)
            assert allow and r["referenceDraft"] and post.call_count==4 and len(r["parts"])==5
            assert "待核实" in text and "〔E" not in text and "综合评价暂不评分" in text and "## 综合评价" not in text and not any(p["refs"] for p in r["parts"]) and 'total' not in r['quality']
            lamp.append(dict(allow=allow,simulated_requests=post.call_count,status=r["status"],sections=len(r["parts"]),
                             references=[p["refs"] for p in r["parts"]],metrics=[m["label"] for m in r["quality"]["metrics"]],
                             export_label="待核实",contains_total=False))
    return dict(model_calls=0,notes="全部模型回复均为模拟。并列题用归档的三题检索记录，电灯题使用固定检索响应。以下请求计数仅为模拟次数。",
        joint=dict(task=task,selection_attempts=[e['keep'] for e in answers],feedback=msg,cases=cases),
        lamp=dict(question=lookup["rows"][2]["question"],cases=lamp))
if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))