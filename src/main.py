"""本地科普工作室。运行 python src/main.py，使用联网功能时查看发送内容并授权本次任务。"""
import argparse
import json
import os
import secrets
import sys
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from repository import ROOT, Store, LIB, AUDIENCES
from studio import run, export_md
from provider import Qwen, MODEL, Unavailable
from research import suggest_title, catalog, profile_for, query_plan, local_pack, related_pack
from review import assess
from factcheck import report
from urllib.parse import urlsplit

STATIC={"/":("index.html","text/html"),"/ui.js":("ui.js","application/javascript"),
        "/article.js":("article.js","application/javascript"),"/ui.css":("ui.css","text/css")}
REPLAYS={"oled":"深色模式 · 固定稿对照","mars":"火星 · 固定稿对照","moon":"月球 · 固定稿对照","create":"深色模式 · 从提纲创作","mercury":"水星 · 自备摘录独立检查"}


class Studio:
    def __init__(self, store, key=""):
        self.store=store
        self.key=key
        self.jobs={}
        self.lock=threading.Lock()
        self.pool=ThreadPoolExecutor(max_workers=1)

    def handle(self,d):
        with self.lock:
            return self.dispatch(d)

    def dispatch(self,d):
        name=d["action"]
        if name=="config":
            return {"library":LIB,"articles":catalog(),"readers":AUDIENCES,"reader":self.store.reader(),
                    "model":MODEL,"configured":bool(self.key),"researchV2":True,"autoRevision":True,"partialReplay":True,"direct":True,
                    "factCase":(ROOT/"data/factcheck_case.json").is_file(),"reviewVersion":3,"referenceDraft":True,
                    "replays":{k:v for k,v in REPLAYS.items() if (ROOT/"evidence"/(k+".json")).is_file()}}
        if name=="remember":
            return {"reader":self.store.remember(d["reader"])}
        if name=="plan":
            question=d["question"].strip()
            if len(question)>100:
                raise ValueError("请缩短选题。")
            original=question
            question=suggest_title(question)
            profile=profile_for(question)
            return {"suggestion":question if question!=original else "",
                    "sites":[urlsplit(p["url"]).hostname for p in profile["pages"]] if profile else [],
                    "focus":profile["name"] if profile else "",
                    "subqueries":{t["name"]:t["queries"] for t in (profile or {}).get("components",[])},
                    "queries":query_plan(question,local_pack(question) or related_pack(question))}
        if name=="replay":
            k=d["key"]
            if k=="facts":
                # 只重查归档实测稿及其三份资料，不接收浏览器传入的稿件或模型判断。
                case=json.loads((ROOT/"data/factcheck_case.json").read_text(encoding="utf-8"))
                case["factReview"]=report(case["parts"],case["parts"],case["cards"],preview=True)
                return case
            if k in ("salt","salt_partial"):
                filename="salt_review.json" if k=="salt" else "salt_partial.json"
                data=json.loads((ROOT/"data"/filename).read_text(encoding="utf-8"))
                data["quality"]=assess(data["task"],data["parts"],data["cards"],data["judgments"])
                data["replay"]=True
                return self.store.read(self.store.save(data))
            if k not in REPLAYS:raise ValueError("未知记录。")
            data=json.loads((ROOT/"evidence"/(k+".json")).read_text(encoding="utf-8"))
            data["replay"]=True
            return self.store.read(self.store.save(data))
        if name=="export":
            if d.get("confirmed") is not True:raise ValueError("请先确认导出。")
            return {"text":export_md(self.store.read(d["rid"]))}
        if name=="status":
            item=self.jobs.get(d["job"])
            if not item:raise ValueError("任务已结束，请重新开始。")
            future,log=item
            if not future.done():return {"steps":log[:],"busy":True}
            del self.jobs[d["job"]]
            result=future.result()
            return self.store.read(self.store.save(result))
        if name!="start":raise ValueError("无效操作。")
        if any(not t[0].done() for t in self.jobs.values()):raise ValueError("已有任务运行，请稍后再试。")
        while len(self.jobs)>=8:self.jobs.pop(next(iter(self.jobs)))
        online=d.get("online") is True
        live=d.get("live") is True
        if (online or live) and d.get("consent") is not True:raise ValueError("需要本轮授权。")
        if d.get("key")=="lab" and (live or online):raise ValueError("虚构样例仅供本机演练。")
        model=Qwen(self.key or d.get("password","")) if online else None
        args={k:d[k] for k in ("key","question","reader","length","mode","excerpts","draft","limit") if k in d}
        if d.get("mode")=="article":
            args.update(direct=d.get("direct",False),rounds=d.get("rounds",0),supplement=d.get("supplement",False),
                        revise_only=d.get("reviseOnly",False),allow_reference=d.get("allowReference",False))
        if "sourceRid" in d:
            if d.get("mode")!="article" or not online or live:
                raise ValueError("复用资料需要单独授权千问，不能同时重新检索。")
            args["snapshot"]=self.store.read(d["sourceRid"])
        log=[]
        jid=secrets.token_hex(14)
        f=self.pool.submit(run,**args,live=live,model=model,consent=d.get("consent") is True,observer=log.append)
        self.jobs[jid]=(f,log)
        return {"job":jid}

    def close(self):
        self.pool.shutdown(wait=True)
        self.store.db.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,code,data,kind="application/json"):
        if not isinstance(data,bytes):
            data=json.dumps(data,ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; base-uri 'none'; object-src 'none'; "
                         "frame-ancestors 'none'; form-action 'none'; style-src 'self' 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=="/favicon.ico":return self.reply(204,b"")
        if self.path not in STATIC or self.headers.get("Host")!=self.server.host:
            return self.reply(404,{})
        file,mime=STATIC[self.path]
        content=(ROOT/"src/web"/file).read_bytes().replace(b"__SESSION__",self.server.token.encode())
        self.reply(200,content,mime)

    def do_POST(self):
        if (self.path!="/api" or self.headers.get("Host")!=self.server.host or
            self.headers.get("Origin")!="http://"+self.server.host or
            self.headers.get("X-Studio")!=self.server.token or self.headers.get_content_type()!="application/json"):
            return self.reply(403,{"error":"会话过期，请刷新页面。"})
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<24000:raise ValueError("请求过长。")
            d=json.loads(self.rfile.read(n))
            result=self.server.app.handle(d)
            self.reply(200,result)
        except (ValueError,Unavailable) as e:
            self.reply(400,{"error":str(e)[:140]})
        except (KeyError,TypeError,AttributeError,IndexError):
            self.reply(400,{"error":"字段不完整，请检查输入。"})
        except Exception:
            self.reply(500,{"error":"运行中断，当前任务未完成。"})

def serve(port=0,store=None,key=""):
    srv=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    srv.host="127.0.0.1:"+str(srv.server_port)
    srv.token=secrets.token_hex(24)
    srv.app=Studio(store or Store(),key)
    return srv

def start():
    a=argparse.ArgumentParser()
    a.add_argument("--port",type=int,default=0)
    a.add_argument("--no-browser",action="store_true")
    a.add_argument("--key-file",type=Path,help="可选，本机单行密钥文本路径，不要放在仓库内")
    a.add_argument("--temporary",action="store_true")
    args=a.parse_args()
    key=os.getenv("SILICONFLOW_API_KEY","")
    if args.key_file:
        try:
            key=args.key_file.read_text(encoding="utf-8-sig").strip()
        except (OSError,UnicodeError):
            sys.exit("密钥文件读取失败。")
    store=Store() if args.temporary else Store(ROOT/".reader.sqlite")
    srv=serve(args.port,store,key)
    url="http://"+srv.host+"/"
    print("SciWrite",url," Ctrl+C 退出。",flush=True)
    if not args.no_browser:webbrowser.open(url)
    try:srv.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        srv.server_close()
        srv.app.close()

if __name__=="__main__":
    start()
