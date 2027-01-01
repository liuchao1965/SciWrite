"""真实本机 Web 操作，测试中禁止浏览器访问外站，所有页面从临时实例提供。"""
import argparse
from copy import deepcopy
import sys
import threading
from unittest.mock import Mock, patch
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from main import serve
from provider import Qwen
from test_revision import reply, EDIT, REVIEW, WITH_EXTRA, named_reviews
from test_retrieval import pages_only, QUESTION
from test_factcheck import PARTS
from test_reselection import BLUE, PAGES as BLUE_PAGES, REJECT, ACCEPT, page_lookup, article_rows
from test_reference_draft import LAMP, SEARCH, lamp_draft, lamp_lookup
from research import collect, supplement

def check_consent(page,base):
    """只记录发给本机的启动请求，拦截后模拟失败，绝不调用资料网站或模型。"""
    sent=[]
    def intercept(route):
        data=route.request.post_data_json
        if data["action"]!="start":
            return route.continue_()
        sent.append(data)
        route.fulfill(status=400,json={"error":f"测试已拦截第 {len(sent)} 次启动"})

    start=page.locator("#start")
    live,online,key=[page.locator("#"+i) for i in ("live","online","key")]
    preview=page.locator("#preview")
    details=page.locator("#sendDetails summary")
    page.route(base+"/api",intercept)
    try:
        expect(page.locator("#scope")).to_be_hidden()
        online.check()
        expect(start).to_have_text("同意并运行对照 →")
        expect(page.locator("#dialog")).to_be_hidden()
        start.click()
        expect(page.locator("#error")).to_contain_text("请填写")
        expect(key).to_be_focused()
        key.fill("dummy-for-local-test")
        details.click()
        expect(preview).to_contain_text("80% 至 90%")
        expect(preview).not_to_contain_text("dummy-for-local-test")
        page.locator("#draft").fill("第一段。\n第二段。\n第三段。")
        expect(preview).to_contain_text("第二段。")
        expect(preview).not_to_contain_text("80% 至 90%")
        live.check()
        expect(preview).to_contain_text("engineering.purdue.edu")
        page.locator('[data-cmd="offline"]').click()
        assert not sent and not live.is_checked() and not online.is_checked()
        expect(key).to_have_value("")
        expect(start).to_have_text("运行对照 →")
        expect(page.locator("#scope")).to_be_hidden()

        live.check()
        # 未经界面展示的联网选项不能沿用当前按钮的授权。
        online.evaluate("el=>el.checked=true")
        start.click()
        expect(page.locator("#error")).to_contain_text("联网选项已变化")
        assert not sent
        online.uncheck()
        details.click()
        expect(preview).to_contain_text("engineering.purdue.edu")
        expect(preview).not_to_contain_text("第二段。")
        expect(key).to_be_hidden()
        start.click()
        expect(page.locator("#error")).to_contain_text("第 1 次启动")
        assert sent[0]["live"] and not sent[0]["online"] and "password" not in sent[0]
        online.check()
        key.fill("dummy-for-local-test")
        start.click()
        expect(page.locator("#error")).to_contain_text("第 2 次启动")
        assert sent[1]["live"] and sent[1]["online"] and sent[1]["password"]=="dummy-for-local-test"
        expect(key).to_have_value("")
        page.locator('[data-cmd="topic:custom"]').click()
        assert not live.is_checked() and not online.is_checked()
        page.locator('#tools').click()
        page.locator('[data-cmd="mode:create"]').click()
        page.locator("#question").fill("两组数据有什么区别？")
        page.locator("#excerpts").fill("甲组含有 <b> 甲样本。\n乙组含有乙样本。")
        online.check()
        details.click()
        expect(preview).to_contain_text("<b> 甲样本")
        expect(preview.locator("b")).to_have_count(0)
        expect(preview).to_contain_text("两组数据有什么区别？")
        expect(preview).not_to_contain_text("第二段。")
        expect(start).to_have_text("同意并开始创作 →")
        key.fill("dummy-for-local-test")
        start.click()
        expect(page.locator("#error")).to_contain_text("第 3 次启动")
        assert sent[2]["online"] and not sent[2]["live"] and "draft" not in sent[2]
        assert len(sent)==3 and all(x["consent"] is True for x in sent)
    finally:
        page.unroute(base+"/api",intercept)
        page.reload()
        page.locator('#tools').click()
        page.locator('[data-cmd="mode:study"]').click()

