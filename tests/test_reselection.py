"""首页选材失败后的恢复。固定网页只模拟定位结果，示例段落只用于测试。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from article import compose, markdown
from provider import Qwen
from research import profile_for, answer_fit, related_pack, OPENSTAX, CROSSREF
from review import ROLES
from test_revision import reply, REVIEW


BLUE="海水为什么是蓝色的？"
PAGES=profile_for(BLUE)["pages"]
REJECT=dict(focus="缺少直接解释",keep=[])
ACCEPT=dict(focus="海水对光的吸收和散射",keep=[1])
PLAN=dict(english="coffee bitterness",alternate="coffee bitter compounds")


def page_lookup(url,params):
    page=next(p for p in PAGES if p["url"]==url)
    assert params=={}
    return " ".join(page["anchors"])


def article_rows():
    paragraphs=[
        ("光从哪里来","海水看起来是蓝色的，与水吸收红光、部分蓝光返回水面有关。站在海边，我们看到的是从水里出来的光。要理解它的颜色，就要跟随阳光走进海水看看。"),
        ("阳光进了水","阳光进入海水以后，一部分光会被吸收。还有一部分光改变方向，有的继续深入水下，有的向水面返回。这种改变传播方向的现象叫作散射。水本身能吸收大部分红光。假如水中吸收蓝光的颗粒很少，返回水面的光中就有较多的蓝光。"),
        ("观察水中的颗粒","想象你在一片清澈的海域，低头看到脚下的海水显出蓝色。怎样用刚才的过程解释眼前的景象？看看水中的颗粒和浮游植物，就能找到线索。如果水里能够吸收蓝光的颗粒比较少，就有更多的蓝光可以返回水面。"),
        ("海水也会变色","海水并不总是蓝色的。在一些靠近岸边的海域，海水可能呈现绿色或褐色。这里还需要考虑水中的藻类与泥沙。这些颗粒会参与光的吸收和散射，改变离开水面的光。不同地方的海水因而会有不同的颜色。"),
        ("回到岸边","再看海水时，可以想一想，阳光中的哪些颜色被吸收了？又有哪些光回到了眼前？水本身对红光的吸收是理解海水颜色的关键。再看水中的颗粒对蓝光的影响，就能理解海水为什么有时显得很蓝。")]
    return [dict(role=r,heading=h,text=t,refs=[1]) for r,(h,t) in zip(ROLES,paragraphs)]


def run(answers,get=page_lookup,question=BLUE):
    post=Mock(side_effect=[reply(a) for a in answers])
    with patch("provider.time.sleep"):
        result=compose(question,"普通读者",500,get=get,live=True,direct=True,rounds=1,
                       consent=True,supplement=True,model=Qwen("local-test",post=post))
    req=[json.loads(x.kwargs["json"]["messages"][1]["content"]) for x in post.call_args_list]
    return result,req


class SelectionRecovery(unittest.TestCase):
    def test_blue_is_separate_from_salt_sky_and_blue_objects(self):
        for q in (BLUE,"为什么大海看起来是蓝色的？","海水为何呈蓝色","Why is the ocean blue?"):
            self.assertEqual(profile_for(q)["pages"],PAGES)
        self.assertEqual(profile_for("海水为什么是咸的？")["name"],"海水盐分来源")
        self.assertIsNone(profile_for("为什么天空是蓝色的？"))
        self.assertIsNone(related_pack("海水为什么是蓝色的，和瑞利散射有关吗？"))
        for text in ("海水中蓝色塑料的分布受到海流影响，导致不同海域数量不同。",
                     "海水中的盐由河流带入，经过漫长的积累形成。","天空呈蓝色与光的散射有关。"):
            self.assertFalse(answer_fit(BLUE,text)[0])
        for page in PAGES:
            self.assertTrue(answer_fit(BLUE,page["brief"])[0])

    def test_blue_success_does_not_start_extra_requests(self):
        get=Mock(side_effect=page_lookup)
        rows=article_rows()
        for row in rows:
            row["refs"]=[1,2]
        r,req=run([dict(ACCEPT,keep=[1,2]),dict(sections=rows[:2]),dict(sections=rows[2:]),REVIEW],get)
        self.assertEqual(len(req),4)
        self.assertFalse(r["reselected"])
        self.assertEqual(get.call_count,2)
        self.assertTrue(r["reviewed"])
        self.assertEqual(len(r["parts"]),5)

    def test_rejected_batch_replaced_by_a_fresh_source_before_writing(self):
        get=Mock(side_effect=page_lookup)
        rows=article_rows()
        r,req=run([REJECT,ACCEPT,dict(sections=rows[:2]),dict(sections=rows[2:]),REVIEW],get)
        self.assertEqual(get.call_count,3)
        self.assertEqual([len(x["materials"]) for x in req],[2,1,1,1,1])
        self.assertEqual(r["calls"],5)
        self.assertTrue(r["reselected"])
        self.assertIn("重新选材",str(r["log"]))
        self.assertEqual(r["selectedIds"],[1])
        self.assertEqual(r["cards"][0]["url"],PAGES[2]["url"])
        for page in PAGES[:2]:
            self.assertNotIn(page["brief"],str(req[1:]))
            self.assertNotIn(page["url"],markdown(r))
        self.assertEqual(r["quality"]["topic"]["score"],100)

    def test_reselection_and_revision_share_one_lookup(self):
        get=Mock(side_effect=page_lookup)
        rows=article_rows()
        bad=dict(reviews=[dict(code="U",reason="未核实") for _ in ROLES])
        r,_=run([REJECT,ACCEPT,dict(sections=rows[:2]),dict(sections=rows[2:]),bad,dict(insufficient=True)],get)
        self.assertEqual(get.call_count,3)
        self.assertEqual(r["revisions"][0]["added"],[])
        self.assertIn("选材时已补查",str(r["log"]))

    def test_no_third_selection_or_unverified_draft(self):
        with self.assertRaisesRegex(ValueError,"两批共 3 条.*请求千问 2 次"):
            run([REJECT,REJECT])
        def gone(url,params):
            if url in (PAGES[0]["url"],PAGES[1]["url"]):
                return page_lookup(url,params)
            raise TimeoutError
        with self.assertRaisesRegex(ValueError,"补查未取得新的相关资料.*请求千问 1 次"):
            run([REJECT],gone)

    def test_open_question_uses_only_safe_topic_terms_and_new_sources(self):
        calls=[]
        def get(url,params):
            calls.append((url,params))
            if url==OPENSTAX:
                return []
            self.assertEqual(url,CROSSREF)
            old=[dict(DOI=f"10.1234/old{i}",title=["Coffee bitterness and roasting"],
                     abstract=f"Coffee bitterness is due to roasting and the extraction of compounds in sample {i}.")
                 for i in ("light","dark")]
            new=dict(DOI="10.1234/new",title=["Bitter compounds and coffee bitterness"],
                     abstract="Bitter compounds that contribute to coffee bitterness are formed during roasting.")
            return {"message":{"items":old+([new] if len(calls)>2 else [])}}
        with self.assertRaisesRegex(ValueError,"两批共 3 条"):
            run([PLAN,dict(REJECT,focus="do not send this"),REJECT],get,"咖啡为什么是苦的？")
        self.assertEqual(len(calls),4)
        self.assertIn(PLAN["alternate"],calls[-1][1]["query.title"])
        self.assertNotIn("do not send",str(calls))
        self.assertNotIn("local-test",str(calls))
        calls.clear()
        with self.assertRaisesRegex(ValueError,"请求千问 4 次"):
            run([{},dict(PLAN,alternate="https://example.invalid/secret"),REJECT,{}],get,"咖啡为什么是苦的？")
        self.assertNotIn("secret",str(calls))
