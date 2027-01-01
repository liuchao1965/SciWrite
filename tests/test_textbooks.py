"""只使用构造的教材段落，不向外发送请求。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import textbooks
from article import compose, markdown
from research import collect, request_json, OPENSTAX, CROSSREF, suggest_title, answer_fit

QUERY="为什么船能浮在水上"
SAMPLE="""<main><div data-type="page">
<section data-type="exercise"><p>Calculate the buoyant force on a ship because this is a test question.</p></section>
<p>The buoyant force equals the weight of the displaced liquid.</p>
<p>A ship can float because its hull displaces enough water to generate a buoyant force balancing its weight.</p>
<footer>navigation only</footer></div></main>"""


class Textbooks(unittest.TestCase):
    def test_topic_matching_and_typo_scope(self):
        self.assertEqual(suggest_title("为什么船能附在水上"),QUERY)
        self.assertEqual(suggest_title("微生物为什么吸附在水上设施"),"微生物为什么吸附在水上设施")
        self.assertEqual(suggest_title("为什么贝壳附在船底"),"为什么贝壳附在船底")
        for terms,target in [("lunar phases","phases-and-motions-of-the-moon"),
                             ("ship buoyancy","archimedes"),("evaporation cooling","evaporation"),
                             ("magnet iron attraction","ferromagnet")]:
            pages=textbooks.chapters(terms)
            self.assertLessEqual(len(pages),2)
            self.assertIn(target,pages[0])
            self.assertFalse(set(pages)&set(textbooks.chapters(terms,pages)))

    def test_read_only_indexed_pages_with_no_query_sent(self):
        with patch("textbooks.httpx.stream") as stream:
            response=stream.return_value.__enter__.return_value
            response.status_code=200
            response.iter_bytes.return_value=[SAMPLE.encode()]
            rows=request_json(OPENSTAX,dict(terms="ship buoyancy"))
            self.assertEqual(len(rows),2)
            for call in stream.call_args_list:
                method,url=call.args
                self.assertEqual(method,"GET")
                self.assertIn(url,[OPENSTAX+p for p in textbooks.chapters("ship buoyancy")])
                self.assertFalse(call.kwargs["follow_redirects"])
                self.assertNotIn("params",call.kwargs)
            for path,brief in rows:
                self.assertIn("buoyant force equals",brief)
                self.assertIn("ship can float",brief)
                self.assertNotIn("Calculate",brief)
                self.assertLessEqual(len(brief),420)
            with self.assertRaises(ValueError):
                request_json(OPENSTAX+"not-in-the-catalog",{})

    def test_irrelevant_material_and_unknown_links_are_rejected(self):
        self.assertEqual(textbooks.excerpt(SAMPLE,"lunar phases"),"")
        self.assertFalse(answer_fit(QUERY,"Ship buoyancy week is a collection of posters.")[0])
        def get(endpoint,params):
            if endpoint==OPENSTAX:
                return [("https://example.org/", "A ship floats because of buoyancy. "*4)]
            self.assertEqual(endpoint,CROSSREF)
            return {"message":{"items":[]}}
        self.assertEqual(collect(QUERY,None,[],True,Mock(),get),([],0))

    def test_source_attribution_and_export(self):
        def get(endpoint,params):
            self.assertEqual(endpoint,OPENSTAX)
            return [(textbooks.chapters(params["terms"])[0],textbooks.excerpt(SAMPLE,params["terms"]))]
        result=compose(QUERY,"普通读者",500,live=True,consent=True,get=get)
        self.assertEqual(result["fetched"],1)
        self.assertEqual(result["calls"],0)
        exported=markdown(result)
        self.assertIn("OpenStax",exported)
        self.assertIn("archimedes-principle",exported)
        self.assertIn("教材作者与许可",exported)

    def test_access_denied_stops_book_requests(self):
        with patch("textbooks.httpx.stream") as stream:
            stream.return_value.__enter__.return_value.status_code=403
            with self.assertRaises(ValueError):
                textbooks.search("ship buoyancy")
            stream.assert_called_once()
