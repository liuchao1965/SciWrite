"""在 SciWrite 根目录执行 python <本文件路径> --live。只访问公开来源，不调用千问。"""
import json, sys, hashlib, platform
from collections import Counter
from pathlib import Path
from datetime import datetime
from time import monotonic
if __name__ != "__main__" or sys.argv[1:] != ["--live"]:
    raise SystemExit("在 SciWrite 根目录运行本脚本，加 --live 复测公开检索。")
base = Path(__file__).resolve().parent
manifest = json.loads((base/'源码校验.json').read_text(encoding="utf-8"))
delta=[p for p,h in manifest.items() if not Path(p).is_file() or hashlib.sha256(Path(p).read_bytes()).hexdigest()!=h]
if delta: raise SystemExit("本机源码与实验版本不同，请检查文件 "+str(delta))
sys.path.insert(0,str(Path.cwd()/'src'))
from research import collect,local_pack,related_pack,component_sources
questions=[("海水为什么是咸的？","",""),("为什么会下雨打雷？","",""),
           ("电灯为什么会发光？","light bulb emission","electric lighting")]
now=lambda:datetime.now().isoformat(timespec='seconds')
result=dict(start=now(),code_sha256=hashlib.sha256((base/'源码校验.json').read_bytes()).hexdigest(),
            python=platform.python_version(),live=True,direct=True,model_calls=0,rows=[])
for q,en,alt in questions:
    log=[]
    t=monotonic()
    pack=local_pack(q) or related_pack(q)
    cards,n=collect(q,pack,[],True,lambda *args:log.append(args),direct=True,english=en,alternate=alt)
    row=dict(question=q,english=en,alternate=alt,at=now(),seconds=round(monotonic()-t,2),fetched=n,
             kinds=dict(Counter(c["kind"] for c in cards)),components=component_sources(q,cards),cards=cards,log=log)
    print(q,n,row['kinds'],row['components'],row['seconds'],flush=True)
    result["rows"].append(row)
result["end"]=now()
out=base/("三题检索-"+datetime.now().strftime("%Y%m%d-%H%M%S")+".json")
with out.open("x",encoding="utf-8") as f: json.dump(result,f,ensure_ascii=False,indent=2)
print(out.name)