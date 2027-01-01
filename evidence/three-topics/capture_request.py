"""从 SciWrite 根目录调用本文件。只在一次性本机服务上核对发出前的请求字段。"""
import json, sys, threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path.cwd()/'src'))
from main import serve
def capture():
    info={}
    srv=serve()
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    base="http://"+srv.host
    def redact(route):
        d=route.request.post_data_json
        assert d["action"]=="start"
        keys="action mode direct question reader length live online consent rounds supplement allowReference".split()
        info.update({k:d[k] for k in keys})
        route.fulfill(status=400,json={"error":"仅核对请求，未启动任务。"})
    try:
        with patch("main.run",side_effect=AssertionError("禁止发起在线任务")) as job, sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True,args=["--disable-background-networking"])
            p=browser.new_page()
            p.set_default_timeout(6000)
            p.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
            p.goto(base)
            p.locator('#question').fill("海水为什么是咸的？")
            p.locator('button[data-cmd="ask"]').first.click()
            p.locator('#askKey').fill('offline-placeholder')
            p.route(base+'/api',redact)
            with p.expect_response(base+'/api'):
                p.locator('button[data-cmd="writeQuestion"]').first.click()
            assert not srv.app.jobs and not job.called
            assert info['question']=="海水为什么是咸的？" and info['direct']
            browser.close()
            return {"method":"POST","path":"/api","fields":info,"started":False,"model_calls":0}
    finally:
        srv.shutdown()
        srv.app.close()
        srv.server_close()
if __name__=='__main__':
    print(json.dumps(capture(),ensure_ascii=False,indent=2))
