"""用失败案例和新题检查检索、筛选、资料复用。全程禁止真实网络。"""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from article import compose, markdown
from main import Studio
from provider import Qwen, MODEL
from repository import Store
from research import OPENSTAX, CROSSREF, PAGES, profile_for, query_plan, answer_fit, terms
from review import assess

QUESTION = "海水为什么是咸的？"
EXTENDED = QUESTION+"（origin of ocean salinity）"
OFF_TOPIC = [
    ("海水抽水蓄能技术的应用前景","海水抽水蓄能技术是储存电力的一种方式，海水资源丰富，为这一技术提供了便利条件。"),
    ("Origin of primordial water and ocean salinity","This paper considers the origin of primordial water at the time of Earth's formation."),
    ("Ocean Energy and Salinity Gradient Energy","Ocean energy can come from waves, tides and mixing waters with different salinity."),
    ("Progress in Ocean Salinity Science","2018 Ocean Salinity Science Conference, Paris, France, November 2018."),
]
ON_TOPIC = ("Salt sources in the ocean",
            "Many dissolved salts enter the ocean when rivers carry products of rock weathering into seawater.")


def works(rows):
    return {"message":{"items":[dict(title=[t],abstract=b,DOI=f"10.1234/paper{i}") for i,(t,b) in enumerate(rows)]}}


def pages_only(url, params):
    if url not in PAGES:
        raise AssertionError("资料充足时不应再次查询")
    page = next(p for p in profile_for(QUESTION)["pages"] if p["url"] == url)
    return " ".join(page["anchors"])


def dry_run(question=QUESTION,get=pages_only,model=None):
    return compose(question,"普通读者",500,get=get,consent=True,live=True,model=model)


