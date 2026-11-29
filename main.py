
def get_web_summary(soup, title):
    # 优先使用网页原有摘要
    selectors = [
        'meta[property="og:description"]',
        'meta[name="description"]',
        'meta[name="twitter:description"]',
        'meta[property="article:description"]'
    ]

    for selector in selectors:
        tag = soup.select_one(selector)
        if tag:
            content = clean_text(tag.get("content", ""))
            if content and content != title and len(content) >= 20:
                return content

    # 尝试网站页面中独立的摘要区域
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
            if content and content != title and len(content) >= 30:
                return content

    return ""


def summarize_from_paragraphs(paragraphs, max_length=700):
    # 过滤过短段落、重复及无意义内容
    cleaned = []

    skip_words = [
        "延伸閱讀", "延伸阅读", "相關新聞", "相关新闻",
        "猜你喜歡", "猜你喜欢", "責任編輯", "责任编辑",
        "版權所有", "版权所有", "廣告", "广告"
    ]

    for p in paragraphs:
        p = clean_text(p)

        if len(p) < 35:
            continue

        if any(word in p for word in skip_words):
            continue

        if p not in cleaned:
            cleaned.append(p)

    if not cleaned:
        return "点击标题阅读全文。"

    # 正文不长时，尽可能保留全文主要内容
    full_text = " ".join(cleaned)

    if len(full_text) <= max_length:
        return full_text

    # 长文章：从前、中、后段选取内容，避免只截取第一句话
    count = len(cleaned)

    indexes = set()

    # 前段：交代事件背景和主要新闻
    indexes.update(range(min(3, count)))

    # 中段：补充事件经过、原因、细节
    indexes.add(count // 3)
    indexes.add(count // 2)
    indexes.add((count * 2) // 3)

    # 后段：补充结果、回应、后续发展
    indexes.update(range(max(0, count - 2), count))

    selected = []
    for i in sorted(indexes):
        if 0 <= i < count and cleaned[i] not in selected:
            selected.append(cleaned[i])

    # 如果选出的内容超过长度限制，均衡保留各段内容
    result = " ".join(selected)

    if len(result) <= max_length:
        return result

    # 进一步从所选段落中均衡截取，而非仅截取开头
    parts = selected
    budget = max_length // len(parts)
    balanced = []

    for p in parts:
        if len(p) <= budget:
            balanced.append(p)
        else:
            balanced.append(p[:budget].rstrip() + "…")

    result = " ".join(balanced)

    if len(result) > max_length:
        result = result[:max_length].rstrip() + "…"

    return result


def get_article_detail(url):
    try:
        soup = get_soup(url)

        # 标题
        title_tag = soup.select_one("h1")
        title = clean_text(title_tag.get_text(" ", strip=True)) if title_tag else ""

        if not title:
            title = clean_text(soup.title.get_text()) if soup.title else ""

        # 发布时间
        pub_date = None

        for selector in [
            'meta[property="article:published_time"]',
            'meta[name="pubdate"]',
            'meta[name="publishdate"]',
            'meta[itemprop="datePublished"]'
        ]:
            tag = soup.select_one(selector)
            if tag and tag.get("content"):
                try:
                    pub_date = datetime.fromisoformat(
                        tag["content"].replace("Z", "+00:00")
                    )
                    break
                except:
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
                    except:
                        pass

        if pub_date is None:
            pub_date = datetime.now(timezone.utc)

        if pub_date.tzinfo is None:
            pub_date = pub_date.replace(tzinfo=timezone.utc)

        # 正文区域
        article = (
            soup.select_one("article")
            or soup.select_one(".article-content")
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

        # 第一优先：网站现成摘要
        summary = get_web_summary(soup, title)

        if summary:
            print("使用网页原有摘要")
        else:
            # 网页没有摘要，才使用正文多段概括兜底
            summary = summarize_from_paragraphs(paragraphs)
            print("网页无现成摘要，使用正文多段提取")

        return {
            "title": title,
            "summary": summary,
            "pub_date": pub_date
        }

    except Exception as e:
        print(f"新闻详情抓取失败：{url}，错误：{e}")
        return None

if __name__ == "__main__":
    main()
