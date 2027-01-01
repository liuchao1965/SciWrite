"""手动更新 OpenStax 章节索引。只存章节路径和去重的英文索引词，不下载章节正文。"""
from collections import defaultdict
from pathlib import Path
import re

import httpx
from bs4 import BeautifulSoup

BOOKS = ("college-physics-2e", "physics", "university-physics-volume-1",
         "university-physics-volume-2", "university-physics-volume-3",
         "chemistry-2e", "astronomy-2e", "biology-2e", "psychology-2e",
         "anatomy-and-physiology-2e")
TARGET = Path(__file__).resolve().parents[1] / "data/openstax.tsv"


def index(client, book):
    page = client.get(f"https://openstax.org/books/{book}/pages/index")
    page.raise_for_status()
    doc = BeautifulSoup(page.content, "html.parser")
    sections = defaultdict(set)
    for item in doc.select(".os-index-item"):
        term = item.select_one(".os-term")
        if not term:
            continue
        for link in item.select("a.os-term-section-link"):
            slug = link.get("data-page-slug", "")
            if re.fullmatch(r"\d+-\d+-[a-z0-9-]+", slug):
                sections[slug].update(re.findall("[a-z]{3,}", term.get_text().lower()))
    if len(sections) < 25:
        raise ValueError(f"{book} 索引结构已变化，未覆盖旧文件。")
    print(book, len(sections), flush=True)
    for slug, keys in sorted(sections.items()):
        yield f"{book}\t{slug}\t{' '.join(sorted(keys))}\n"


if __name__ == "__main__":
    with httpx.Client(headers={"User-Agent":"SciWrite/2.0 (local educational science writing tool)"},
                      timeout=20, trust_env=False, follow_redirects=False) as client:
        lines = [row for book in BOOKS for row in index(client, book)]
    TARGET.write_text("".join(lines), encoding="utf-8", newline="\n")