def browser_test():
    args=argparse.ArgumentParser()
    args.add_argument("--screenshots",action="store_true")
    args.add_argument("--channel",choices=("chrome","msedge"),default="chrome")
    options=args.parse_args()
    save=options.screenshots
    out=ROOT/"docs/screenshots"
    server=serve()
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base="http://"+server.host
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(channel=options.channel,headless=True,args=['--disable-background-networking'])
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
            def tool(mode):
                p.locator('#tools').click()
                act('mode:'+mode)
            p.goto(base)
            see('开始创作')
            expect(p.locator('main input')).to_have_count(1)
            expect(p.locator('main textarea,main select,#modes')).to_have_count(0)
            expect(p.locator('.examples button')).to_have_count(3)
            p.locator('#question').fill("为什么会下雨打雷")
            act('ask')
            expect(p.locator('#askPlan')).to_contain_text('雷声的产生')
            expect(p.locator('#askPlan')).to_contain_text('降雨的形成')
            act('close')
            def old_plan(route):
                if route.request.post_data_json.get("action")=="plan":
                    return route.fulfill(json={"focus":"雷声的产生","queries":[],"sites":[]})
                return route.continue_()
            p.route(base+"/api",old_plan)
            act('ask')
            expect(p.locator('#askPlan')).to_contain_text('旧版工作室')
            expect(p.locator('#askPlan')).to_contain_text('只识别到「雷声的产生」')
            act('close')
            p.unroute(base+"/api",old_plan)
            assert not server.app.jobs
            p.locator('#question').fill("为什么船能附在水上")
            act('ask')
            expect(p.locator('#askScope h3')).to_have_text("为什么船能浮在水上")
            expect(p.locator('#askScope')).to_contain_text("OpenStax")
            p.locator('#useCorrection').uncheck()
            expect(p.locator('#askScope h3')).to_have_text("为什么船能附在水上")
            p.locator('#useCorrection').check()
            p.locator('#askKey').fill('only-for-this-test')
            sent=[]
            def stop_before_start(route):
                sent.append(route.request.post_data_json)
                route.fulfill(status=400,json={"error":"已拦截创作测试"})
            p.route(base+"/api",stop_before_start)
            act('writeQuestion')
            expect(p.locator('#askStatus')).to_contain_text("已拦截创作测试")
            assert len(sent)==1 and sent[0]["question"]=="为什么船能浮在水上"
            p.unroute(base+"/api",stop_before_start)
            assert not server.app.jobs
            p.locator('#replay').click();act('load:facts')
            see("发现 6 处需要核对的说法")
            expect(p.locator('.factCase .factRow')).to_have_count(5)
            expect(p.locator('.factAnswer').nth(1)).to_contain_text('氯离子和钠离子')
            expect(p.locator('.factAnswer').nth(2)).not_to_contain_text('长江')
            expect(p.locator('.factAnswer').nth(3)).to_contain_text('E3')
            expect(p.locator('.factCase')).to_contain_text('尚未经千问复核')
            for w in (320,390,800,1366):
                p.set_viewport_size({'width':w,'height':768});fits()
            act('source:3')
            expect(p.locator('#dialog')).to_contain_text('NASA')
            expect(p.locator('#dialog')).to_contain_text('原稿引用　未引用')
            expect(p.locator('#dialog')).to_contain_text('修订建议引用　辨析')
            act('close')
            assert not server.app.jobs
            p.locator('#home').click()
            for w in (320,390,800,1366):
                p.set_viewport_size({'width':w,'height':768});fits()
            act('example:1')
            expect(p.locator('#question')).to_have_value('为什么天空是蓝色的？')
            p.locator('#question').fill(QUESTION)
            p.locator('#question').press('Enter')
            see('确认本次创作')
            expect(p.locator('#askPlan')).to_have_count(0)
            expect(p.locator('#askScope')).to_contain_text(QUESTION)
            expect(p.locator('#askScope')).to_contain_text('14 次')
            p.locator('#askKey').fill('will-not-send')
            act('close')
            expect(p.locator('#askKey')).to_have_count(0)
            assert not server.app.jobs
            act('ask');act('writeQuestion');see('请填写本次使用的密钥')
            expect(p.locator('#allowReference')).to_be_checked()
            p.locator('#allowReference').uncheck()
            p.locator('#askKey').fill('local-failure-test')
            with patch("article.collect",return_value=([],0)),patch("provider.httpx.post",side_effect=AssertionError):
                act("writeQuestion")
                expect(p.locator('#askStatus')).to_contain_text("没找到能回答这个问题的资料")
            expect(p.locator('#question')).to_have_value(QUESTION)
            expect(p.locator('#start')).to_be_enabled()
            p.locator('#question').fill(LAMP)
            act('ask')
            expect(p.locator('#allowReference')).to_be_checked()
            p.locator('#askKey').fill('local-draft-test')
            post=Mock(side_effect=[reply(item) for item in SEARCH+[lamp_draft()]])
            def lamp_collect(q,pack,excerpts,live,trace,get,**opts):
                assert q==LAMP and live and opts["direct"]
                return collect(q,pack,excerpts,live,trace,lamp_lookup,**opts)
            with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)),patch("article.collect",side_effect=lamp_collect):
                act("writeQuestion")
                expect(p.locator("#referenceNotice")).to_contain_text("未经外部资料核实")
                assert post.call_count==4
            expect(p.locator('#story section')).to_have_count(5)
            expect(p.locator('#story')).to_contain_text('白炽灯')
            expect(p.locator('#quality')).to_contain_text('建议核实的问题')
            expect(p.locator('#quality')).to_contain_text('暂不评分')
            expect(p.locator('.cite,#bibliography,#quality progress,[data-cmd="useSources"]')).to_have_count(0)
            for w in (320,390,800,1366):
                p.set_viewport_size({'width':w,'height':768});fits()
            act('steps')
            expect(p.locator('#dialog')).to_contain_text('改写待核实参考稿')
            act('close');act("articleExport")
            expect(p.locator('#dialog')).to_contain_text('待核实')
            with p.expect_download() as pending:
                act("download")
            document=Path(pending.value.path()).read_text(encoding='utf-8')
            assert "待核实" in pending.value.suggested_filename and "千问参考稿 · 待核实" in document
            assert "白炽灯" in document and "〔E" not in document and "local-draft-test" not in document
            p.locator('#home').click()
            p.locator('#question').fill(QUESTION)
            act('ask')
            expect(p.locator('#askKey')).to_have_value("")
            p.locator('#askKey').fill('only-for-this-test')
            post=Mock(side_effect=[reply(row) for row in (dict(focus='海水盐分来源',keep=[1,2]),
                     dict(sections=EDIT[:2]),dict(sections=EDIT[2:]),REVIEW)])
            def collect_local(q,pack,excerpts,live,trace,get,**opts):
                assert q==QUESTION and live and not excerpts and opts["direct"]
                return collect(q,pack,excerpts,live,trace,pages_only,**opts)
            with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)),patch("article.collect",side_effect=collect_local),patch("revision.supplement",side_effect=AssertionError):
                act("writeQuestion");see("千问创作")
                assert post.call_count==4
            expect(p.locator('#story section')).to_have_count(5)
            expect(p.locator('#story')).to_contain_text('岩石')
            expect(p.locator('#story')).to_contain_text('斯克里普斯')
            expect(p.locator('[data-cmd="editArticle"]')).to_be_hidden()
            expect(p.locator('[data-cmd="articleExport"]')).to_be_visible()
            expect(p.locator('[data-cmd="steps"]')).to_have_text('查看智能体协作过程')
            act("steps")
            for role in ('策划','检索编辑','撰稿','审校','评价'):
                expect(p.locator('#dialog')).to_contain_text(role)
            act('close')
            p.locator('#home').click()
            p.locator('#question').fill(QUESTION)
            act('ask');p.locator('#askKey').fill('only-for-this-test')
            post=Mock(side_effect=[reply(row) for row in (dict(focus='盐分来源',keep=[1,2]),
                 dict(sections=PARTS[:2]),dict(sections=PARTS[2:]),REVIEW,dict(sections=PARTS),REVIEW)])
            def local_extra(q,cards,focus,trace,get):
                return supplement(q,cards,focus,trace,pages_only)
            with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)),patch("article.collect",side_effect=collect_local),patch("revision.supplement",side_effect=local_extra):
                act("writeQuestion");see("千问退修稿")
                assert post.call_count==6
            p.locator('.factPanel>summary').click()
            expect(p.locator('.factPanel .factRow')).to_have_count(5)
            expect(p.locator('.factPanel')).to_contain_text('千问复核后采纳')
            expect(p.locator('#story .textblock').nth(1)).to_contain_text('氯离子和钠离子')
            expect(p.locator('#story .textblock').nth(2)).not_to_contain_text('长江')
            expect(p.locator('#story .textblock').nth(3)).to_contain_text('E3')
            for w in (320,390,800,1366):
                p.set_viewport_size({'width':w,'height':768});fits()
            # 首批全部否决后，原题不变，补查和重选均在同一次授权中完成。
            def blue_collect(q,pack,excerpts,live,trace,get,**opts):
                assert q==BLUE and pack is None and opts["direct"]
                return collect(q,pack,excerpts,live,trace,page_lookup,**opts)
            def blue_extra(q,cards,focus,trace,get,**opts):
                return supplement(q,cards,focus,trace,page_lookup,**opts)
            p.locator('#home').click()
            p.locator('#question').fill(BLUE)
            rows=article_rows()
            for answers in ([REJECT,REJECT],[REJECT,ACCEPT,dict(sections=rows[:2]),dict(sections=rows[2:]),REVIEW]):
                act("ask")
                if len(answers)==2:
                    p.locator('#allowReference').uncheck()
                expect(p.locator('#askScope')).to_contain_text('共用一次补查机会')
                expect(p.locator('#askKey')).to_have_value("")
                p.locator('#askKey').fill('local-blue-test')
                post=Mock(side_effect=[reply(a) for a in answers])
                with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)),patch("article.collect",side_effect=blue_collect),patch("article.supplement",side_effect=blue_extra):
                    act("writeQuestion")
                    if len(answers)==2:
                        expect(p.locator('#askStatus')).to_contain_text('两批共 3 条')
                        expect(p.locator('#question')).to_have_value(BLUE)
                    else:
                        see("千问创作")
                    assert post.call_count==len(answers)
            expect(p.locator('#story .textblock')).to_have_count(5)
            expect(p.locator('#story')).to_contain_text('NASA')
            expect(p.locator('#story')).not_to_contain_text('NOAA')
            act('steps')
            expect(p.locator('#dialog')).to_contain_text('重新选材')
            act('close')
            act("articleExport")
            with p.expect_download() as pending:
                act("download")
            document=Path(pending.value.path()).read_text(encoding='utf-8')
            assert BLUE_PAGES[2]["url"] in document and "local-blue-test" not in document
            assert all(card["url"] not in document for card in BLUE_PAGES[:2])
            p.locator('#home').click();tool('article')
            see('生成示范稿')
            expect(p.locator('#topics button')).to_have_text(['飞机升力','蓝天与晚霞','深色模式','自选题目'])
            act('pick:-1')
            expect(p.locator('#question')).to_have_value('')
            p.locator('#question').fill('雨后为什么会出现彩虹？')
            expect(p.locator('#topics .on')).to_have_text('自选题目')
            see('生成示范稿')
            act('pick:0')
            p.locator('#online').check()
            expect(p.locator('#limit')).to_have_value("1")
            expect(p.locator('#modelScope')).to_contain_text("10 次")
            p.locator('#live').check()
            expect(p.locator('#modelScope')).to_contain_text("12 次")
            expect(p.locator('#sourceScope')).to_contain_text("退修缺证")
            p.locator('#limit').select_option('0')
            expect(p.locator('#modelScope')).to_contain_text("8 次")
            act("offline")
            p.locator('#replay').click();act('load:salt_partial');see("千问部分采纳实测稿")
            expect(p.locator("#story")).to_contain_text("盐度变化方向")
            act("reviseArticle")
            p.locator('#writeRounds').select_option("2")
            p.locator('#extraSearch').uncheck()
            p.locator('#writeKey').fill('simulated-only')
            malformed={"reviews":[]}
            changes={"sections":[WITH_EXTRA[i] for i in (0,2,3)]}
            post=Mock(side_effect=[reply(row) for row in (changes,malformed,malformed,
                                   named_reviews("导语"),named_reviews("实例","辨析"))])
            with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)),patch("provider.time.sleep"),patch("revision.supplement",side_effect=AssertionError):
                act("writeFromSources");see("千问退修稿")
                assert post.call_count==5
            expect(p.locator('.revisions summary').first).to_contain_text("待补做复核")
            expect(p.locator('.revisions summary').last).to_contain_text("分组复核 · 已采纳")
            expect(p.locator('.revisions summary').last).to_contain_text("3 / 3 节")
            expect(p.locator("#story")).not_to_contain_text("35克/升")
            act("steps")
            expect(p.locator('dialog')).to_be_visible()
            expect(p.locator('dialog')).to_contain_text("reviews 收到 0 条")
            act("close")
            p.locator('#replay').click();act('load:salt');see('千问实测原稿')
            see("35克/升")
            act("reviseArticle")
            expect(p.locator('#writeLength')).to_be_disabled()
            expect(p.locator('#writeScope')).to_contain_text("4 次")
            p.locator('#writeRounds').select_option('2')
            expect(p.locator('#writeScope')).to_contain_text("本次最多退修 2 轮")
            expect(p.locator('#writeScope')).to_contain_text("8 次")
            p.locator('#extraSearch').uncheck()
            expect(p.locator('#writeScope')).to_contain_text("不访问检索站点")
            p.locator('#writeKey').fill('simulated-only')
            partial=deepcopy(REVIEW)
            partial["reviews"][3]=dict(code="U",reason="模拟复核，地区对照缺少依据")
            post=Mock(side_effect=[reply({"sections":EDIT}),reply(partial),
                                   reply({"sections":[EDIT[3]]}),reply(REVIEW)])
            with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)),patch("revision.supplement",side_effect=AssertionError):
                act("writeFromSources");see("千问退修稿")
                assert post.call_count==4
            expect(p.locator(".revisions h2")).to_have_text("自动检查与修改")
            expect(p.locator(".revisions")).to_contain_text("已采纳 5 个章节的修改")
            expect(p.locator(".revisions")).to_contain_text("已执行 2 轮，授权上限 2 轮")
            expect(p.locator('.revisions summary').first).to_contain_text("部分采纳")
            expect(p.locator('.revisions summary').first).to_contain_text("4 / 5 节")
            p.locator('.revisions summary').first.click()
            expect(p.locator('.revisions details').first.locator('.columns')).to_have_count(4)
            expect(p.locator('.revisions details').first).to_contain_text('地区对照缺少依据')
            expect(p.locator('.revisions details').first).to_contain_text('本轮后仍需处理　辨析')
            expect(p.locator('.revisions details').first).to_contain_text('实际保留')
            p.locator('.revisions summary').last.click()
            expect(p.locator('.revisions details').last.locator('.columns')).to_have_count(1)
            expect(p.locator('.revisions details').last).to_contain_text('采纳修改　辨析')
            expect(p.locator('.revisions')).to_contain_text('35克/升')
            expect(p.locator('#story')).not_to_contain_text('35克/升')
            for w in (1366,390,320):
                p.set_viewport_size({'width':w,'height':790});fits()
            act('articleExport')
            with p.expect_download() as event:
                act('download')
            export=event.value.path().read_text(encoding='utf8')
            assert '## 自动检查与修改记录' in export and '本轮修改前的正文' in export and 'simulated-only' not in export
            assert "第 1 轮 · 部分采纳" in export and "第 2 轮 · 已采纳" in export
            assert "仍需处理　辨析" in export and "本轮采纳的章节" in export
            p.locator('#home').click();tool('article');see('生成示范稿')
            for w in (1366,1024,800,390,320):
                p.set_viewport_size({'width':w,'height':790})
                fits()
                p.locator('#live').check()
                p.locator('#sendDetails summary').click()
                expect(p.locator('#preview')).to_contain_text('api.crossref.org')
                fits()
                act('offline')
                act('start');see('综合评价');fits()
                assert p.locator('#story section').count()==5
                assert p.locator('#quality progress').count()==3
                see('主题匹配')
                act('useSources');see('核对发送材料');fits()
                act('writeFromSources');see('请在本机填写')
                p.locator('#writeKey').fill('dummy-key')
                act('close')
                expect(p.locator('#writeKey')).to_have_count(0)
                act('source:2');see('核对引用');act('close')
                act('articleExport')
                with p.expect_download() as event:
                    act('download')
                md=event.value.path().read_text(encoding='utf8')
                assert all(x in md for x in ['升力','参考资料与摘述','综合评价','科学准确性','https://'])
                p.locator('#home').click();tool('article');see('生成示范稿')
            p.set_viewport_size({'width':1366,'height':768})
            act('pick:-1')
            p.locator('#question').fill('海水为什么是咸的？')
            p.locator('#live').check()
            p.locator('#sendDetails summary').click()
            expect(p.locator('#preview')).to_contain_text('oceanservice.noaa.gov')
            expect(p.locator('#preview')).to_contain_text('不足时补检')
            act('offline')
            p.locator('#question').fill("水滴怎样改变阳光的传播方向？")
            act('start');see("新主题请补充")
            p.locator('.addExcerpts summary').click()
            p.locator('#excerpts').fill("彩虹与阳光在小水滴中的传播方向有关。\n例如，雨后可在合适的方向观察到彩虹。")
            act('start');see('资料初稿');see('综合评价')
            reused=[]
            def stop_model(route):
                req=route.request.post_data_json
                if req["action"]!="start":
                    return route.continue_()
                reused.append(req)
                route.fulfill(status=400,json={"error":"复用资料的请求已拦截"})
            p.route(base+"/api",stop_model)
            try:
                act("useSources")
                p.locator("#writeKey").fill("simulated-only")
                act("writeFromSources")
                see("复用资料的请求已拦截")
                assert len(reused)==1
                data=reused[0]
                assert data["online"] and data["consent"] and not data["live"]
                assert "cards" not in data and data["sourceRid"]
                expect(p.locator("#writeKey")).to_have_count(0)
            finally:
                p.unroute(base+"/api",stop_model)
            act('editArticle')
            expect(p.locator('#question')).to_have_value('水滴怎样改变阳光的传播方向？')
            assert '小水滴' in p.locator('#excerpts').input_value()
            assert not p.locator('#live').is_checked() and not p.locator('#online').is_checked()
            p.locator('#live').check()
            p.locator('#sendDetails summary').click()
            expect(p.locator('#preview')).not_to_contain_text('小水滴')
            p.locator('#online').check()
            expect(p.locator('#preview')).to_contain_text('小水滴')
            p.locator('#key').fill('local-test')
            expect(p.locator('#preview')).not_to_contain_text('local-test')
            act('offline')
            expect(p.locator('#key')).to_have_value('')
            p.locator('#home').click();tool('study')
            see("运行对照")
            shot('home')
            check_consent(p,base)
            assert not server.app.jobs
            p.locator('#reader').select_option('高中生')
            act('memorize');see('已保存受众')
            p.reload();tool('study');see("运行对照");assert p.locator('#reader').input_value()=='高中生'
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
            p.locator('#home').click();tool('create')
            act('topic:custom')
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
                p.locator('#home').click();tool('study');see('写作任务');fits()
                p.locator('#online').check();p.locator('#live').check();fits()
                p.locator('#sendDetails summary').click()
                expect(p.locator('#preview')).to_contain_text('公开网页');fits()
                act('offline')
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
