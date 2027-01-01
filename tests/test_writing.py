"""用本机模拟响应复现写作失败。既不读取真实密钥，也不访问服务。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from article import compose,markdown,ref_ids,verified_source
from provider import Qwen, MODEL, Unavailable
from review import check_trend
from main import Studio
from repository import Store
from research import profile_for


def response(body,finish="stop"):
    text=body if isinstance(body,str) else json.dumps(body,ensure_ascii=False)
    r=Mock(status_code=200)
    r.json.return_value={"model":MODEL,"choices":[{"message":{"content":text},"finish_reason":finish}]}
    return r


def batch(names, short=False):
    return {"sections":[dict(role=role, heading=role+"的标题", refs=["E1","2"],
            text=role+"。"+"河流将岩石中的盐分和矿物质输送到海洋，海水中含有溶解的盐分。"* (1 if short else 4))
            for role in names]}


def exercise(*responses):
    post=Mock(side_effect=responses)
    m=Qwen("local-test-only",post=post)
    with patch("provider.time.sleep"):
        result=compose("海水为什么是咸的？","普通读者",500,
            ["河流会把岩石中的矿物质带进海洋。","海水中含有溶解的盐分。"],model=m,consent=True)
    return result,post


FIRST=batch(["导语","原理"])
SECOND=batch(["实例","辨析","结语"])
CHECK={"reviews":[dict(code="S",reason="测试意见") for _ in range(5)]}


class Writing(unittest.TestCase):
    def test_salt_snapshot_two_ref_failures_then_source_audit(self):
        title="海水为什么是咸的？"
        pages=profile_for(title)["pages"]
        def local_page(url,params):
            return " ".join(next(p["anchors"] for p in pages if p["url"]==url))
        original=compose(title,"普通读者",500,get=local_page,live=True,consent=True)
        app=Studio(Store())
        self.addCleanup(app.close)
        rid=app.store.save(original)
        first=batch(["导语","原理"])
        first["sections"][1]["text"]=("雨水会侵蚀陆地上的岩石，释放出盐分。这些盐分通过河流流入海洋，"
            "一部分被海洋生物吸收，另一部分留在海水中，使海水越来越咸。海底的热液喷口也会释放盐分，进一步增加海水的咸度。")
        first["sections"][1]["refs"]=[1]
        late=batch(["实例","辨析","结语"])
        late["sections"][0].update(refs=[3],text="平均每千克海水约含 35 克溶解盐。这里说的是不同海域的平均值。")
        audit={"reviews":[dict(code="S",reason="模拟意见") for _ in range(5)]}
        audit["reviews"][2].update(role="实例",ref=2,quote="平均每千克海水约含 35 克溶解盐")
        post=Mock(side_effect=[response(dict(focus="海水的盐从哪里来",keep=[1,2])),
                              response(first),response(late),response(late),response(audit)])
        with patch("main.Qwen",side_effect=lambda k:Qwen(k,post=post)),patch("provider.time.sleep"):
            job=app.handle(dict(action="start",mode="article",key="article",question=title,
                sourceRid=rid,online=True,reader="普通读者",length=500,consent=True,password="local-test-only"))
            app.jobs[job["job"]][0].result(timeout=4)
            result=app.handle(dict(action="status",**job))
        self.assertEqual(result["calls"],5)
        self.assertEqual(result["fetched"],0)
        self.assertEqual(result["outline"],["导语","原理","实例","辨析","结语"])
        self.assertEqual(result["parts"][2]["refs"],[2])
        self.assertIn("时间跨度",str(result["quality"]["checks"][1]))
        self.assertTrue(result["reviewed"])
        md=app.handle(dict(action="export",confirmed=True,rid=result["rid"]))["text"]
        self.assertIn("补引 E2",md)
        self.assertNotIn("〔E3〕",md)
        self.assertNotIn("local-test-only",md+str(result))
        self.assertEqual(app.store.read(rid)["calls"],0)

    def test_insufficient_on_reused_sources_keeps_current_run(self):
        previous=compose("海水为什么是咸的？","普通读者",500,
            ["河流会把岩石中的矿物质带进海洋。","海水中含有溶解的盐分。"])
        post=Mock(side_effect=[response({"focus":"盐从哪里来","keep":[1,2]}),
                               response({"insufficient":True})])
        r=compose("海水为什么是咸的？","普通读者",500,snapshot=previous,
                  model=Qwen("local-test-only",post=post),consent=True)
        self.assertEqual(r["calls"],2)
        self.assertFalse(r["reviewed"])
        self.assertEqual(r["method"],"资料初稿")
        self.assertIn("导语、原理",r["notes"][0])
        self.assertIn("千问核对选题",str(r["log"]))
        self.assertIn("导语、原理 · 资料不足",str(r["log"]))
        self.assertIn("千问判断",markdown(r))
        self.assertIn("本轮模型请求 2 次 · 仅本地初筛",markdown(r))
        self.assertNotIn("local-test-only",str(r))
        self.assertEqual(previous["calls"],0)

    def test_insufficient_during_second_batch_keeps_only_valid_sections(self):
        r,p=exercise(response(FIRST),response({"insufficient":True,"role":"实例"}))
        self.assertEqual(p.call_count,2)
        self.assertEqual(r["method"],"千问部分稿")
        self.assertFalse(r["reviewed"])
        self.assertEqual(r["outline"],["导语","原理"])
        self.assertIn("「实例」",r["notes"][0])
        self.assertIn("实例、辨析、结语 · 资料不足",str(r["log"]))
        self.assertIn("有出处的具体过程",markdown(r))

    def test_missing_evidence_unrecognized_role_is_not_echoed(self):
        for role in ("结语","sensitive-payload",["导语"]):
            r,_=exercise(response({"insufficient":True,"role":role}))
            self.assertIn("「导语、原理」这一批",r["notes"][0])
            self.assertNotIn("sensitive-payload",str(r))

    def test_batch_specific_prompt_and_actionable_retry(self):
        r,p=exercise(response(batch(["导语"])),response(FIRST),response(SECOND),response(CHECK))
        self.assertEqual(r["method"],"千问创作")
        self.assertTrue(r["reviewed"])
        prompts=[c.kwargs["json"]["messages"] for c in p.call_args_list]
        self.assertIn("收到 1 节",prompts[1][-1]["content"])
        self.assertIn("导语、原理",prompts[1][-1]["content"])
        self.assertIn("实例、辨析、结语",prompts[2][0]["content"])
        self.assertEqual([x["refs"] for x in r["parts"]],[[1,2]]*5)
        self.assertIn("收到 1 节",str(r["log"]))

    def test_fenced_json_named_sections_and_paragraphs(self):
        named={"sections":{x["role"]:{"content":[x["text"]],"refs":"E1、E2"} for x in FIRST["sections"]}}
        r,p=exercise(response("```json\n"+json.dumps(named)+"\n```"),response(SECOND),response(CHECK))
        self.assertEqual(p.call_count,3)
        self.assertEqual(r["parts"][0]["refs"],[1,2])
        self.assertEqual(r["parts"][0]["heading"],"导语")

    def test_reject_missing_or_unapproved_citations(self):
        for refs in [True,["E3"],"E0",[1,3],[],None,[1.0],["E1-ish"],[False],
                     "[1,3]","E1 E9","1.0","引用 E2","[E1】","〔E1〕 E3","E1,,E2"]:
            self.assertEqual(ref_ids(refs,{1,2}),[])
        bad=batch(["导语","原理"])
        bad["sections"][1]["refs"]=[3]
        r,p=exercise(response(bad),response(bad),response(SECOND),response(CHECK))
        self.assertEqual(p.call_count,4)
        self.assertEqual(r["status"],"待补引用")
        self.assertEqual(r["parts"][1]["refs"],[])
        self.assertIn("原理的 refs 含未入选的编号",str(r["log"]))
        self.assertNotIn("〔E3〕",markdown(r))
        self.assertIn("〔待补引用〕",markdown(r))
        self.assertFalse(r["quality"]["checks"][1]["ok"])
        self.assertIn("依据不足",str(r["quality"]["checks"][1]))
        for req in p.call_args_list[2:]:
            self.assertNotIn('"refs": [3]',req.kwargs["json"]["messages"][1]["content"])

    def test_explicit_reference_formats_only(self):
        for refs in ("[1, 2]",'["E1", "E2"]',"[E1，E2]","〔E1〕、【E2】",["[1]","E2"],
                     "E1， E2", "E1 E2", "E1 1 E2"):
            self.assertEqual(ref_ids(refs,{1,2}),[1,2])
        self.assertEqual(ref_ids("[E2]",{2}),[2])
        self.assertEqual(ref_ids("[2]",{1}),[])

    def test_second_batch_missing_ref_can_be_verified_with_exact_source(self):
        bad=batch(["实例","辨析","结语"])
        del bad["sections"][0]["refs"]
        bad["sections"][0]["text"]="以一杯海水为例，即使看不见盐粒，海水中也含有溶解的盐分。"
        check={"reviews":[dict(code="S",reason="与摘述一致。") for _ in range(5)]}
        check["reviews"][2].update(role="实例",ref=2,quote="海水中含有溶解的盐分")
        r,p=exercise(response(FIRST),response(bad),response(bad),response(check))
        self.assertEqual((r["method"],len(r["parts"]),p.call_count),("千问创作",5,4))
        self.assertTrue(r["reviewed"])
        self.assertEqual(r["parts"][2]["refs"],[2])
        self.assertEqual(str(r["log"]).count("实例的 refs 缺失或为空"),2)
        self.assertIn("实例 · 补引",str(r["log"]))
        self.assertIn("补引 E2",markdown(r))
        self.assertIn("quote",p.call_args_list[-1].kwargs["json"]["messages"][0]["content"])

    def test_repair_requires_matching_role_source_quote_and_numbers(self):
        quote="平均每千克海水约含 35 克溶解盐"
        cards=[dict(id=2,brief=quote+"。")]
        part=dict(role="实例",heading="海水中的盐",text=quote+"。")
        good=dict(role="实例",ref=2,code="S",quote=quote)
        self.assertEqual(verified_source(part,good,cards),2)
        for error in ({"ref":1},{"ref":False},{"ref":[2,3]},{"role":"辨析"},{"code":"U"},
                      {"quote":"海水"},{"quote":quote+"。未找到"},{"quote":None}):
            self.assertIsNone(verified_source(part,dict(good,**error),cards))
        self.assertIsNone(verified_source(dict(part,text=quote.replace("35","45")),good,cards))
        self.assertIsNone(verified_source(dict(part,text="木星拥有许多天然卫星。"),good,cards))

    def test_missing_refs_never_hide_unsafe_text_or_block_review_failure(self):
        bad=batch(["实例","辨析","结语"])
        bad["sections"][0]["refs"]=None
        bad["sections"][2]["text"]="https://sensitive.example/test"+"这一节不符合要求。"*5
        r,p=exercise(response(FIRST),response(bad),response(bad))
        self.assertEqual(len(r["parts"]),2)
        self.assertNotIn("sensitive.example",str(r))
        bad["sections"][2]=SECOND["sections"][2]
        r,p=exercise(response(FIRST),response(bad),response(bad),Mock(status_code=401))
        self.assertEqual(len(r["parts"]),5)
        self.assertEqual(r["status"],"待补引用")
        self.assertEqual(r["parts"][2]["refs"],[])
        self.assertFalse(r["reviewed"])
        self.assertEqual(p.call_count,4)

    def test_check_trend(self):
        basis="一部分离子被海洋生物吸收，另一些留在水里，浓度随时间升高。"
        self.assertTrue(check_trend("另一部分留在海水中，使海水越来越咸。",basis))
        self.assertFalse(check_trend("海水会越来越咸吗？",basis))
        self.assertFalse(check_trend("这不等于海水会越来越咸。",basis))
        self.assertFalse(check_trend("水位持续下降。","水位持续下降。"))

    def test_keep_short_valid_draft_and_review(self):
        small=batch(["导语","原理"],True)
        r,p=exercise(response(small),response(small),response(SECOND),response(CHECK))
        self.assertTrue(r["reviewed"])
        self.assertIn("分节篇幅",str(r["notes"]))
        self.assertEqual(p.call_count,4)

    def test_malformed_json_then_truncation_preserves_first_sections(self):
        r,p=exercise(response(FIRST),response("sensitive-payload"),response("bad","length"))
        self.assertEqual(r["method"],"千问部分稿")
        self.assertEqual(len(r["parts"]),2)
        self.assertIn("截断",str(r["log"]))
        self.assertIn("无法解析",str(r["log"]))
        self.assertNotIn("sensitive-payload",str(r))
        self.assertNotIn("local-test-only",str(r))
        self.assertEqual(p.call_count,3)

    def test_auth_failure_never_extends_request_budget(self):
        r,p=exercise(response(batch(["导语","原理"],True)),Mock(status_code=401))
        self.assertEqual(p.call_count,2)
        self.assertFalse(r["reviewed"])
        self.assertIn("模型认证失败",str(r["notes"]))
