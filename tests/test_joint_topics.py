"""并列问题的资料、正文、引用和自动修改回归测试。所有外部请求均模拟。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from article import compose, markdown
from factcheck import inspect_section, propose
from provider import Qwen
from research import (OPENSTAX, CROSSREF, answer_fit, collect, component_sources, profile_for,
                      supplement)
from review import ROLES, assess
from test_revision import reply, named_reviews


QUESTION="为什么会打雷下雨？"
PROFILE=profile_for(QUESTION)
PAGES=PROFILE["pages"]
TASK=dict(title=QUESTION,reader="普通读者",length=500)


def lookup(url,params):
    if url==OPENSTAX:
        return []
    if url==CROSSREF:
        return {"message":{"items":[]}}
    return " ".join(next(page["anchors"] for page in PAGES if page["url"]==url))


def sections():
    # 故意写足五节，只解释雷声。标题含“下雨”、结语提到降雨，都不算回答了成因。
    text=[
        "一道闪电划过天空，随后传来一阵雷声。这种声音从何而来？要弄懂这个问题，我们可以先看看闪电经过时，周围的空气发生了什么变化。",
        "闪电在空气中放电时，沿途空气会在很短的时间里受热。受热的空气迅速膨胀。闪电过后，空气又很快冷却收缩。这一连串剧烈的变化会产生声波。当声波传到我们耳边，就听到了雷声。这个过程把一道闪电与我们听到的响声联系了起来。",
        "试着想象一道很长的闪电。它在空中经过的各段路径，离你的距离可能并不一样。离你最近的那一部分先传来声音，远处的声音稍后才到。把这些来自不同位置的声音连起来，就是一阵连续的雷声。",
        "有时我们听到的是短促的响声，有时却能听到持续的隆隆声。仅仅一道闪电，也能让声音陆续传到耳边。因此，听到一阵长长的雷声，并不能据此认定有多次闪电发生。不同位置的声音到达耳边需要的时间不一样。",
        "现在再想想打雷下雨的场景。雷声来自闪电引起的空气变化，而听到的声音持续多久，还会受到闪电不同部分离我们远近的影响。"
    ]
    return [dict(role=role,heading="打雷和下雨",text=body,refs=[1]) for role,body in zip(ROLES,text)]


class JointTopics(unittest.TestCase):
    def test_thunder_only_draft_with_unsupported_inferences(self):
        # 两个旧来源都讲雷声。即使模型逐节给出支持意见，也要检出漏答和错误推论。
        q="为什么会下雨打雷"
        cards,_=collect("为什么会打雷",None,[],True,Mock(),lookup)
        parts=sections()
        parts[1].update(text="闪电发生时，放电使空气迅速加热到几千度。空气膨胀形成声波，传来雷声。",refs=[1,2])
        parts[2]["text"]="距离近的那部分空气先受热膨胀，产生冲击波；随后，距离远的那部分空气受热膨胀，产生第二个冲击波。"
        parts[3].update(text="在暖空气中，声波传播得更快，因此雷声听起来更响亮；而在冷空气中，声波传播得较慢，雷声则显得较为沉闷。",refs=[2])
        quality=assess(dict(TASK,title=q),parts,cards,named_reviews(*ROLES)["reviews"])
        self.assertEqual(quality["topic"]["gaps"],["降雨的形成"])
        for part,issue in zip(parts[1:4],["温度依据","先后顺序","因果外推"]):
            findings=inspect_section(part,cards)
            self.assertEqual([f["kind"] for f in findings],[issue])
            candidate,changes=propose(part,cards,findings)
            self.assertTrue(changes)
            self.assertFalse(inspect_section(candidate,cards))
            for change in changes:
                self.assertIn(change["after"],cards[change["source"]-1]["brief"])
        for text in ("暖空气中声波传播得更快，不代表雷声一定更响亮。",
                     "空气出现逆温时，声波折射可能使雷声听起来更响。",
                     "距离近的部分发出的声音先传到，远处的声音随后到达。"):
            self.assertFalse(inspect_section(dict(parts[2],text=text),cards))

    def test_distinguish_single_joint_and_different_questions(self):
        for q in (QUESTION,"为什么会下雨打雷","为什么会打雷和下雨？","雷雨是怎么形成的？"):
            self.assertEqual(profile_for(q)["name"],PROFILE["name"])
        self.assertEqual(profile_for("为什么会打雷？")["name"],"雷声的产生")
        self.assertEqual(profile_for("为什么会下雨？")["name"],"降雨的形成")
        for q in ("为什么光打雷不下雨","下雨不打雷是什么原因","打雷下雨时怎么避雷"):
            self.assertIsNone(profile_for(q))

    def test_one_source_can_address_one_part_but_the_article_must_address_both(self):
        cards,n=collect(QUESTION,None,[],True,Mock(),lookup,direct=True)
        self.assertEqual(n,3)
        for card in cards[:2]:
            self.assertTrue(answer_fit(QUESTION,card["brief"],partial=True)[0])
            self.assertFalse(answer_fit(QUESTION,card["brief"])[0])
        self.assertEqual(component_sources(QUESTION,cards),{"雷声的产生":[1,3],"降雨的形成":[2]})
        self.assertTrue(answer_fit(QUESTION,"".join(c["brief"] for c in cards))[0])
        parts=sections()
        quality=assess(TASK,parts,cards)
        self.assertEqual(quality["topic"]["gaps"],["降雨的形成"])
        self.assertIn("已解释 1/2",quality["metrics"][0]["detail"])
        self.assertLessEqual(quality["metrics"][0]["score"],50)
        parts[1]["text"]+=cards[1]["brief"]
        parts[4]["refs"]=[1,2]
        self.assertEqual(assess(TASK,parts,cards)["topic"]["gaps"],["降雨的形成"])
        parts[1]["refs"]=[1,2]
        self.assertEqual(assess(TASK,parts,cards)["topic"]["score"],100)
        new=supplement(QUESTION,cards,"重选",Mock(),lookup)
        self.assertEqual([c["id"] for c in new],[1,2])
        self.assertTrue(all(component_sources(QUESTION,new).values()))

    def test_missing_rain_source_uses_backup_or_stops_before_writing(self):
        rain=PROFILE["components"][1]["pages"]
        def backup(url,params):
            return "" if url==rain[0]["url"] else lookup(url,params)
        cards,n=collect(QUESTION,None,[],True,Mock(),backup,direct=True)
        self.assertEqual(n,3)
        self.assertIn(rain[1]["url"],[c["url"] for c in cards])
        def no_rain(url,params):
            return "" if url in [p["url"] for p in rain] else lookup(url,params)
        post=Mock(side_effect=AssertionError)
        with self.assertRaisesRegex(ValueError,"降雨的形成"):
            compose(QUESTION,"普通读者",500,live=True,consent=True,model=Qwen("mock",post),get=no_rain,
                    direct=True,supplement=True,rounds=1)
        post.assert_not_called()

    def test_unfixed_omission_is_visible_on_the_result_and_in_the_export(self):
        draft=sections()
        answers=[dict(focus=QUESTION,keep=[1,2,3]),dict(sections=draft[:2]),
                 dict(sections=draft[2:]),named_reviews(*ROLES)]
        post=Mock(side_effect=[reply(a) for a in answers])
        result=compose(QUESTION,"普通读者",500,live=True,consent=True,model=Qwen("mock",post),get=lookup)
        self.assertEqual(result["status"],"回答不完整")
        self.assertIn("降雨的形成",result["notes"][0])
        self.assertIn("缺少解释　降雨的形成",markdown(result))

    def test_selection_retry_and_targeted_repair_when_model_omits_rain(self):
        draft=sections()
        fixed=dict(draft[1],refs=[1,2],text=draft[1]["text"]+
                   "下雨则是另一种过程。云中的小水滴逐渐长大，上升气流无法再托住它们。水滴落下来，就形成了雨。")
        review=named_reviews(*ROLES)
        answers=[dict(focus=QUESTION,keep=[1]),dict(focus=QUESTION,keep=[1,2,3]),
                 dict(sections=draft[:2]),dict(sections=draft[2:]),review,
                 dict(sections=[fixed]),review]
        post=Mock(side_effect=[reply(a) for a in answers])
        with patch("provider.time.sleep"), patch("revision.supplement",side_effect=AssertionError):
            result=compose(QUESTION,"普通读者",500,live=True,consent=True,model=Qwen("mock",post),
                           get=lookup,direct=True,supplement=True,rounds=1)
        self.assertIn("降雨的形成",post.call_args_list[1].kwargs["json"]["messages"][-1]["content"])
        edit=json.loads(post.call_args_list[5].kwargs["json"]["messages"][1]["content"])
        self.assertEqual([p["role"] for p in edit["plan"]],["原理"])
        self.assertIn("降雨的形成",str(edit["plan"]))
        self.assertEqual(result["revisions"][0]["changed"],["原理"])
        self.assertEqual(result["quality"]["topic"]["score"],100)
        self.assertIn("下雨则是另一种过程",markdown(result))
        self.assertEqual(result["parts"][1]["refs"],[1,2])
