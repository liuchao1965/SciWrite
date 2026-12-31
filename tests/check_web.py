"""真实本机 Web 操作，测试中禁止浏览器访问外站，所有页面从临时实例提供。"""
import argparse
import sys
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from main import serve

def browser_test():
    args=argparse.ArgumentParser()
    args.add_argument("--screenshots",action="store_true")
    save=args.parse_args().screenshots
    out=ROOT/"docs/screenshots"
    server=serve()
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base="http://"+server.host
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-background-networking'])
            c=b.new_context(viewport={"width":1366,"height":768})
            errors=[]
            p=c.new_page()
            p.set_default_timeout(4500)
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
            def act(cmd):
                p.locator(f'button[data-cmd="{cmd}"]').first.click()
            def see(txt):
                p.get_by_text(txt,exact=False).first.wait_for()
            def shot(tag):
                if save:
                    out.mkdir(exist_ok=True,parents=True)
                    p.screenshot(path=out/(tag+'.png'),full_page=True)
            def fits():
                assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            p.goto(base)
            see("运行对照")
            shot('home')
            p.locator('#online').check();act('start');see("本次使用的 API 密钥")
            act('close');assert not server.app.jobs
            p.locator('#online').uncheck()
            p.locator('#reader').select_option('高中生')
            act('memorize');see('已保存受众')
            p.reload();see("运行对照");assert p.locator('#reader').input_value()=='高中生'
            act('forget')
            act('topic:lab');act('start');see('逐句核查')
            assert p.locator('#manuscript .item').count()==4
            act('claim:1');see('10%');act('ver:1');see('核查通过')
            act('compare');assert p.locator('#dialog .changed').count()==3
            act('close');act('export');act('close')
            act('export')
            with p.expect_download() as event:
                act('download')
            assert '虚构教学数据' in event.value.path().read_text(encoding='utf8')
            p.locator('#home').click()
            act('topic:custom');act('mode:create')
            p.locator('#question').fill("两个实验各记录了什么？")
            p.locator('#excerpts').fill("样品甲的高度为 11 厘米。\n样品乙的高度为 20 厘米。")
            act('start');see('仅与输入材料一致')
            p.locator('#replay').click();act('load:oled');see('实测回放 · 当前未联网')
            act('claim:1');see("39%");shot("run")
            act('steps');see("选择来源");act('close')
            act('compare');see("最后一次核查")
            if save:p.locator('#dialog').screenshot(path=out/'compare.png')
            act('close')
            for topic in ['moon','mars','mercury','create']:
                p.locator('#replay').click()
                act('load:'+topic);p.locator('dialog').wait_for(state='hidden')
                assert p.locator('#manuscript .item').count()==3
            act('export');see('深色模式真的能省电');act('close')
            for w in [1366,1024,800,390,320]:
                p.set_viewport_size({'width':w,'height':790})
                p.locator('#home').click();see('写作任务');fits()
                p.locator('#replay').click();act('load:mars');see('逐句核查');fits()
                act('claim:1');see("计时单位");fits()
                if w==390:shot("mobile")
            print('UI tests passed',len(errors),'script errors',errors)
            assert not errors
            b.close()
    finally:
        server.shutdown()
        server.server_close()
        server.app.close()
if __name__=="__main__":
    browser_test()
