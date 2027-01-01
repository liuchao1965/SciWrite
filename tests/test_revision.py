"""海水原稿来自公开选题的实测转录。改稿、复核和检索响应均为测试用例。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from article import compose, markdown
from main import Studio
from provider import MODEL, Qwen
from repository import ROOT, Store
from research import OPENSTAX, CROSSREF, PAGES, profile_for
from review import measures, ROLES, assess, opposite_effect

SALT=json.loads((ROOT/"data/salt_review.json").read_text(encoding="utf-8"))
SALT["quality"]=assess(SALT["task"],SALT["parts"],SALT["cards"],SALT["judgments"])
TITLE=SALT["task"]["title"]
TEXT=[
    "山坡上的岩石，跟海水的咸味有什么关系？即使岩石留在原处，其中一些成分也能随河流抵达大海。要弄清这趟旅程是怎样开始的，可以从落在岩石上的雨水说起。",
    "雨水略带酸性。它侵蚀岩石时，会使其中一些成分以离子的形式进入水中。溪流汇成江河，把这些离子送进大海。海洋生物吸收了其中一部分，另一些则留在水中，逐渐积累。海底也有物质交换。海水渗入海底裂缝，受热后与周围的岩石发生反应。水可以从岩石中获得铁、锌和铜，再通过热液喷口把它们带回海洋。",
    "假设把一千克海水中溶解的盐都分离出来，能称出多重？按全球平均水平算，大约有 35 克。一千克是海水的总质量，已经包括了溶解在里面的盐。海盐的主要成分是氯化钠，还含有镁、钙、钾等元素。",
    "如果刚下过一场大雨，落到海面的淡水会稀释当地的海水。蒸发的作用恰好相反，水分减少，盐度就会上升。洋流还会把盐度不同的水带往其他海域。所以在不同地点各取一千克海水，分离出来的盐未必一样多。",
    "海水的咸味来自长久积累的溶解盐。河流和海底活动一直在输送矿物质，但海洋已经积累了数百万年的盐。和这份存量相比，几十年甚至几百年间新添的盐都很少。"
]
HEADINGS=["岩石和海水有什么关系？","两条通往海洋的路","一千克海水里的盐","换个地方结果一样吗？","为什么海水有咸味？"]
EDIT=[dict(role=r,heading=HEADINGS[i],text=TEXT[i],refs=[[1],[1],[2],[2],[1,2]][i])
      for i,r in enumerate(ROLES)]
REVIEW={"reviews":[dict(code="S",reason="模拟复核，材料支持。") for _ in ROLES]}
NASA=profile_for(TITLE)["pages"][2]
WITH_EXTRA=deepcopy(EDIT)
WITH_EXTRA[3].update(heading="河口和海面上的差别",refs=[2,3],
    text="以亚马逊河为例，河流把大量淡水带入海洋。淡水在海里扩散，能降低附近的盐度。强烈蒸发等过程则会使地中海的海水更咸。同样取一千克海水，在不同海域得到的盐量也可能不同。")


def reply(body):
    response=Mock(status_code=200)
    response.json.return_value={"model":MODEL,"choices":[{"message":{"content":json.dumps(body,ensure_ascii=False)}}]}
    return response


def blocked(*args):
    raise AssertionError("未授权检索")


def named_reviews(*roles):
    return {"reviews":[dict(role=role,code="S",reason="模拟核对"+role) for role in roles]}


def perform(*answers,previous=SALT,rounds=1,lookup=None):
    post=Mock(side_effect=[reply(a) if isinstance(a,dict) else a for a in answers])
    with patch("provider.time.sleep"):
        r=compose(TITLE,"普通读者",previous["task"]["length"],model=Qwen("local-test",post=post),
                  consent=True,snapshot=previous,revise_only=True,rounds=rounds,
                  supplement=lookup is not None,get=lookup or blocked)
    return r,post


def local_lookup(url,params):
    if url in PAGES:
        raise TimeoutError
    if url==OPENSTAX:
        return [("biology-2e/pages/44-5-climate-and-the-effects-of-global-climate-change",
                 "海水含有各种盐分，河流和岩石的风化向海洋输送矿物质。海水中有钠离子和氯离子，平均每千克约含盐 35 克。"),
                ("astronomy-2e/pages/15-4-space-weather","海水抽水蓄能和盐差能的原理是利用海洋环境。"*4)]
    assert url==CROSSREF
    return {"message":{"items":[]}}


class Revision(unittest.TestCase):
    def test_resume_review_of_three_sections_without_rewriting_or_searching_again(self):
        app=Studio(Store())
        self.addCleanup(app.close)
        previous=app.handle(dict(action="replay",key="salt_partial"))
        bad=named_reviews(*ROLES)
        bad["reviews"][2]["code"]="敏感返回内容"
        first={"sections":[WITH_EXTRA[i] for i in (0,2,3)]}
        with patch("revision.supplement",return_value=[]) as lookup:
            r,post=perform(first,bad,bad,named_reviews("导语"),named_reviews("辨析","实例"),
                           previous=previous,rounds=2,lookup=blocked)
        lookup.assert_called_once()
        self.assertEqual(post.call_count,5)
        requests=[json.loads(c.kwargs["json"]["messages"][1]["content"]) for c in post.call_args_list]
        self.assertEqual(sum("plan" in data for data in requests),1)
        self.assertEqual(requests[3]["sections"],first["sections"][:1])
        self.assertEqual(requests[4]["sections"],first["sections"][1:])
        self.assertIn("复核「实例」的 code",post.call_args_list[2].kwargs["json"]["messages"][-1]["content"])
        self.assertNotIn("敏感返回内容",str(r)+str(post.call_args_list))
        self.assertIn("复核「实例」的 code",str(r["log"]))
        a,b=r["revisions"]
        self.assertEqual([a["calls"],b["calls"]],[3,2])
        self.assertEqual(a["before"]["total"],68)
        self.assertEqual(a["state"],"待补做复核")
        self.assertIsNone(a["candidate"])
        self.assertEqual(a["pending"],["导语","实例","辨析"])
        self.assertTrue(b["reviewOnly"])
        self.assertEqual(b["original"],previous["parts"])
        self.assertEqual(b["changed"],a["pending"])
        for i in (1,4):
            self.assertEqual(r["parts"][i],previous["parts"][i])
            self.assertEqual(r["judgments"][i],previous["judgments"][i])
        self.assertEqual(r["judgments"][2]["reason"],"模拟核对实例")
        self.assertIn("沿用上一轮改稿分组复核",markdown(r))
        self.assertIn("实际执行 2 轮，授权上限 2 轮",str(r["log"]))

    def test_failed_group_only_blocks_its_own_sections(self):
        invalid={"reviews":[]}
        good=named_reviews("原理","导语")
        r,post=perform({"sections":EDIT},invalid,invalid,good,invalid,invalid,rounds=2)
        self.assertEqual(post.call_count,6)
        self.assertEqual(r["parts"],EDIT[:2]+SALT["parts"][2:])
        self.assertEqual(r["judgments"][2:],SALT["judgments"][2:])
        second=r["revisions"][1]
        self.assertEqual(second["state"],"部分采纳")
        self.assertEqual(set(second["retained"]),set(ROLES[2:]))
        self.assertIn("未取得有效复核意见",second["retained"]["实例"])
        self.assertIn("reviews 收到 0 条",str(r["log"]))
        self.assertEqual(r["quality"],assess(r["task"],r["parts"],r["cards"],r["judgments"]))
        interrupted,_=perform({"sections":EDIT},invalid,invalid,good,Mock(status_code=401),rounds=2)
        self.assertEqual(interrupted["parts"],r["parts"])
        self.assertIn("认证失败",str(interrupted["log"]))
        stopped,post=perform({"sections":EDIT},invalid,invalid,Mock(status_code=401),rounds=2)
        self.assertEqual(post.call_count,4)
        self.assertEqual(stopped["parts"],SALT["parts"])

    def test_review_failure_respects_cap_and_never_adopts_unverified_edits(self):
        bad=named_reviews(*ROLES)
        bad["reviews"][3]["reason"]="https://sensitive.example/hidden"
        for limit in (1,2):
            r,post=perform({},{"sections":EDIT},*([bad]*2),*([{}]*4),rounds=limit)
            self.assertEqual(post.call_count,limit*4)
            self.assertEqual(len(r["revisions"]),limit)
            self.assertEqual(r["parts"],SALT["parts"])
            self.assertEqual(r["judgments"],SALT["judgments"])
            self.assertNotIn("sensitive.example",str(r)+str(post.call_args_list))
            self.assertNotIn(TEXT[0],markdown(r))
            self.assertIn("复核「辨析」的 reason",str(r["log"]))
        for answers in [({},{}),({"insufficient":True},),({"sections":EDIT},Mock(status_code=401)),
                        ({"sections":EDIT},Mock(status_code=503),Mock(status_code=503))]:
            r,post=perform(*answers,rounds=2)
            self.assertEqual(post.call_count,len(answers))
            self.assertEqual(len(r["revisions"]),1)
            self.assertEqual(r["parts"],SALT["parts"])

    def test_review_map_requires_unambiguous_names_and_explicit_judgment(self):
        mapping={role:dict(code=" s ",reason="核对"+role) for role in reversed(ROLES)}
        r,_=perform({"sections":EDIT},{"reviews":mapping})
        self.assertEqual(r["parts"],EDIT)
        self.assertEqual(r["judgments"][0],dict(code="S",reason="核对导语"))
        mapping["原理"]["role"]="导语"
        r,_=perform({"sections":EDIT},{"reviews":mapping},{"reviews":mapping})
        self.assertIn("内部 role 不一致",str(r["log"]))
        self.assertEqual(r["parts"],SALT["parts"])

    def test_partial_replay_prioritizes_evidence_and_keeps_other_sections(self):
        app=Studio(Store())
        self.addCleanup(app.close)
        previous=app.handle(dict(action="replay",key="salt_partial"))
        self.assertEqual(previous["quality"]["size"],375)
        self.assertIn("盐度变化方向",str(previous["quality"]["checks"][2]))
        self.assertEqual(len(previous["cards"]),3)
        r,p=perform({"sections":[WITH_EXTRA[i] for i in (0,2,3)]},REVIEW,previous=previous)
        plan=json.loads(p.call_args_list[0].kwargs["json"]["messages"][1]["content"])["plan"]
        self.assertEqual([g["role"] for g in plan],["导语","实例","辨析"])
        self.assertEqual(r["revisions"][0]["changed"],["导语","实例","辨析"])
        for i in (1,4):
            self.assertEqual(r["parts"][i],previous["parts"][i])
        self.assertIn("实际执行 1 轮，授权上限 1 轮",markdown(r))
        self.assertIn("已达到本次授权的退修上限",str(r["log"]))

    def test_direction_checks_compare_same_subject_and_quantity(self):
        basis="亚马逊河将大量淡水带入海洋，能降低附近的盐度。强烈蒸发能使其他海域更咸。"
        self.assertTrue(opposite_effect("亚马逊河的输入会使海水变得更咸。",basis))
        self.assertFalse(opposite_effect("亚马逊河的输入会使当地盐度降低。",basis))
        self.assertFalse(opposite_effect("亚马逊河的输入不会使海水更咸。",basis))
        self.assertFalse(opposite_effect("亚马逊河附近的水温会升温。",basis))
        self.assertFalse(opposite_effect("另一条河入海后，这一海域的盐度会升高。",basis))
        self.assertTrue(opposite_effect("蓝山水库在夏季升温。","蓝山水库在夏季降温。"))

    def test_two_rounds_prioritize_remaining_evidence_before_polish(self):
        first=deepcopy(EDIT)
        first[1]["text"]=TEXT[1].replace("。","，")
        audit=deepcopy(REVIEW)
        audit["reviews"][3]=dict(code="U",reason="缺少依据")
        r,p=perform({"sections":first},audit,{"sections":[EDIT[3]]},REVIEW,rounds=2)
        a,b=r["revisions"]
        self.assertEqual(a["pending"],["辨析"])
        self.assertEqual(a["deferred"],["原理"])
        self.assertEqual(list(b["issues"]),["辨析"])
        self.assertEqual(b["pending"],["原理"])
        self.assertEqual(r["parts"][1],first[1])
        self.assertIn("实际执行 2 轮，授权上限 2 轮",str(r["log"]))

    def test_out_of_order_reviews_are_assigned_by_section_name(self):
        reviews=[dict(role=role,code="U" if role=="辨析" else "S",reason="针对"+role) for role in ROLES]
        r,_=perform({"sections":EDIT},{"reviews":reviews[::-1]})
        self.assertEqual(list(r["revisions"][0]["retained"]),["辨析"])
        self.assertEqual(r["judgments"][0]["reason"],"针对导语")
        self.assertEqual(r["judgments"][4]["reason"],"针对结语")
        reviews[1]["role"]="实例"
        r,_=perform({"sections":EDIT},{"reviews":reviews},{"reviews":reviews})
        self.assertEqual(r["parts"],SALT["parts"])
        self.assertFalse(r["revisions"][0]["accepted"])

    def test_partial_acceptance_keeps_old_text_refs_and_opinion_together(self):
        first=deepcopy(REVIEW)
        first["reviews"][3]=dict(code="U",reason="对比缺少依据")
        r,post=perform({"sections":EDIT},first)
        expected=deepcopy(EDIT)
        expected[3]=SALT["parts"][3]
        self.assertEqual(r["parts"],expected)
        self.assertEqual(r["judgments"][3],SALT["judgments"][3])
        self.assertEqual(r["judgments"][2],REVIEW["reviews"][2])
        h=r["revisions"][0]
        self.assertEqual(h["state"],"部分采纳")
        self.assertEqual(h["changed"],["导语","原理","实例","结语"])
        self.assertEqual(h["pending"],["辨析"])
        self.assertIn("对比缺少依据",h["retained"]["辨析"])
        self.assertEqual(r["quality"],assess(r["task"],expected,r["cards"],r["judgments"]))
        self.assertEqual(h["after"],r["quality"])
        self.assertNotEqual(h["candidate"],r["quality"])
        self.assertIn("部分采纳",markdown(r))
        self.assertIn("仍需处理　辨析",markdown(r))
        self.assertEqual(post.call_count,2)

    def test_retry_only_failed_section_preserves_first_pass_and_evidence(self):
        first=deepcopy(REVIEW)
        first["reviews"][3]=dict(code="C",reason="比较对象有误")
        get=Mock(return_value=" ".join(NASA["anchors"]))
        r,post=perform({"sections":EDIT},first,{"sections":[WITH_EXTRA[3]]},REVIEW,rounds=2,lookup=get)
        self.assertEqual(post.call_count,4)
        get.assert_called_once_with(NASA["url"],{})
        second=json.loads(post.call_args_list[2].kwargs["json"]["messages"][1]["content"])
        self.assertEqual([g["role"] for g in second["plan"]],["辨析"])
        self.assertIn("比较对象有误",str(second["plan"]))
        self.assertEqual(second["original"][3],SALT["parts"][3])
        self.assertEqual(second["original"][2],EDIT[2])
        self.assertEqual(len(second["materials"]),3)
        a,b=r["revisions"]
        self.assertEqual(b["original"],second["original"])
        self.assertEqual(a["after"],b["before"])
        self.assertEqual(b["changed"],["辨析"])
        self.assertEqual(b["pending"],[])
        self.assertEqual(r["parts"],WITH_EXTRA)
        self.assertEqual(r["fetched"],1)
        self.assertIn("第 2 轮 · 已采纳",markdown(r))

    def test_only_one_pending_section_can_retry_when_first_change_is_rejected(self):
        previous,_=perform({"sections":EDIT},REVIEW)
        previous["parts"][3]=deepcopy(SALT["parts"][3])
        previous["judgments"][3]=SALT["judgments"][3]
        bad=deepcopy(REVIEW)
        bad["reviews"][3]=dict(code="U",reason="缺证")
        r,p=perform({"sections":[EDIT[3]]},bad,{"sections":[EDIT[3]]},REVIEW,previous=previous,rounds=2)
        self.assertEqual(p.call_count,4)
        self.assertEqual([h["state"] for h in r["revisions"]],["保留上一版","已采纳"])
        self.assertEqual(r["parts"],EDIT)
        self.assertEqual(r["revisions"][0]["after"],r["revisions"][1]["before"])

    def test_partial_acceptance_survives_new_request_and_service_failure(self):
        bad=deepcopy(REVIEW)
        bad["reviews"][3]=dict(code="U",reason="缺证")
        previous,_=perform({"sections":EDIT},bad)
        r,p=perform(Mock(status_code=401),previous=previous,rounds=2)
        self.assertEqual(r["parts"],previous["parts"])
        self.assertEqual(r["judgments"],previous["judgments"])
        self.assertEqual(list(r["revisions"][0]["issues"]),["辨析"])
        self.assertEqual(r["calls"],1)
        self.assertIn("保留上一版",markdown(r))

    def test_new_article_to_revision_with_supplement_and_reassessment(self):
        previous=deepcopy(SALT)
        previous["parts"]=[]
        first=deepcopy(SALT["parts"][:2])
        last=deepcopy(SALT["parts"][2:])
        records=[dict(focus="盐的来源",keep=[1,2]),{"sections":first},{"sections":last},
                 {"sections":last},{"reviews":SALT["judgments"]},{"sections":WITH_EXTRA},REVIEW]
        post=Mock(side_effect=[reply(row) for row in records])
        get=Mock(return_value=" ".join(NASA["anchors"]))
        with patch("provider.time.sleep"):
            r=compose(TITLE,"普通读者",500,snapshot=previous,model=Qwen("only-test",post=post),
                      consent=True,rounds=1,supplement=True,get=get)
        self.assertEqual(r["calls"],7)
        get.assert_called_once_with(NASA["url"],{})
        self.assertEqual(r["fetched"],1)
        self.assertEqual(r["revisions"][0]["before"]["size"],436)
        self.assertEqual(r["revisions"][0]["added"],[3])
        self.assertEqual(r["parts"][3]["refs"],[2,3])
        self.assertIn("NASA",markdown(r))
        self.assertIn("已采纳",markdown(r))
        self.assertIn("35克/升",str(r["revisions"][0]["issues"]["辨析"]))
        self.assertNotIn("35克/升",str(r["parts"]))
        self.assertEqual(len(previous["cards"]),2)

    def test_two_rounds_only_when_problems_remain(self):
        first=deepcopy(EDIT)
        first[1]["text"]=TEXT[1].replace("。","，")
        r,p=perform({"sections":first},REVIEW,{"sections":[EDIT[1]]},REVIEW,rounds=2)
        self.assertEqual(p.call_count,4)
        self.assertEqual(len(r["revisions"]),2)
        self.assertEqual(r["revisions"][0]["after"],r["revisions"][1]["before"])
        self.assertEqual(r["revisions"][1]["original"],first)
        self.assertEqual(r["parts"],EDIT)
        self.assertEqual(list(r["revisions"][1]["issues"]),["原理"])

    def test_second_round_failure_does_not_lose_first_improvement(self):
        first=deepcopy(EDIT)
        first[1]["text"]=TEXT[1].replace("。","，")
        r,p=perform({"sections":first},REVIEW,Mock(status_code=401),rounds=2)
        self.assertEqual(p.call_count,3)
        self.assertEqual([t["accepted"] for t in r["revisions"]],[True,False])
        self.assertEqual(r["parts"],first)
        self.assertEqual(r["quality"],r["revisions"][0]["after"])

    def test_evidence_gap_excludes_abstract_without_units(self):
        def missing(url,params):
            if url in PAGES:return "正文已经变化"
            if url==OPENSTAX:return []
            return {"message":{"items":[{"title":["Measurements of Salinity in the Coastal Ocean"],
                "DOI":"10.1234/measurement","abstract":"Measurements of ocean salinity near rivers are useful in considering coastal runoff and mixing."}]}}
        r,_=perform({"sections":EDIT},REVIEW,lookup=missing)
        self.assertEqual(r["fetched"],0)
        self.assertIn("未发现新增依据",str(r["log"]))

    def test_salt_round_and_export(self):
        old=deepcopy(SALT)
        r,post=perform({"sections":EDIT},REVIEW,rounds=2)
        self.assertEqual(r["calls"],2)
        self.assertEqual(SALT,old)
        self.assertEqual(r["method"],"千问退修稿")
        self.assertEqual(r["parts"],EDIT)
        self.assertEqual(len(r["revisions"]),1)
        h=r["revisions"][0]
        self.assertEqual(h["original"],SALT["parts"])
        self.assertIn("35克/升",str(h["issues"]))
        self.assertTrue(h["accepted"])
        self.assertGreater(r["quality"]["total"],h["before"]["total"])
        self.assertEqual(r["quality"]["size"],sum(len(t.replace(" ","")) for t in TEXT))
        self.assertIn("本轮修改前的正文",markdown(r))
        self.assertIn("亚马逊河",markdown(r))
        self.assertNotIn("亚马逊河",str(r["parts"]))
        self.assertNotIn("local-test",str(r))
        self.assertIn("original",post.call_args_list[0].kwargs["json"]["messages"][1]["content"])
        self.assertIn("无需退修",str(r["log"]))
        next_result,next_post=perform(previous=r)
        self.assertEqual(next_result["calls"],0)
        next_post.assert_not_called()

    def test_scoped_supplement_and_exclusion(self):
        requests=[]
        def get(url,params):
            requests.append((url,params))
            return local_lookup(url,params)
        r,post=perform({"sections":EDIT},REVIEW,lookup=get)
        self.assertEqual(r["fetched"],1)
        self.assertEqual(r["revisions"][0]["added"],[3])
        self.assertEqual([c["id"] for c in r["cards"]],[1,2,3])
        self.assertTrue(r["cards"][2]["publisher"].startswith("OpenStax"))
        self.assertEqual(len(requests),3)
        self.assertNotIn("亚马逊河",str(requests))
        self.assertNotIn("地中海",str(requests))
        self.assertNotIn("local-test",str(requests))
        self.assertIn("measurements",requests[-1][1]["query.title"])
        for call in post.call_args_list:
            data=json.loads(call.kwargs["json"]["messages"][1]["content"])
            self.assertEqual([c["id"] for c in data["materials"]],[1,2,3])

    def test_failed_lookup_keeps_existing_sources(self):
        def offline(*args):raise TimeoutError
        r,_=perform({"sections":EDIT},REVIEW,lookup=offline)
        self.assertEqual(r["fetched"],0)
        self.assertTrue(r["revisions"][0]["accepted"])
        self.assertIn("未发现新增依据",str(r["log"]))

    def test_reject_incorrect_units_new_risk_and_review_error(self):
        self.assertIn("35克/千克",measures("平均每千克海水约含 35 克溶解盐"))
        self.assertIn("35克/升",measures("每升海水含35克盐"))
        self.assertNotIn("1",measures("海水[1]"))
        bad=deepcopy(EDIT)
        bad[2]["text"]=bad[2]["text"].replace("35 克","35 克/升")
        failed=deepcopy(REVIEW)
        failed["reviews"][1]["code"]="U"
        for first,second,index in [(bad,REVIEW,2),(EDIT,failed,1)]:
            r,_=perform({"sections":first},second)
            self.assertEqual(r["parts"][index],SALT["parts"][index])
            self.assertEqual(r["parts"][0],EDIT[0])
            self.assertEqual(r["revisions"][0]["state"],"部分采纳")
            self.assertEqual(r["calls"],2)
            self.assertIn("保留原文",markdown(r))
        r,_=perform({"sections":EDIT},Mock(status_code=401),rounds=2)
        self.assertEqual(r["parts"],SALT["parts"])
        self.assertFalse(r["revisions"][0]["accepted"])
        self.assertEqual(r["status"],"待补引用")
        self.assertIn("保留上一版",markdown(r))

    def test_no_credit_for_unknown_ref_and_unsafe_candidate(self):
        for change in (dict(refs=[99]),dict(text="https://example.org "+"未经授权的字段"*10)):
            bad=deepcopy(EDIT)
            bad[2].update(change)
            r,_=perform({"sections":bad},{"sections":bad},REVIEW)
            self.assertEqual(r["parts"][2],SALT["parts"][2])
            if "refs" in change:
                self.assertEqual(r["revisions"][0]["state"],"部分采纳")
                self.assertNotIn("〔E99〕",markdown(r))
            else:
                self.assertFalse(r["revisions"][0]["accepted"])
                self.assertEqual(r["parts"],SALT["parts"])
            self.assertNotIn("未经授权的字段",str(r))

    def test_language_only_edits_have_no_remote_search(self):
        clean,_=perform({"sections":EDIT},REVIEW)
        clean["parts"][1]["text"]=TEXT[1].replace("。","，")
        r,post=perform({"sections":[EDIT[1]]},REVIEW,previous=clean,lookup=blocked)
        self.assertEqual(r["revisions"][0]["changed"],["原理"])
        d=json.loads(post.call_args_list[0].kwargs["json"]["messages"][1]["content"])
        self.assertEqual([g["role"] for g in d["plan"]],["原理"])

    def test_stop_if_insufficient_or_invalid_settings(self):
        r,_=perform({"insufficient":True})
        self.assertEqual(r["calls"],1)
        self.assertIn("仍缺少",str(r["notes"]))
        for bad in (-1,3,True,0,"1"):
            with self.assertRaises(ValueError):
                perform(rounds=bad)
        m=Qwen("local-test",post=blocked)
        for options in (dict(rounds=1,revise_only=True),dict(rounds=1,supplement=True),
                        dict(rounds=1,snapshot=SALT,supplement=1)):
            with self.assertRaises(ValueError):
                compose(TITLE,"普通读者",500,consent=True,model=m,**options)
        self.assertEqual(m.calls,0)

    def test_existing_job_api_does_not_accept_replacement_draft(self):
        app=Studio(Store())
        self.addCleanup(app.close)
        original=app.handle(dict(action="replay",key="salt"))
        d=dict(action="start",mode="article",key="article",sourceRid=original["rid"],online=True,
               question=TITLE,reader="普通读者",length=500,reviseOnly=True,rounds=1,
               parts=["禁止替换"],password="local-test")
        with self.assertRaises(ValueError):
            app.handle(d)
        post=Mock(side_effect=[reply({"sections":EDIT}),reply(REVIEW)])
        with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)):
            job=app.handle(dict(d,consent=True))
            app.jobs[job["job"]][0].result(timeout=4)
            r=app.handle(dict(action="status",**job))
        self.assertNotIn("禁止替换",str(post.call_args_list))
        self.assertEqual(r["calls"],2)
        self.assertEqual(r["parts"],EDIT)
        self.assertNotEqual(r["rid"],original["rid"])
        self.assertEqual(app.store.read(original["rid"])["parts"],SALT["parts"])