class Retrieval(unittest.TestCase):
    def test_question_alone_plans_search_and_writes_with_traceable_sources(self):
        from test_revision import reply, EDIT, REVIEW
        topic="咖啡为什么是苦的？"
        keywords="coffee bitterness"
        calls=[]
        def lookup(url,params):
            calls.append((url,params))
            if url==OPENSTAX:
                return []
            self.assertEqual(url,CROSSREF)
            return works([("Coffee bitterness and roasting",
                "Coffee bitterness is due to several compounds formed during roasting and extraction."),
                ("Influence of brewing on coffee bitterness",
                "The bitterness of coffee depends on the compounds extracted during brewing.")])
        paragraphs=[
            ("苦味从哪来","咖啡之所以苦，是因为杯中含有多种带苦味的物质。喝到苦味时，可以把目光从杯中移向咖啡豆。那些物质怎样形成，又是怎样进入水中的呢？"),
            ("从烘焙说起","理解咖啡的苦味，可以从烘焙和冲泡这两个过程说起。烘焙时，咖啡豆里会形成一些带有苦味的化合物。这里说的苦味物质，指的是多种化合物的合称。这时候，我们说的是豆子里发生的变化。要解释杯子里的味道，还要看这些物质怎样从豆子里进入水中。这个过程发生在冲泡时。"),
            ("观察冲泡过程","把水倒在咖啡粉上，想象一下，哪些物质会随着水进入杯子？冲泡时，水能从咖啡粉里带走一部分物质。人们把这个过程叫作萃取。溶出的物质当中就有带苦味的成分。这样就能把烘焙时形成的物质和喝到的苦味联系起来了。"),
            ("两个环节的区别","谈到咖啡的苦味，形成苦味物质和把它们带进杯子是两件事。前者关注的是烘焙，后者关注的是冲泡。只知道豆子里有哪些成分，还不能确定杯中的苦味如何。还得知道冲泡时究竟溶出了哪些物质。"),
            ("回到杯中","再喝一口咖啡，试着沿着苦味往回想。水带出了多种物质，其中有些是在烘焙时形成的。把这两个环节连起来，就能理解苦味的来历。")]
        rows=[dict(row,heading=h,text=t) for row,(h,t) in zip(EDIT,paragraphs)]
        post=Mock(side_effect=[reply(o) for o in (dict(english=keywords),dict(focus="咖啡的苦味来源",keep=[1,2]),
                        dict(sections=rows[:2]),dict(sections=rows[2:]),REVIEW)])
        with patch("provider.time.sleep"):
            r=compose(topic,"普通读者",500,get=lookup,model=Qwen("local-test",post=post),
                direct=True,consent=True,live=True,supplement=True,rounds=1)
        self.assertEqual(calls[1][1]["query.title"],keywords)
        self.assertNotIn("local-test",str(calls)+str(r))
        self.assertEqual(r["calls"],5)
        self.assertEqual(r["fetched"],2)
        self.assertEqual(r["quality"]["topic"]["score"],100)
        self.assertIn("人工核对译意",str(r["quality"]["suggestions"]))
        self.assertTrue(r["quality"]["needs_review"])
        self.assertFalse(r["revisions"])
        self.assertEqual(r["supplied"],[])
        self.assertEqual(len(r["parts"]),5)
        self.assertTrue(r["reviewed"])
        self.assertIn(topic,markdown(r))

    def test_direct_retrieval_uses_local_notes_only_for_connection_failure(self):
        from research import collect
        trace=Mock()
        cards,n=collect(QUESTION,None,[],True,trace,Mock(side_effect=TimeoutError),direct=True)
        self.assertEqual(n,0)
        self.assertEqual(len(cards),2)
        self.assertTrue(all(c["kind"]=="本地摘述" and "anchors" not in c for c in cards))
        def changed(url,params):
            if url in PAGES:return "页面内容已变化"
            if url==OPENSTAX:return []
            return works(OFF_TOPIC)
        self.assertEqual(collect(QUESTION,None,[],True,trace,changed,direct=True),([],0))

    def test_direct_never_sends_a_key_or_generated_url_to_search(self):
        from test_revision import reply
        sent=[]
        def lookup(url,params):
            sent.append(params)
            raise TimeoutError
        bad={"english":"https://invalid.example/secret"}
        post=Mock(side_effect=[reply(bad),reply(bad)])
        args=dict(get=lookup,model=Qwen("local-test",post=post),direct=True,live=True,supplement=True,rounds=1)
        with self.assertRaisesRegex(ValueError,"同意"):
            compose("咖啡为什么苦","普通读者",500,**args)
        with self.assertRaises(ValueError):
            compose("我的密钥 sk-secret","普通读者",500,consent=True,**args)
        post.assert_not_called()
        self.assertFalse(sent)
        with patch("provider.time.sleep"),self.assertRaisesRegex(ValueError,"请求千问 2 次"):
            compose("咖啡为什么苦","普通读者",500,consent=True,**args)
        self.assertNotIn("secret",str(sent))
        self.assertNotIn("local-test",str(sent))

    def test_both_titles_without_manual_english(self):
        for q in (QUESTION,EXTENDED,"大海里的盐从哪里来？","为什么海水会咸？"):
            r=dry_run(q)
            self.assertEqual(r["fetched"],2)
            self.assertEqual(r["calls"],0)
            self.assertEqual(r["quality"]["topic"]["score"],100)
            self.assertIn("岩石",markdown(r))
            self.assertIn("预编中文摘述",markdown(r))
            self.assertIn("盐分来源",str(r["log"]))
        self.assertEqual(query_plan(QUESTION,None),query_plan(EXTENDED,None))
        self.assertNotEqual(*query_plan(QUESTION,None))
        self.assertEqual(profile_for("海水为什么是蓝色的？")["name"],"海水的颜色")
        for other in ("海水中的蓝色塑料为什么会移动？","如何进行海水淡化？","海水抽水蓄能发电原理","海水为什么会结冰"):
            self.assertIsNone(profile_for(other))
        self.assertIn("苦",terms("咖啡为什么是苦的",None)[0])

    def test_all_bad_stops_instead_of_making_a_draft(self):
        calls=[]
        def bad(url,params):
            if url in PAGES:
                return "只有标题，没有原文对应段落。"
            if url==OPENSTAX:
                return []
            calls.append(params["query.title"])
            return works(OFF_TOPIC)
        m=Mock(calls=0)
        for q in (QUESTION,EXTENDED):
            with self.assertRaisesRegex(ValueError,"停止写作"):
                dry_run(q,bad,m)
        m.ask.assert_not_called()
        self.assertEqual(len(calls),4)
        self.assertNotEqual(calls[0],calls[1])

    def test_salt_example_and_conditions_require_matching_anchors(self):
        r=dry_run()
        self.assertIn("35 克",r["cards"][1]["brief"])
        self.assertIn("蒸发",r["cards"][1]["brief"])
        def missing_evaporation(url,params):
            if url not in PAGES:
                raise TimeoutError
            return pages_only(url,params).replace("evaporation","")
        r=dry_run(get=missing_evaporation)
        self.assertNotIn("斯克里普斯海洋研究所",[c["publisher"] for c in r["cards"]])
        self.assertIn("关键段落未能全部定位",str(r["log"]))

    def test_requery_recovers_and_reports_exclusions(self):
        def recover(url,params):
            if url in PAGES or url==OPENSTAX:
                raise TimeoutError
            if params["query.title"]=="origin ocean salinity":
                return works(OFF_TOPIC)
            return works([ON_TOPIC,ON_TOPIC])
        r=dry_run(get=recover)
        self.assertEqual(len(r["cards"]),1)
        self.assertEqual(r["cards"][0]["title"],ON_TOPIC[0])
        self.assertIn("换词补检",str(r["log"]))
        self.assertIn("会议或目录信息",str(r["log"]))
        self.assertNotIn("Conference",markdown(r))

    def test_relevance_gate_on_older_bad_draft(self):
        for title,text in OFF_TOPIC:
            cards=[dict(id=1,brief=text,title=title,url="https://doi.org/10.1234/test",kind="Crossref 摘要")]
            parts=[dict(role="原理",text=text,heading="",refs=[1])]
            q=assess(dict(title=QUESTION,reader="普通读者",length=500),parts,cards)
            self.assertEqual(q["topic"]["score"],0)
            self.assertEqual(q["metrics"][2]["score"],0)
            self.assertTrue(q["needs_review"])
        self.assertFalse(answer_fit(QUESTION,"海水的盐度与海水的咸味都值得我们研究。")[0])
        self.assertTrue(answer_fit("茶水为什么是苦的","茶水的苦味来自某些可溶物质。")[0])

    def test_other_sources_and_topics(self):
        self.assertFalse(answer_fit("海洋为什么会有潮汐？",
                    "Charged binaries are subject to gravitational tides in orbit.")[0])
        self.assertFalse(answer_fit("什么是黑洞？","We calculate an event horizon formula of a black hole.")[0])
        for query in ["什么是黑洞","地球为什么有极光","涨潮的原因是什么"]:
            profile=profile_for(query)
            def one(url,params):
                if url in PAGES:
                    return " ".join(profile["pages"][0]["anchors"])
                raise TimeoutError
            r=dry_run(query,one)
            self.assertEqual(r["fetched"],1)
            self.assertTrue(r["cards"][0]["anchors"])
            self.assertEqual(r["quality"]["topic"]["score"],100)

    def test_selection_can_stop_before_writing(self):
        m=Mock(calls=0)
        m.ask.return_value=dict(focus="盐的来源",keep=[])
        with self.assertRaisesRegex(ValueError,"停止写作"):
            dry_run(model=m)
        m.ask.assert_called_once()

    def test_locked_material_and_real_client_with_simulated_post(self):
        original=dry_run()
        app=Studio(Store())
        rid=app.store.save(original)
        calls=[]
        def fake_post(url,**opts):
            req=opts["json"]
            data=json.loads(req["messages"][1]["content"])
            calls.append(data)
            if "plan" in data:
                payload={"sections":[dict(heading=x["role"],refs=[2],
                    text=x["role"]+"。"+"河流长期向海洋输送溶解的盐分，海水含有氯化钠。"*5) for x in data["plan"]]}
            elif "sections" in data:
                payload={"reviews":[dict(code="S",reason="材料涉及海水盐分。") for _ in range(5)]}
            else:
                payload={"focus":"海水的咸味来自哪里","keep":[2]}
            result=Mock(status_code=200)
            result.json.return_value=dict(model=MODEL,choices=[dict(message=dict(content=json.dumps(payload)))])
            return result
        args=dict(action="start",mode="article",question=QUESTION,reader="普通读者",length=500,
                  online=True,live=False,sourceRid=rid,password="test-only")
        try:
            with self.assertRaises(ValueError):
                app.handle(args)
            with patch("main.Qwen",side_effect=lambda key:Qwen(key,post=fake_post)),patch("article.collect",side_effect=AssertionError):
                job=app.handle(dict(args,consent=True))
                app.jobs[job["job"]][0].result(timeout=4)
                r=app.handle(dict(action="status",**job))
                self.assertEqual(r["calls"],4)
                self.assertEqual(r["fetched"],0)
                self.assertTrue(r["reviewed"])
                self.assertNotIn("test-only",str(r))
                self.assertEqual(len(calls[0]["materials"]),2)
                self.assertTrue(all([m["id"] for m in call["materials"]]==[2] for call in calls[1:]))
                self.assertEqual([s["refs"] for s in r["parts"]],[[2]]*5)
                other=app.handle(dict(args,consent=True,question="一个不同题目"))
                with self.assertRaisesRegex(ValueError,"不匹配"):
                    app.jobs[other["job"]][0].result(timeout=4)
                self.assertEqual(len(calls),4)
        finally:
            app.close()
