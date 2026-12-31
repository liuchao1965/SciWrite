"""用相同的公开样例重复实验。新结果保存在本地独立目录，不覆盖随附记录。"""
from pathlib import Path
from datetime import datetime
import os
import argparse
import sys
import json
from getpass import getpass
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from studio import run
from provider import Qwen,MODEL

def experiment(name,model,show=None):
    args=dict(model=model,reader="大学生",mode="study",consent=True,observer=show)
    if name=="mercury":
        other=json.loads((ROOT/"data/transfer.json").read_text(encoding="utf8"))
        return run(**args,**{k:other[k] for k in ("question","excerpts","draft")})
    if name=="create":
        args["mode"]="create"
        name="oled"
    return run(key=name,live=True,**args)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--online",action="store_true",help="向硅基流动发送预置的公开内容与稿件，核对公开页面")
    p.add_argument("--key-file",type=Path)
    p.add_argument("--case",choices=["mars","moon","oled","create","mercury","all"],default="all")
    a=p.parse_args()
    names=["mars","moon","oled","create","mercury"] if a.case=="all" else [a.case]
    if a.online:
        key=a.key_file.read_text(encoding="utf-8-sig").strip() if a.key_file else os.getenv("SILICONFLOW_API_KEY") or getpass("API Key: ")
        output=ROOT/".runs"/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output.mkdir(parents=True)
        print(MODEL,output.name)
    for name in names:
        if a.online:
            r=experiment(name,Qwen(key),lambda row:print(*row,flush=True))
            (output/(name+".json")).write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf8")
        else:
            r=json.loads((ROOT/"evidence"/(name+".json")).read_text(encoding="utf8"))
        print(name,"本次实验" if a.online else "历史回放",r["status"],r["calls"],"次模型请求",r["seconds"],"秒")
        for i,v in enumerate(r["versions"]):
            print("轮次",i+1," ".join(x["code"] for x in v["checks"]))
