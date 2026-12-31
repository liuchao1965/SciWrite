"""T01 至 T14 及边界回归。所有外部请求均由受控工具替代。"""
import json
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from main import Studio
from repository import Store,LIB
from provider import Qwen,Unavailable
from agents import guard,Writer,Verifier,Chief
from studio import run,export_md
from tools import fetch

def lab(**opts):
    return run(key="lab",reader="大学生",**opts)

def labels(r,i=0):
    return [c["code"] for c in r["versions"][i]["checks"]]

class Requirements(unittest.TestCase):
    def test_01_ask_scope(self):
        with self.assertRaisesRegex(ValueError,"主题"):
            run(question="写一篇关于屏幕的文章",reader="大学生")
        with self.assertRaisesRegex(ValueError,"目标读者"):
            run(key="mars")
        with self.assertRaises(ValueError):
            run(key="moon",reader="大学生",question="介绍火星年")
        self.assertEqual(run(question="火星上一年有多久",reader="高中生")["key"],"mars")

    def test_02_label_four_claims(self):
        self.assertEqual(labels(lab()),["S","C","U","U"])

    def test_03_compute_power(self):
        rows=lab()["versions"][0]["checks"]
        self.assertTrue(rows[0]["formula"].endswith("50%"))
        self.assertTrue(rows[1]["formula"].endswith("10%"))

    def test_04_preserve_sample_limits(self):
        r=lab()
        self.assertIn("两块样屏",r["versions"][-1]["lines"][2])
        self.assertEqual(labels(r,-1),["S"]*4)

    def test_05_power_is_not_battery_life(self):
        r=lab()
        self.assertIn("没有测量整机续航",r["versions"][-1]["lines"][3])
        self.assertEqual(labels(r)[3],"U")

    def test_06_remove_B_and_recheck(self):
        r=lab(missing=[2])
        self.assertEqual(labels(r),["S","M","M","U"])
        self.assertEqual(r["status"],"待人工复核")
        self.assertEqual(labels(lab(),-1),["S"]*4)

    def test_07_revert_invalidates_previous_result(self):
        original=lab()
        change=original["versions"][-1]["lines"].copy()
        change[1]=original["initial"][1]
        self.assertEqual(labels(lab(draft=change,limit=0)),["S","C","S","S"])

    def test_08_partial_fix(self):
        r=lab()
        d=r["initial"].copy()
        d[1]=r["versions"][-1]["lines"][1]
        r=lab(draft=d,limit=0)
        self.assertEqual(labels(r),["S","S","U","U"])
        self.assertEqual(r["status"],"待人工复核")

    def test_09_new_number_after_edit(self):
        from agents import CopyEditor
        with patch.object(CopyEditor,"edit",lambda self,x,*args:x[:-1]+[x[-1]+"另有 999 台设备。"]):
            r=run(key="mars",reader="高中生",mode="create",limit=0)
        self.assertEqual(r["status"],"待人工复核")
        self.assertNotEqual(labels(r)[-1],"S")
        self.assertEqual(len(labels(r)),4)

    def test_10_conflicting_excerpts(self):
        m=Mock(calls=0)
        r=run(question="同一次测量",reader="大学生",excerpts=["本次直径为 3 厘米。","本次直径为 4 厘米。"],model=m,consent=True)
        self.assertEqual(labels(r),["R","R"])
        m.ask.assert_not_called()

    def test_11_finite_retry(self):
        for problem in (httpx.ReadTimeout("模拟超时"),ValueError("错误格式")):
            post=Mock(side_effect=problem)
            with patch("provider.time.sleep"):
                r=run(key="mars",reader="大学生",model=Qwen("test-value",post),consent=True)
            self.assertEqual(post.call_count,2)
            self.assertTrue(r["incomplete"])
            self.assertEqual(r["status"],"待人工复核")
            self.assertNotIn("test-value",json.dumps(r))

    def test_12_max_two_rounds(self):
        with patch.object(Writer,"revise",lambda self,lines,*args:lines):
            r=lab()
        self.assertEqual(len(r["versions"]),3)
        self.assertEqual(r["status"],"待人工复核")
        self.assertEqual(sum(w=="检索" and a.startswith("回查") for w,a,o in r["log"]),3)
        with self.assertRaises(ValueError):lab(draft=["只写一条。"])

    def test_13_reader_only_persists(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"test.db"
            s=Store(p);self.assertEqual(s.remember("高中生"),"高中生")
            rid=s.save(lab())
            self.assertEqual(s.read(rid)["key"],"lab")
            s.db.close()
            t=Store(p)
            try:
                self.assertEqual(t.reader(),"高中生")
                with self.assertRaises(ValueError):t.read(rid)
                self.assertEqual(t.remember(""),"")
            finally:t.db.close()

    def test_14_no_consent_no_network_or_export(self):
        app=Studio(Store())
        try:
            with patch("httpx.post") as send,patch("httpx.get") as get:
                for flag in ("live","online"):
                    with self.assertRaises(ValueError):app.handle({"action":"start",flag:True})
                with self.assertRaises(ValueError):app.handle({"action":"export","confirmed":False})
                app.store.save(lab())
                send.assert_not_called();get.assert_not_called()
        finally:app.close()

class Regression(unittest.TestCase):
    def test_only_fixed_hosts(self):
        with self.assertRaises(ValueError):fetch("https://example.org/")
        with self.assertRaises(ValueError):fetch("file:///test")

    def test_extra_names(self):
        with self.assertRaises(ValueError):run(key="mars",reader="大学生",question="火星上的学号12345678")
        with self.assertRaises(ValueError):run(key="mars",reader="大学生",question="https://example.org")

    def test_actual_paragraph_detection(self):
        def get(url):
            return ["样例"]+[t+" "+a for t,a,_ in LIB["mars"]["cards"]]
        r=run(key="mars",reader="大学生",live=True,consent=True,get=get)
        self.assertEqual(r["cards"][0]["location"],"网页第 2 段")
        r=run(key="mars",reader="大学生",live=True,consent=True,get=lambda u:[])
        self.assertEqual(labels(r),["M"]*3)
        self.assertIn("待复核草稿",export_md(r))

    def test_source_timeout(self):
        r=run(key="mars",reader="大学生",live=True,consent=True,get=Mock(side_effect=TimeoutError))
        self.assertTrue(r["incomplete"])
        self.assertEqual(labels(r),["M"]*3)

    def test_units(self):
        card={"brief":LIB["mars"]["cards"][1][-1],"location":"本地摘录"}
        self.assertEqual(guard("mars",1,"一年约为687个火星太阳日。",card)[0],"C")

    def test_moon_irrelevant_answer(self):
        card={"brief":LIB["moon"]["cards"][2][-1],"location":"本地摘录"}
        self.assertEqual(guard("moon",2,"地月距离无法准确预测天气。",card)[0],"U")

    def test_heading_deduplication(self):
        title="测试能说明什么？"
        r=Writer().compose(dict(reader="高中生",title="例",length=100),["測量。"],[title],
                           lambda *a:{"p1":title+"这里是结果。"})
        self.assertEqual(r,["这里是结果。"])

    def test_model_change_denied(self):
        fake=Mock(status_code=200)
        fake.json.return_value={"model":"other-model"}
        with self.assertRaises(Unavailable):Qwen("test",Mock(return_value=fake)).ask("",[],bool)

    def test_custom_never_verified_as_public(self):
        r=run(question="两个房间的宽度",reader="大学生",excerpts=["甲屋宽 3 米。","乙屋宽 4 米。"])
        self.assertEqual(r["status"],"仅与输入材料一致")

    def test_unseen_paraphrase_is_not_false(self):
        d=LIB["moon"]["draft"][:]
        d[2]="公转和自转周期相同，所以月球以同一面朝向地球。"
        r=run(key="moon",reader="大学生",draft=d)
        self.assertEqual(labels(r)[2],"R")

    def test_empty_never_approved(self):
        self.assertNotEqual(Chief.decide([],0,2)[0],"核查通过")

    def test_each_replay_matches_its_snapshot(self):
        for k in ("mars","moon","oled","create"):
            r=json.loads((ROOT/"evidence"/(k+".json")).read_text(encoding="utf-8"))
            self.assertEqual(r["baseline"],r["versions"][0]["lines"])
            self.assertTrue(all(c["location"].startswith("网页第") for c in r["cards"]))
            self.assertEqual(len(r["cards"]),len(r["initial"]))
            self.assertIn("E1",export_md(r))

if __name__ == "__main__":
    unittest.main()
