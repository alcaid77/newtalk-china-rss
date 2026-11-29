
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from xml.etree.ElementTree import Element, SubElement, ElementTree
from datetime import datetime, timezone
from email.utils import format_datetime
import re
import time
import json

BASE_URL = "https://newtalk.tw"
CATEGORY_URL = "https://newtalk.tw/news/subcategory/7/%E4%B8%AD%E5%9C%8B"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
}


def clean_text(text):
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def get_soup(url):
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )
    response.raise_for_status()
    response.encoding = "utf-8"
    return BeautifulSoup(response.text, "html.parser")


def get_article_links():
    links = []
    seen = set()

    for page in range(1, 6):
        url = CATEGORY_URL if page == 1 else f"{CATEGORY_URL}?page={page}"

        try:
            soup = get_soup(url)

            for a in soup.select('a[href*="/news/view/"]'):
                href = a.get("href", "").strip()
                title = clean_text(a.get_text(" ", strip=True))

                if not href:
                    continue

                full_url = urljoin(BASE_URL, href)

                if full_url in seen:
                    continue

                seen.add(full_url)

                links.append({
                    "title": title,
                    "link": full_url
                })

            print(f"栏目第 {page} 页，累计找到 {len(links)} 篇新闻")

        except Exception as e:
            print(f"栏目第 {page} 页抓取失败：{e}")

        time.sleep(1)

    return links


def get_web_summary(soup, title):
    # 第一优先：网页自带摘要
    selectors = [
        'meta[name="description"]',
        'meta[property="og:description"]',
        'meta[name="twitter:description"]',
        'meta[property="article:description"]'
    ]

    for selector in selectors:
        tag = soup.select_one(selector)

        if tag:
            content = clean_text(tag.get("content", ""))

            if content and content != title and len(content) >= 15:
                return content

    # 第二优先：JSON-LD 中的 description
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.string or tag.get_text())

            objects = data if isinstance(data, list) else [data]

            for obj in objects:
                if not isinstance(obj, dict):
                    continue

                content = clean_text(obj.get("description", ""))

                if content and content != title and len(content) >= 15:
                    return content

        except Exception:
            continue

    # 第三优先：网页独立摘要区域
    summary_selectors = [
        ".article-summary",
        ".article-intro",
        ".news-summary",
        ".summary",
        ".intro",
        ".lead"
    ]

    for selector in summary_selectors:
        tag = soup.select_one(selector)

        if tag:
            content = clean_text(tag.get_text(" ", strip=True))

            if content and content != title and len(content) >= 20:
                return content

    return ""


