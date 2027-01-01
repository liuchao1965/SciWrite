"""开放问题回归。全部网络返回和模型回答由测试提供。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from article import compose
from provider import Qwen
from research import (OPENSTAX, CROSSREF, PROFILES, answer_fit, collect, profile_for,
                      request_json, select_excerpt, unique, screen, keywords, supplement)
from test_revision import reply
from test_retrieval import works


QUESTION = "为什么树叶到秋天会变黄？"
FIRST = dict(english="autumn leaf yellowing",alternate="autumn chlorophyll degradation")
NEXT = dict(english="autumn yellow leaves")
ABSTRACT = ("Yellow leaves appear in autumn because some of the green pigment breaks down, "
            "revealing other pigments present in those leaves.")


class OpenTopics(unittest.TestCase):
    def test_seasons_question_is_about_earth_not_mars_or_other_topics(self):
        for q in ("为什么有四季", "地球为什么会有春夏秋冬？", "四季是怎样形成的？",
                  "南北半球的季节为什么相反？", "Why does Earth have seasons?"):
            self.assertEqual(profile_for(q)["name"],"地球四季的成因",q)
        for q in ("火星为什么有四季？","为什么有四季豆这种叫法？","昆明为什么四季如春？",
                  "为什么树叶到秋天会变黄？","Why does Mars have seasons?"):
            self.assertIsNone(profile_for(q),q)
        for text in ("地球上每年的四季都包括春夏秋冬。", "火星和地球都有倾斜的自转轴和四季。",
                     "地球上的四季只取决于地球离太阳的距离。"):
            self.assertFalse(answer_fit("为什么有四季",text)[0])

    def test_seasons_uses_two_pages_then_a_distinct_backup(self):
        q="为什么有四季"
        pages=profile_for(q)["pages"]
        def get(url,params):
            self.assertFalse(params)
            page=next(p for p in pages if p["url"]==url)
            return " ".join(page["anchors"])
        lookup=Mock(side_effect=get)
        cards,n=collect(q,None,[],True,Mock(),lookup,direct=True)
        self.assertEqual((n,lookup.call_count),(2,2))
        backup=supplement(q,cards,"重选",Mock(),lookup)
        self.assertEqual([c["url"] for c in cards+backup],[p["url"] for p in pages])
        self.assertEqual([c["id"] for c in backup],[1])
        for card in cards+backup:
            self.assertTrue(answer_fit(q,card["brief"])[0])
        self.assertIn("手电筒",backup[0]["brief"])

    def test_subjects_and_near_misses(self):
        for question,expected,unrelated in (
            ("大海为什么会涨潮和退潮？","潮汐成因","Lunar tidal motions of the air are driven by the moon."),
            ("光为什么无法逃离黑洞？","黑洞与光","A black hole can have an accretion disk that emits light."),
            ("天空为什么会打雷？","雷声的产生","The symbols of thunder and lightning in Etruria are explained."),
            ("为什么会发生月食？","月食的形成","A lunar eclipse predictor for observers on Earth uses calculations."),
            ("为什么星星会眨眼？","星光闪烁","A song about stars that twinkle in the night sky."),
            ("云为什么能飘在天上？","云滴的悬浮","Digital data visualization of cloud droplet size distributions."),
            ("地震是怎样发生的？","构造地震的成因","Earthquake damage results from the focusing of seismic waves."),
            ("肥皂为什么能洗掉油污？","肥皂去污","Lithium soap in lubricating grease reduces friction.")):
            with self.subTest(question=question):
                p=profile_for(question)
                self.assertEqual(p["name"],expected)
                self.assertFalse(answer_fit(question,unrelated)[0])
                for s in p["pages"]:
                    self.assertTrue(answer_fit(question,s["brief"])[0],s["title"])
                def fixed(url,params):
                    self.assertFalse(params)
                    return " ".join(next(s["anchors"] for s in p["pages"] if s["url"]==url))
                cards,n=collect(question,None,[],True,Mock(),fixed)
                self.assertEqual((n,len(cards)),(2,2))
                self.assertEqual([c["id"] for c in cards],[1,2])

    def test_reject_unrelated_questions(self):
        for q in ("月食的摄影方法","地震可以预测吗","雷声和闪电的时间差是多少",
                  "肥皂如何制作","潮汐发电的原理","星星眨眼的儿歌","云计算数据如何悬浮展示"):
            self.assertIsNone(profile_for(q),q)

    def test_read_div_and_skip_noncontent(self):
        r=Mock(status_code=200)
        r.iter_bytes.return_value=[b"<header>wrong</header><div>new answer</div><footer>wrong</footer>"
                                   b"<div hidden>wrong</div><script>wrong</script><template>wrong</template>"]
        with patch("research.httpx.stream") as stream:
            stream.return_value.__enter__.return_value=r
            s=request_json(PROFILES[0]["pages"][0]["url"],{})
        self.assertEqual(s,"new answer")

    def test_adjacent_sentences_selected_beyond_prefix(self):
        text="A short introduction about a different subject. "*12 + (
            "We looked at yellow leaves in autumn. This is due to the loss of a pigment.")
        chosen=select_excerpt(QUESTION,None,text,NEXT["english"])
        self.assertIn("yellow leaves",chosen)
        self.assertIn("due to",chosen)
        self.assertLessEqual(len(chosen),420)

    def test_duplicate_long_title_despite_doi_and_dash(self):
        a=dict(kind="Crossref 摘要",url="https://doi.org/10.1234/a",brief="Abstract one.",
               title="An analysis of autumn leaves and their light-absorbing properties in two regions")
        b=dict(a,title=a["title"].replace("-"," – "),url="https://doi.org/10.1234/b",brief="New abstract.")
        c=dict(a,title="Another analysis of leaf pigments",url="https://doi.org/10.1234/c",brief="Third abstract.")
        self.assertEqual(list(unique([a,b,c])),[a,c])

    def test_openstax_empty_results_can_retry_with_new_keywords(self):
        calls=[]
        def get(url,params):
            if url==OPENSTAX:
                calls.append(params["terms"])
                return []
            return works([("Yellow leaves in autumn",ABSTRACT)]) if params["query.title"]==NEXT["english"] else works([])
        cards,n=collect(QUESTION,None,[],True,Mock(),get,english=FIRST["english"],
                        alternate=NEXT["english"],direct=True,refocus=Mock(side_effect=AssertionError))
        self.assertEqual(len(calls),2)
        self.assertEqual(n,1)
        self.assertEqual(cards[0]["query_en"],NEXT["english"])

    def test_long_title_deduplicated_before_display_truncation(self):
        title="Autumn yellow leaves and the changing seasons "+"in many different regions "*6
        cards=[]
        for i,t in enumerate((title,title.replace("leaves","  leaves – "))):
            row=("Journal",t,f"Version {i}. "+ABSTRACT,f"https://doi.org/10.1234/{i}","Crossref 摘要")
            candidate,_=screen(QUESTION,None,row,keywords(NEXT["english"]),NEXT["english"])
            cards.append(candidate[1])
        self.assertNotEqual(cards[0]["title"],cards[1]["title"])
        self.assertEqual(list(unique(cards)),cards[:1])

    def test_transient_failure_uses_next_query_but_rate_limit_stops(self):
        for status,headers,expected in ((503,{},2),(504,{},2),(429,{},1),(503,{"retry-after":"5"},1),(403,{},1)):
            calls=[]
            def get(url,params):
                if url==OPENSTAX:
                    raise TimeoutError
                calls.append(params["query.title"])
                if len(calls)==1:
                    with patch("research.httpx.stream") as stream:
                        stream.return_value.__enter__.return_value=Mock(status_code=status,headers=headers)
                        return request_json(url,params)
                return works([("Yellow leaves in autumn", ABSTRACT)])
            cards,n=collect(QUESTION,None,[],True,Mock(),get,english=FIRST["english"],alternate=NEXT["english"])
            self.assertEqual(len(calls),expected,status)
            self.assertEqual(n,expected-1,status)

    def test_timeout_never_adds_a_third_attempt_when_endpoint_is_down(self):
        get=Mock(side_effect=httpx.ConnectTimeout("timeout"))
        unavailable=set()
        cards,n=collect(QUESTION,None,[],True,Mock(),get,direct=True,english=FIRST["english"],
                        alternate=NEXT["english"],unavailable=unavailable,refocus=Mock(side_effect=AssertionError))
        self.assertEqual([c.args[0] for c in get.call_args_list],[OPENSTAX,CROSSREF,CROSSREF])
        self.assertEqual(unavailable,{OPENSTAX,CROSSREF})
        self.assertEqual((cards,n),([],0))

    def run_case(self,answers,offline=False):
        self.queries=[]
        self.post=Mock(side_effect=[reply(a) for a in answers])
        def get(url,params):
            if url==OPENSTAX or offline:
                raise TimeoutError
            self.assertEqual(url,CROSSREF)
            q=params["query.title"]
            self.queries.append(q)
            if q==NEXT["english"]:
                return works([("Yellow leaves in autumn", ABSTRACT)])
            return works([("Unrelated subject","Unrelated information should never become part of a search query.")])
        with patch("provider.time.sleep"),patch("revision.supplement",side_effect=AssertionError):
            return compose(QUESTION,"普通读者",500,live=True,direct=True,consent=True,supplement=True,
                           rounds=1,model=Qwen("temporary-test",post=self.post),get=get)

    def test_empty_search_replans_once_and_shares_revision_allowance(self):
        roles=["导语","原理","实例","辨析","结语"]
        rows=[dict(role=role,text=role+"。秋天树叶变黄与绿色色素的变化有关。"*6,refs=[1]) for role in roles]
        audit=dict(reviews=[dict(code="U",reason="模拟未通过") for role in roles])
        result=self.run_case([FIRST,NEXT,dict(focus="秋叶变黄",keep=[1]),dict(sections=rows[:2]),
                              dict(sections=rows[2:]),audit,dict(insufficient=True)])
        self.assertTrue(result["replanned"])
        self.assertTrue(result["reviewed"])
        self.assertEqual(len(result["parts"]),5)
        self.assertEqual(len(result["revisions"]),1)
        self.assertEqual(self.queries,[*FIRST.values(),NEXT["english"]])
        payload=json.loads(self.post.call_args_list[1].kwargs["json"]["messages"][1]["content"])
        self.assertEqual(payload,dict(question=QUESTION,previous=list(FIRST.values())))
        self.assertEqual(result["calls"],7)
        self.assertNotIn("temporary-test",str(result))

    def test_replan_stops_on_unsafe_or_duplicate_words(self):
        for invalid in (FIRST["english"].upper(),FIRST["alternate"],"https://example.org","a@example.org"):
            with self.assertRaisesRegex(ValueError,"请求千问 2 次"):
                self.run_case([FIRST,dict(english=invalid)])
            self.assertEqual(self.queries,list(FIRST.values()))

    def test_outage_does_not_spend_another_model_request(self):
        with self.assertRaisesRegex(ValueError,"教材和论文接口.*请求千问 1 次"):
            self.run_case([FIRST],offline=True)
        self.assertEqual(self.post.call_count,1)

    def test_replan_cannot_trigger_reselection_or_more_than_four_requests(self):
        with self.assertRaisesRegex(ValueError,"仍未选中.*请求千问 3 次"):
            self.run_case([FIRST,NEXT,dict(focus="没有依据",keep=[])])
        self.assertEqual(len(self.queries),3)
        with self.assertRaisesRegex(ValueError,"请求千问 4 次"):
            self.run_case([{},FIRST,NEXT,{}])
        self.assertEqual(self.post.call_count,4)
