"""从任意目录运行本脚本可离线核对归档文件和统计值。只需要 Python 标准库。"""
from pathlib import Path
import re, hashlib, json

base = Path(__file__).resolve().parent

def read(name):
    return (base / name).read_text(encoding="utf-8-sig")

def data(name):
    return json.loads(read(name))

def sha(name):
    return hashlib.sha256((base / name).read_bytes()).hexdigest()

def lengths_and_refs(text):
    results = []
    for line in text.splitlines():
        if not re.search(r"〔(?:E[0-9]+|待补引用)〕$", line):
            continue
        body = line.split("〔")[0].replace(r"\[", "[").replace(r"\]", "]")
        results.append((len("".join(body.split())), re.findall(r"〔(E\d+)〕", line)))
    return results

def main():
    if not __debug__:
        raise SystemExit("请使用普通 Python 模式运行，不要使用 -O。")
    files = data("文件校验.json")
    for name, value in files.items():
        assert sha(name) == value, name
    print("文件内容与归档清单一致，共", len(files), "份。")
    text = read("SciWrite-article-68f197a.md")
    old = lengths_and_refs(text.split("#### 本轮修改前的正文\n")[1].split("#### 本轮采纳的章节")[0])
    final = lengths_and_refs(text.split("## 参考资料与摘述")[0])
    assert [p[0] for p in old] == [59, 152, 69, 89, 42]
    assert [p[0] for p in final] == [59, 135, 69, 84, 39]
    assert [sum(bool(p[1]) for p in rows) for rows in (old, final)] == [2, 4]
    assert "综合分 63 → 88" in " ".join(text.split())
    calls = [int(re.search(r"本轮模型请求 (\d+) 次", text)[1])]
    print("海水题", sum(p[0] for p in old), "→", sum(p[0] for p in final), "字符，四节有引用。")
    for name, size, count, status in [
        ("降雨雷声-191627.json", 394, 3, "待继续退修"),
        ("电灯-191954.json", 285, 0, "待核实"),
    ]:
        task = data(name)
        assert task["model"] == "Qwen/Qwen2.5-7B-Instruct" and task["live"] and task["direct"]
        assert task["status"] == status and len(task["cards"]) == count
        assert len(task["parts"]) == 5
        assert sum(len("".join(p["text"].split())) for p in task["parts"]) == size == task["quality"]["size"]
        if count:
            length_log = [line[2] for line in task["log"] if line[0] == "撰稿" and "已保留" in line[1]]
            total = sum(int(n) for n in re.findall(r"(\d+) 字符", " ".join(length_log)))
            assert total == 409
            assert [len("".join(p["text"].split())) for p in task["parts"]] == [60,132,94,70,38]
            assert [p["refs"] for p in task["parts"]] == [[1,2,3], [1,2,3], [1,2], [2], [2]]
            assert "采纳修改　原理。" in task["log"][29][2]
            assert task["quality"]["total"] == 92
            assert task["parts"][1]["refs"] == [1, 2, 3]
        else:
            assert task["referenceDraft"] and "total" not in task["quality"]
            assert not any(p["refs"] for p in task["parts"])
            assert [m["label"] for m in task["quality"]["metrics"]] == ["完整性", "可读性"]
        calls.append(task["calls"])
        print(task["task"]["title"], task["at"], size, "字符，", status)
    assert calls == [7, 7, 5]
    print("在线请求次数", calls, "合计", sum(calls))
    lookup = data("三题检索记录.json")
    assert lookup["code_sha256"] == sha("源码校验.json")
    assert lookup["live"] and lookup["direct"] and lookup["model_calls"] == 0
    assert [len(row["cards"]) for row in lookup["rows"]] == [2, 3, 0]
    salt = data("海水实例回查.json")
    thunder = data("雷声实例回查.json")
    assert salt["sha256"] == sha(salt["source"]) and thunder["sha256"] == sha(thunder["file"])
    assert [row["observed"] for row in salt["comparison"]] == [2, 2, 0]
    assert [row["flags"] for row in thunder["checks"]] == [[], ["先后顺序"], []]
    assert data("两项离线对照.json")["model_calls"] == 0 and not data("同题请求.json")["started"]
    assert "Ran 135 tests" in read("本次单元测试.txt") and read("本次单元测试.txt").strip().endswith("OK")
    assert "UI tests passed 0 script errors" in read("界面检查.txt")
    print("已核对独立检索、本地对照和测试记录。仅校验归档内容，未发起新任务。")

if __name__ == "__main__":
    main()
