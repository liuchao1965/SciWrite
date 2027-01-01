"""从项目内核对三题归档和实测源码，并用本机规则复算。无需密钥或网络。"""
from pathlib import Path
import hashlib
import json
import os
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "evidence" / "three-topics"


def data(name):
    return json.loads((RECORDS / name).read_text(encoding="utf-8-sig"))


def verify():
    if not __debug__:
        raise SystemExit("请用普通 Python 模式运行，不要使用 -O。")
    manifest = data("源码校验.json")
    assert len(manifest) == 40, "源码清单条目数变化"
    changed = [name for name, sha in manifest.items()
               if not (ROOT / name).is_file()
               or hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != sha]
    if changed:
        raise SystemExit("与实测源码不一致\n" + "\n".join(changed))
    print("源码、数据及测试文件逐字节核对通过，共 40 份。")
    runpy.run_path(str(RECORDS / "结果核对.py"))["main"]()

    sys.path.insert(0, str(ROOT / "src"))
    from review import assess

    for name in ("降雨雷声-191627.json", "电灯-191954.json"):
        event = data(name)
        scores = assess(event["task"], event["parts"], event["cards"],
                        event.get("judgments"), reference=event.get("referenceDraft", False))
        assert scores == event["quality"], name
    print("降雨与雷声稿、电灯参考稿的评价与原记录一致。")
    for label, fn in (("海水实例回查", "cases"), ("雷声实例回查", "run"), ("两项离线对照", "run")):
        result = runpy.run_path(str(RECORDS / (label + ".py")))[fn]()
        assert result == data(label + ".json"), label
        print(label, "与归档一致。")
    print("离线复核完成。海水稿未内嵌版本号，无法仅凭导出文件确认当时的源码。")


if __name__ == "__main__":
    os.chdir(ROOT)
    verify()
