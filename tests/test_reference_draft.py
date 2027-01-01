"""首页资料不足时的分流。网页、文章和模型响应均为测试输入。"""
import json
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from article import compose, markdown
from provider import Qwen
from research import OPENSTAX, CROSSREF
from review import ROLES
from test_joint_topics import QUESTION as RAIN, PROFILE, lookup, sections
from test_reselection import BLUE, REJECT, ACCEPT, page_lookup, article_rows
from test_retrieval import works
from test_revision import reply


LAMP="电灯为什么会发光"
SEARCH=[dict(english="light bulb emission",alternate="electric lighting"),
        dict(english="electric lamp light"),REJECT]
CANDIDATE="The electric lamp produces visible light because of an energy conversion process. A mock candidate for testing."


def lamp_lookup(url,params):
    if url==OPENSTAX:
        return []
    assert url==CROSSREF
    return works([("Electric lamp light",CANDIDATE)] if params["query.title"]=="electric lamp light" else [])


def lamp_draft():
    lines=[
        ("开关合上之后","电灯亮起来，是因为灯里的发光部件把一部分电能转成了可见光。不同的灯，完成这种转换的方式不同。"),
        ("从电能到光","以白炽灯为例，电流通过细细的灯丝，灯丝因发热而升温。温度足够高时，它发出的光就能被我们看见。"),
        ("看看台灯","有些台灯用的是发光二极管。通电后，半导体中的电子与空穴复合时可以释放光子，灯就亮了。"),
        ("一定要烧热吗","白炽灯的灯丝要加热到发亮。发光二极管工作时也会发热，但它发光的原理和白炽灯不同。"),
        ("再看一盏灯","要解释一盏灯是怎样把电能转化为光的，先要弄清它用的是什么发光部件，再看能量是怎样传递的。")]
    return dict(sections=[dict(role=r,heading=h,text=t) for r,(h,t) in zip(ROLES,lines)],
                questions=["白炽灯和发光二极管的发光机制有什么不同？"])


def draft_from(rows):
    return dict(sections=[{k:v for k,v in row.items() if k!="refs"} for row in rows])


class ReferenceDraft(unittest.TestCase):
    def compose_case(self,answers,question=LAMP,get=lamp_lookup,**changes):
        self.post=Mock(side_effect=[reply(a) for a in answers])
        opts=dict(direct=True,live=True,rounds=1,supplement=True,consent=True,allow_reference=True)
        opts.update(changes)
        with patch("provider.time.sleep"):
            return compose(question,"普通读者",500,model=Qwen("mock-key",post=self.post),get=get,**opts)

    def test_lamp_replan_then_reject_starts_clean_fourth_request(self):
        with self.assertRaisesRegex(ValueError,"已换词补查.*3 次"):
            self.compose_case(SEARCH,allow_reference=False)
        r=self.compose_case(SEARCH+[lamp_draft()])
        self.assertEqual((r["calls"],self.post.call_count,r["status"]),(4,4,"待核实"))
        self.assertEqual(r["outline"],list(ROLES))
        self.assertTrue(r["referenceDraft"])
        self.assertFalse(r["reviewed"] or r["cards"] or r["selectedIds"] or r["revisions"])
        self.assertTrue(all(not p["refs"] for p in r["parts"]))
        self.assertNotIn("total",r["quality"])
        self.assertEqual([m["label"] for m in r["quality"]["metrics"]],["完整性","可读性"])
        body=json.loads(self.post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertEqual(set(body),{"task","plan","topics"})
        self.assertEqual(body["task"]["title"],LAMP)
        self.assertNotIn(CANDIDATE,str(body)+str(r))
        md=markdown(r)
        for s in ("千问参考稿 · 待核实","未经外部资料核实","建议核实的问题","4 次","白炽灯"):
            self.assertIn(s,md)
        for s in ("mock-key","〔E","待补引用","参考资料与摘述","已完成模型复核","核查通过","综合评价 ·"):
            self.assertNotIn(s,md)

    def test_no_hits_or_search_timeout_and_no_research_credit(self):
        r=self.compose_case([SEARCH[0],lamp_draft()],get=Mock(side_effect=TimeoutError))
        self.assertEqual((r["calls"],r["cards"]),(2,[]))
        self.assertIn("均未能返回有效数据",str(r["log"]))

    def test_reselection_and_first_writing_gap_can_use_reference(self):
        for answers in ([REJECT,REJECT],[ACCEPT,dict(insufficient=True)]):
            r=self.compose_case(answers+[draft_from(article_rows())],BLUE,page_lookup)
            self.assertEqual(r["method"],"千问参考稿")
            self.assertEqual(r["calls"],3)
            self.assertEqual(r["questions"],[])

    def test_existing_grounded_sections_survive_late_gap(self):
        r=self.compose_case([ACCEPT,dict(sections=article_rows()[:2]),dict(insufficient=True)],BLUE,page_lookup)
        self.assertEqual((r["method"],len(r["parts"]),r["calls"]),("千问部分稿",2,3))
        self.assertTrue(r["cards"])

    def test_joint_question_still_requires_both_explanations(self):
        rain=PROFILE["components"][1]["pages"]
        def no_rain(url,params):
            return "" if url in [p["url"] for p in rain] else lookup(url,params)
        missing=draft_from(sections())
        complete=deepcopy(missing)
        complete["sections"][1]["text"]+=rain[0]["brief"]
        result=self.compose_case([missing,complete],RAIN,no_rain)
        self.assertEqual((result["calls"],result["cards"]),(2,[]))
        self.assertIn("降雨的形成",self.post.call_args.kwargs["json"]["messages"][-1]["content"])
        self.assertIn(rain[0]["brief"],result["parts"][1]["text"])

    def test_invalid_citations_retry_once_then_stop_or_recover(self):
        for update in (dict(refs=[1]),dict(heading="原理〔E1〕"),dict(text="据某机构报道，这段话假装有来源，而且加入了虚假的引用标记。[1]")):
            bad=deepcopy(lamp_draft())
            bad["sections"][1].update(update)
            with self.assertRaisesRegex(ValueError,"参考稿未生成.*5 次"):
                self.compose_case(SEARCH+[bad,bad])
            r=self.compose_case(SEARCH+[bad,lamp_draft()])
            self.assertEqual((r["calls"],r["status"]),(5,"待核实"))

    def test_authorization_and_conflicts_cannot_be_bypassed(self):
        for opts in (dict(allow_reference="true"),dict(direct=False),dict(consent=False),dict(live=False)):
            with self.assertRaises(ValueError):
                self.compose_case([],**opts)
            self.assertEqual(self.post.call_count,0)
        cards=[dict(id=i,brief=f"相同对象含有 {i} 克物质。") for i in (1,2)]
        with patch("article.collect",return_value=(cards,2)),self.assertRaisesRegex(ValueError,"冲突"):
            self.compose_case([],BLUE)
        self.assertEqual(self.post.call_count,0)

    def test_model_refusal_and_auth_failure_do_not_start_more_requests(self):
        with self.assertRaisesRegex(ValueError,"没有把握回答.*4 次"):
            self.compose_case(SEARCH+[dict(insufficient=True)])
        post=Mock(return_value=Mock(status_code=401))
        with self.assertRaisesRegex(ValueError,"认证失败"):
            compose(BLUE,"普通读者",500,direct=True,live=True,rounds=1,supplement=True,
                    consent=True,allow_reference=True,model=Qwen("mock-key",post=post),get=page_lookup)
        self.assertEqual(post.call_count,1)
