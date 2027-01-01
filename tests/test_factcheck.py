"""下载稿只用于复现输入。千问响应、补查和复审均为测试替身。"""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from article import compose, markdown, verified_source
from factcheck import inspect_section, propose, check_trend
from main import Studio
from provider import Qwen
from repository import ROOT, Store
from review import assess
from test_retrieval import pages_only
from test_revision import reply, REVIEW


CASE=json.loads((ROOT/"data/factcheck_case.json").read_text(encoding="utf-8"))
PARTS=CASE["parts"]
CARDS=CASE["cards"]


def run_case(last=REVIEW,rounds=1):
    # 极端情形：模型将整篇判为支持，改写时又把同一组错误原样送回。
    answers=[dict(focus="海水中的盐分",keep=[1,2]),dict(sections=PARTS[:2]),
             dict(sections=PARTS[2:]),REVIEW,dict(sections=PARTS),last]
    post=Mock(side_effect=[reply(a) if isinstance(a,dict) else a for a in answers])
    with patch("provider.time.sleep"):
        r=compose(CASE["task"]["title"],"普通读者",500,model=Qwen("test-only",post=post),
                  consent=True,live=True,direct=bool(rounds),supplement=bool(rounds),
                  rounds=rounds,get=pages_only)
    payloads=[json.loads(c.kwargs["json"]["messages"][1]["content"]) for c in post.call_args_list]
    return r,payloads


