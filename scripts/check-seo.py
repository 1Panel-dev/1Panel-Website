"""构建后检查 1panel.cn 的索引和页面元数据，不需要联网。"""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag
from xml.etree import ElementTree


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.h1 = 0
        self.canonical = []
        self.meta = {}
        self.ids = set()
        self.structured = []
        self.in_json = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "h1":
            self.h1 += 1
        if tag == "meta":
            self.meta[a.get("name") or a.get("property")] = a.get("content", "")
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href"))
        if tag == "script":
            self.in_json = a.get("type") == "application/ld+json"

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_json = False

    def handle_data(self, data):
        if self.in_json:
            self.structured.append(data)


def check(root):
    errors = []
    urls = {}
    for file in root.rglob("*.html"):
        page = Page(file.read_text(encoding="utf-8"))
        if "noindex" in page.meta.get("robots", ""):
            continue
        url = page.meta.get("og:url")
        if not url or page.canonical != [url]:
            errors.append(f"{file} 缺少唯一 canonical 或与 og:url 不一致")
            continue
        if page.h1 != 1 or not page.meta.get("description"):
            errors.append(f"{file} 需要唯一 h1 和非空 description")
        try:
            if not page.structured:
                errors.append(f"{file} 缺少结构化数据")
            for item in page.structured:
                json.loads(item)
        except ValueError as error:
            errors.append(f"{file} JSON-LD 解析失败 {error}")
        # 对比页的无扩展名副本共用主页面的 canonical。
        if file.name != "index.html" or file.parent == root:
            expected = "https://1panel.cn/" + ("" if file.name == "index.html" else file.relative_to(root).as_posix())
            if url != expected:
                errors.append(f"{file} canonical 应为 {expected}")
            urls[url] = page

    sitemap = ElementTree.parse(root / "sitemap.xml")
    listed = set()
    for entry in sitemap.findall("{*}url"):
        url = entry.findtext("{*}loc", "")
        if url in listed or url not in urls:
            errors.append(f"sitemap 重复或缺少对应页面 {url}")
        elif re.fullmatch(r"https://1panel\.cn/blog(?:/\d+)?\.html", url):
            if entry.findtext("{*}lastmod") != urls[url].meta.get("og:updated_time"):
                errors.append(f"sitemap 分页日期与页面不一致 {url}")
        listed.add(url)
    for url in sorted(urls.keys() - listed):
        errors.append(f"sitemap 缺少 {url}")

    llms = (root / "llms.txt").read_text(encoding="utf-8")
    for link in re.findall(r"\]\((https://1panel\.cn/[^)]+)\)", llms):
        url, anchor = urldefrag(link)
        if url not in urls or (anchor and anchor not in urls[url].ids):
            errors.append(f"llms.txt 站内链接失效 {link}")

    if errors:
        sys.exit("\n".join(errors))
    print(f"已检查 {len(urls)} 个规范页面、sitemap.xml 和 llms.txt")


if __name__ == "__main__":
    check(Path(sys.argv[1] if len(sys.argv) > 1 else "dist"))
