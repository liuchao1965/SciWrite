"""在 SciWrite 根目录执行。只回显实际任务记录。浏览器限本地，禁止发起生成。"""
from pathlib import Path
import sys, json, threading, hashlib
from unittest.mock import patch
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path.cwd()/'src'))
from main import serve
base=Path(__file__).resolve().parent
def event(name):
 return json.loads((base/name).read_text(encoding='utf8'))
def screen(page,first,last,out):
 a=first.bounding_box()
 b=last.bounding_box()
 assert a['y']>=0 and b['y']+b['height']<=page.viewport_size["height"]
 page.screenshot(path=base/out,clip=dict(x=a['x'],y=a['y'],width=a['width'],height=b['y']+b['height']-a['y']))
def run():
 assert all(hashlib.sha256(Path(n).read_bytes()).hexdigest()==h for n,h in event("源码校验.json").items())
 srv=serve()
 threading.Thread(target=srv.serve_forever,daemon=True).start()
 url="http://"+srv.host+"/"
 try:
  with patch('main.run',side_effect=AssertionError("禁止发起新任务")) as starter,sync_playwright() as pw:
   browser=pw.chromium.launch(channel="msedge",headless=True,args=["--disable-background-networking"])
   p=browser.new_page(viewport=dict(width=937,height=1140),device_scale_factor=2)
   p.set_default_timeout(7000)
   p.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
   p.goto(url)
   p.locator("#question").wait_for()
   first=event("降雨雷声-191627.json")
   p.evaluate("r=>show(r)",first)
   head=p.locator("#view .intro")
   note=p.locator("#view > .callout").first
   assert first["task"]["title"] in head.inner_text() and first['status'] in head.inner_text()
   assert "394 字符" in head.inner_text() and "7 次" in head.inner_text()
   assert note.inner_text()==first['notes'][0]
   screen(p,head,note,"雷雨首次结果.png")
   for filename,start,end,out in [
     ("降雨雷声-191627.json",13,20,"雷雨协作.png"),
     ("电灯-191954.json",17,21,"电灯实测协作.png")]:
    r=event(filename)
    # 传入原始结果，直接打开工作室自身的运行记录视图。截图内容只来自该任务的 log。
    p.evaluate("async r=>{result=r;await dispatch('steps')}",r)
    rows=p.locator("#dialog .entry")
    assert rows.count()==len(r["log"])
    for i in range(start-1,end):
     row="".join(rows.nth(i).inner_text().split())
     expected="".join((str(i+1).zfill(2)+''.join(r['log'][i])).split())
     assert row==expected,(row,expected)
    rows.nth(start-1).evaluate("el=>el.scrollIntoView({block:'start',behavior:'instant'})")
    p.wait_for_timeout(300)
    top=rows.nth(start-1)
    last=rows.nth(end-1)
    assert top.bounding_box()['y']>p.locator('#dialog').bounding_box()['y']
    screen(p,top,last,out)
    p.evaluate("()=>dispatch('close')")
    print(filename,start,end,out)
   assert not starter.called and not srv.app.jobs
   browser.close()
 finally:
  srv.shutdown()
  srv.app.close()
  srv.server_close()
if __name__=="__main__":run()