class FactCheck(unittest.TestCase):
    def test_false_passes_are_blocked_even_when_all_reviews_say_supported(self):
        q=assess(CASE["task"],PARTS,CARDS,REVIEW["reviews"])
        self.assertEqual(q["size"],353)
        self.assertFalse(any(c["ok"] for c in q["checks"]))
        self.assertEqual([len(c["findings"]) for c in q["checks"]],[1,2,1,1,1])
        self.assertIn("长江",str(q["checks"][2]["reasons"]))
        self.assertIn("降水量较少",str(q["checks"][3]["reasons"]))
        self.assertIn("趋势外推",str(q["checks"][-1]["findings"]))

    def test_corrections_go_through_the_existing_model_audit_and_export(self):
        r,requests=run_case()
        self.assertEqual(len(requests),r["calls"])
        self.assertEqual(r["calls"],6)
        self.assertEqual(len(requests[3]["alerts"]),6)
        self.assertEqual(requests[4]["plan"][3]["facts"][0]["evidence"]["id"],3)
        self.assertEqual(r["parts"],requests[5]["sections"])
        self.assertEqual(r["revisions"][0]["original"],PARTS)
        self.assertEqual(len(r["revisions"][0]["corrections"]),6)
        self.assertEqual(len(r["revisions"][0]["changed"]),5)
        self.assertEqual(r["revisions"][0]["added"],[3])
        self.assertIn("氯离子和钠离子",r["parts"][1]["text"])
        self.assertIn(3,r["parts"][3]["refs"])
        self.assertEqual(r["parts"][-1]["refs"],[2])
        self.assertTrue(all(c["ok"] for c in r["quality"]["checks"]))
        self.assertTrue(all("复核后采纳" in row["state"] for row in r["factReview"]))
        doc=markdown(r)
        body,record=doc.split("## 参考资料与摘述")
        for word in ("长江","降水量较少","海水越来越咸","逐渐升高","两种离子是氯化钠"):
            self.assertNotIn(word,body)
            self.assertIn(word,record)
        self.assertIn("事实核查与纠错",record)
        self.assertIn("事实核查",str(r["log"]))
        self.assertNotIn("test-only",str(r))

    def test_rejection_or_outage_keeps_text_and_citations_together(self):
        review=deepcopy(REVIEW)
        review["reviews"][3]=dict(code="U",reason="模拟证据不足")
        r,_=run_case(review)
        self.assertEqual(r["parts"][3],PARTS[3])
        self.assertNotEqual(r["parts"][1],PARTS[1])
        self.assertEqual(r["factReview"][3]["state"],"仍需核对")
        self.assertFalse(r["quality"]["checks"][3]["ok"])
        r,_=run_case(Mock(status_code=401))
        self.assertEqual(r["parts"],PARTS)
        self.assertTrue(all(row["state"]=="仍需核对" for row in r["factReview"]))
        self.assertNotIn("复核后采纳",markdown(r))

    def test_audit_only_does_not_edit_or_retrieve_extra_material(self):
        r,_=run_case(rounds=0)
        self.assertEqual(r["calls"],4)
        self.assertEqual(r["parts"],PARTS)
        self.assertEqual(r["fetched"],2)
        self.assertEqual(r["status"],"有事实待核对")
        self.assertEqual(r["revisions"],[])

    def test_only_authorized_unchanged_evidence_can_supply_automatic_edits(self):
        p=PARTS[3]
        for card in [dict(CARDS[2],kind="未核实出处"),dict(CARDS[2],brief=CARDS[2]["brief"]+"其他。"),
                     dict(CARDS[2],url="https://example.invalid/")]:
            cards=CARDS[:2]+[card]
            self.assertEqual(propose(p,cards,inspect_section(p,cards)),(p,[]))
        self.assertEqual(propose(p,CARDS[:2],inspect_section(p,CARDS[:2])),(p,[]))
        self.assertTrue(inspect_section(dict(p,refs=[2,3]),CARDS))
        self.assertFalse(inspect_section(dict(p,refs=[2,3],text="强烈蒸发等过程可使地中海更咸。"),CARDS))
        self.assertTrue(inspect_section(dict(p,refs=[2],text="强烈蒸发等过程可使地中海更咸。"),CARDS))

    def test_unrelated_place_cannot_borrow_a_generic_quote(self):
        p=dict(PARTS[2],refs=[])
        row=dict(role=p["role"],code="S",ref=1,quote="溪流和河流把这些离子带进海洋。")
        self.assertIsNone(verified_source(p,row,CARDS))
        self.assertTrue(inspect_section(dict(p,text="以蓝山水库为例，水位下降。"),CARDS))
        self.assertFalse(inspect_section(dict(p,refs=[3],text="以亚马逊河为例，河流带入淡水。"),CARDS))

    def test_concepts_timing_and_negated_claims(self):
        p=PARTS[1]
        for s in ("海盐的主要成分是氯化钠。","氯化钠是离子化合物。","氯化钠不是一种离子。",
                  "海水中最常见的两种离子是氯离子和钠离子。"):
            self.assertFalse(inspect_section(dict(p,text=s),CARDS))
        for s in ("氯化钠是海水中最常见的两种离子。","海水中最常见的两种离子是NaCl。"):
            self.assertTrue(inspect_section(dict(p,text=s),CARDS))
        self.assertFalse(check_trend("海水会越来越咸吗？",""))
        self.assertFalse(check_trend("无法据此判断海水盐度逐渐升高。",""))
        self.assertTrue(check_trend("全球海水盐度逐渐升高。","水温逐渐升高。"))
        self.assertTrue(check_trend("海水盐度持续下降。","远古时期海水盐度持续下降。"))
        self.assertFalse(check_trend("水位持续下降。","水位持续下降。"))
        self.assertTrue(check_trend("甲地气温持续下降。","乙地气温持续下降。"))
        self.assertFalse(check_trend("蒸发会让海水越来越咸。",CARDS[1]["brief"]))

    def test_other_topics_compare_pairs_without_assuming_order(self):
        p=dict(PARTS[1],refs=[1],text="样本中最常见的两种气体是丙和乙。")
        cards=[dict(id=1,kind="未核实出处",brief="样本中最常见的两种气体是甲和乙。")]
        self.assertTrue(inspect_section(p,cards))
        self.assertFalse(inspect_section(dict(p,text=p["text"].replace("丙和乙","乙和甲")),cards))
        self.assertFalse(inspect_section(dict(p,text=p["text"].replace("样本","容器")),cards))

    def test_local_preview_does_not_create_a_run_or_send_a_request(self):
        app=Studio(Store())
        self.addCleanup(app.close)
        with patch("main.Qwen",side_effect=AssertionError),patch("httpx.stream",side_effect=AssertionError):
            r=app.handle(dict(action="replay",key="facts",parts=["不能来自请求"]))
        self.assertFalse(app.jobs)
        self.assertEqual(r["parts"],PARTS)
        self.assertEqual(len(r["factReview"]),5)
        self.assertTrue(all(row["state"]=="本地修订建议" for row in r["factReview"]))
        self.assertIn("氯离子和钠离子",r["factReview"][1]["after"])
        self.assertIn("原理",str(r["factReview"]))
        for row in r["factReview"]:
            for f in row["findings"]:
                proof=f["evidence"]
                self.assertIn(proof["quote"],CARDS[proof["id"]-1]["brief"])
