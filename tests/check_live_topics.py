"""显式执行的联网抽查。在临时工作室回读公开资料，用测试响应代替千问，不保存稿件。"""
import argparse
import json
import random
import sys
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from main import serve
from provider import Qwen
from test_revision import reply

GROUPS = [
    ["北极光是怎样形成的？", "大海为什么会涨潮和退潮？", "光为什么无法逃离黑洞？", "海洋中的盐从哪里来？"],
    ["为什么冰块能浮在水里？", "彩虹是怎样形成的？", "飞机为什么会飞？", "叶子是怎样进行光合作用的？"],
    ["为什么会发生月食？", "天空为什么会打雷？", "地震是怎样发生的？", "为什么火山会喷发？", "磁铁为什么能吸铁？", "四季是怎样形成的？"],
    ["洋葱为什么让人流泪？", "为什么树叶到秋天会变黄？", "为什么星星会眨眼？", "肥皂为什么能洗掉油污？", "云为什么能飘在天上？", "鸟为什么能站在电线上不触电？"],
]
# 两个没有机构专题的独立样本。关键词由测试提供，不声称模型能生成这些词。
OPEN = {
    "洋葱为什么让人流泪？": ("onion tears", "onion lachrymatory factor", "onion tearing compounds"),
    "为什么树叶到秋天会变黄？": ("autumn leaf yellowing", "autumn chlorophyll degradation", "autumn yellow leaves"),
}


def questions():
    rng = random.Random(20270101)
    chosen = [q for group in GROUPS for q in rng.sample(group, 2)]
    chosen.extend(rng.choice([q for q in group if q not in chosen]) for group in GROUPS[2:])
    return chosen + list(OPEN)


def simulate_post(url, **kwargs):
    """仅用于隔离测试，在内存里把实际入选摘述放入测试段落。"""
    data = json.loads(kwargs["json"]["messages"][1]["content"])
    if "plan" in data:
        material = data["materials"]
        sections = []
        for i, goal in enumerate(data["plan"]):
            src = material[i % len(material)]
            role = goal["role"]
            prefix = "模拟退修" if "original" in data else "模拟写作"
            text = f"{prefix}的{role}。仅用于检查引用传递和文件导出。"+src["brief"]
            sections.append(dict(role=role, text=text, heading=role, refs=[src["id"]]))
        return reply(dict(sections=sections))
    if "sections" in data:
        return reply({"reviews":[dict(role=s["role"],code="S",reason="模拟审校，仅检查接口") for s in data["sections"]]})
    if "materials" in data:
        return reply(dict(focus=data["question"], keep=[c["id"] for c in data["materials"]]))
    a, b, c = OPEN[data["question"]]
    return reply(dict(english=c) if "previous" in data else dict(english=a,alternate=b))


def check_page(p, q):
    if not p.locator(".ask").is_visible():
        p.locator("#home").click()
    p.locator("#question").fill(q)
    p.locator("#start").click()
    expect(p.locator("#askScope h3")).to_have_text(q)
    expect(p.locator("#askKey")).to_have_value("")
    p.locator("#askKey").fill("simulation-only")
    p.locator('[data-cmd="writeQuestion"]').click()
    p.locator("#story, #askStatus:not([hidden])").first.wait_for(timeout=125000)
    if p.locator("#askStatus").is_visible():
        raise AssertionError(p.locator("#askStatus").inner_text())
    expect(p.locator("main h1")).to_have_text(q)
    expect(p.locator("#story .textblock")).to_have_count(5)
    expect(p.locator("#story .textblock .cite")).to_have_count(5)
    expect(p.locator("#quality progress")).to_have_count(3)
    p.locator('[data-cmd="steps"]').click()
    log = p.locator("#dialog").inner_text()
    for step in ("策划", "检索编辑", "撰稿", "审校", "评价"):
        assert step in log, step
    p.locator('[data-cmd="close"]').click()
    p.locator('[data-cmd="articleExport"]').click()
    with p.expect_download() as event:
        p.locator('[data-cmd="download"]').click()
    doc = event.value.path().read_text(encoding="utf-8")
    assert all(s in doc for s in (q, "模拟", "〔E1〕", "https://", "参考资料与摘述", "综合评价"))
    assert "simulation-only" not in doc and not any(old in doc for old in questions() if old != q)
    print(q, p.locator(".intro p").first.inner_text(), "重新拟词" if "重新拟定检索词" in log else "常规",
          p.locator("#bibliography a").all_text_contents(), flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true",required=True,help="允许项目读取公开资料。模型始终模拟。")
    parser.add_argument("--channel",choices=("chrome","msedge"),default="msedge")
    parser.add_argument("--open-only",action="store_true",help="仅测没有预设专题的两个问题")
    args=parser.parse_args()
    selected=list(OPEN) if args.open_only else questions()
    server=serve()
    base="http://"+server.host
    threading.Thread(target=server.serve_forever, daemon=True).start()
    errors=[]
    try:
        with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=simulate_post)),sync_playwright() as pw:
            browser=pw.chromium.launch(channel=args.channel,headless=True,args=["--disable-background-networking"])
            p=browser.new_page()
            p.on("pageerror",lambda e:errors.append(str(e)))
            p.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base+"/") else route.abort())
            p.goto(base)
            for q in selected:
                try:
                    check_page(p,q)
                except Exception as exc:
                    errors.append(q+" "+str(exc)[:220])
                    print(errors[-1],flush=True)
                    p.reload()
            browser.close()
            print("模拟千问，真实检索与页面操作",len(selected),"题。异常",errors,flush=True)
            assert not errors
    finally:
        server.shutdown()
        server.server_close()
        server.app.close()


if __name__=="__main__":
    main()