def summarize_from_paragraphs(paragraphs, max_length=900):
    cleaned = []

    skip_words = [
        "延伸閱讀", "延伸阅读",
        "相關新聞", "相关新闻",
        "猜你喜歡", "猜你喜欢",
        "責任編輯", "责任编辑",
        "版權所有", "版权所有",
        "廣告", "广告"
    ]

    for p in paragraphs:
        p = clean_text(p)

        if len(p) < 25:
            continue

        if any(word in p for word in skip_words):
            continue

        if p not in cleaned:
            cleaned.append(p)

    if not cleaned:
        return "点击标题阅读全文。"

    full_text = " ".join(cleaned)

    if len(full_text) <= max_length:
        return full_text

    # 从全文前、中、后不同位置选取段落
    count = len(cleaned)

    indexes = set()

    indexes.update(range(min(3, count)))

    indexes.add(count // 3)
    indexes.add(count // 2)
    indexes.add((count * 2) // 3)

    indexes.update(range(max(0, count - 2), count))

    selected = [
        cleaned[i]
        for i in sorted(indexes)
        if 0 <= i < count
    ]

    # 按各段长度比例分配摘要篇幅
    total_length = sum(len(p) for p in selected)

    result = []

    for p in selected:
        budget = max(
            40,
            int(max_length * len(p) / max(total_length, 1))
        )

        if len(p) > budget:
            p = p[:budget].rstrip() + "…"

        result.append(p)

    summary = " ".join(result)

    if len(summary) > max_length:
        summary = summary[:max_length].rstrip() + "…"

    return summary


def get_article_detail(url):
    try:
        soup = get_soup(url)

        # 新闻标题
        title_tag = soup.select_one("h1")

        title = (
            clean_text(title_tag.get_text(" ", strip=True))
            if title_tag else ""
        )

        if not title and soup.title:
            title = clean_text(soup.title.get_text())

        # 新闻发布时间
        pub_date = None

        date_selectors = [
            'meta[property="article:published_time"]',
            'meta[name="pubdate"]',
            'meta[name="publishdate"]',
            'meta[itemprop="datePublished"]'
        ]

        for selector in date_selectors:
            tag = soup.select_one(selector)

            if tag and tag.get("content"):
                try:
                    pub_date = datetime.fromisoformat(
                        tag["content"].replace("Z", "+00:00")
                    )
                    break
                except Exception:
                    pass

        if pub_date is None:
            for tag in soup.select("time"):
                date_text = tag.get("datetime")

                if date_text:
                    try:
                        pub_date = datetime.fromisoformat(
                            date_text.replace("Z", "+00:00")
                        )
                        break
                    except Exception:
                        pass

        if pub_date is None:
            pub_date = datetime.now(timezone.utc)

        if pub_date.tzinfo is None:
            pub_date = pub_date.replace(tzinfo=timezone.utc)

        # 寻找新闻正文
        article = (
            soup.select_one("article")
            or soup.select_one(".article-content")
            or soup.select_one(".article-body")
            or soup.select_one(".content")
            or soup.select_one("main")
        )

        paragraphs = []

        if article:
            for p in article.select("p"):
                text = clean_text(p.get_text(" ", strip=True))

                if len(text) < 15:
                    continue

                if title and text == title:
                    continue

                paragraphs.append(text)

        # 优先使用网页现成摘要
        summary = get_web_summary(soup, title)

        if summary:
            print("使用网页原有摘要")
        else:
            # 没有网页摘要时才从正文提取
            summary = summarize_from_paragraphs(paragraphs)
            print("网页没有现成摘要，使用正文多段提取")

        return {
            "title": title,
            "summary": summary,
            "pub_date": pub_date
        }

    except Exception as e:
        print(f"新闻详情抓取失败：{url}")
        print(f"错误原因：{e}")
        return None


def main():
    print("开始抓取 Newtalk 中国新闻...")

    links = get_article_links()

    print(f"共找到 {len(links)} 篇新闻链接")

    articles = []
    seen_titles = set()

    for i, item in enumerate(links, 1):
        print(f"正在抓取正文 {i}/{len(links)}")

        detail = get_article_detail(item["link"])

        if not detail:
            continue

        title = detail["title"] or item["title"]

        if not title or title in seen_titles:
            continue

        seen_titles.add(title)

        articles.append({
            "title": title,
            "link": item["link"],
            "summary": detail["summary"],
            "pub_date": detail["pub_date"]
        })

        time.sleep(0.5)

    # 按发布时间从新到旧排序
    articles.sort(
        key=lambda x: x["pub_date"],
        reverse=True
    )

    # 创建 RSS
    rss = Element("rss", version="2.0")
    channel = SubElement(rss, "channel")

    SubElement(channel, "title").text = "Newtalk 中国新闻 RSS"
    SubElement(channel, "link").text = CATEGORY_URL
    SubElement(channel, "description").text = "Newtalk 中国新闻最新报道"
    SubElement(channel, "language").text = "zh-TW"

    SubElement(channel, "lastBuildDate").text = format_datetime(
        datetime.now(timezone.utc)
    )

    for article in articles[:100]:
        item = SubElement(channel, "item")

        SubElement(item, "title").text = article["title"]
        SubElement(item, "link").text = article["link"]

        SubElement(
            item,
            "guid",
            isPermaLink="true"
        ).text = article["link"]

        SubElement(item, "description").text = article["summary"]

        SubElement(item, "category").text = "中国"

        SubElement(item, "pubDate").text = format_datetime(
            article["pub_date"].astimezone(timezone.utc)
        )

    # 无论抓取到多少篇，都生成 feed.xml
    ElementTree(rss).write(
        "feed.xml",
        encoding="utf-8",
        xml_declaration=True
    )

    print("=" * 40)
    print(f"RSS生成成功，共 {len(articles)} 篇新闻")
    print("文件：feed.xml")
    print("=" * 40)


if __name__ == "__main__":
    main()
