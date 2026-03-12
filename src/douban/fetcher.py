"""Douban book information fetcher.

Fetches book ratings, reviews, and summaries from Douban.
"""

import re
from dataclasses import dataclass, field
from typing import Optional, Dict, Any
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup


@dataclass
class DoubanBookInfo:
    """Book information from Douban."""
    title: str
    rating: Optional[float] = None
    rating_count: Optional[int] = None
    author: Optional[str] = None
    publisher: Optional[str] = None
    publish_date: Optional[str] = None
    isbn: Optional[str] = None
    summary: Optional[str] = None
    cover_url: Optional[str] = None
    price: Optional[str] = None
    pages: Optional[str] = None
    binding: Optional[str] = None  # 装帧
    douban_url: Optional[str] = None
    tags: list = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "title": self.title,
            "rating": self.rating,
            "rating_count": self.rating_count,
            "author": self.author,
            "publisher": self.publisher,
            "publish_date": self.publish_date,
            "isbn": self.isbn,
            "summary": self.summary,
            "cover_url": self.cover_url,
            "price": self.price,
            "pages": self.pages,
            "binding": self.binding,
            "douban_url": self.douban_url,
            "tags": self.tags
        }


class DoubanFetcher:
    """Fetches book information from Douban.

    Douban is a Chinese social network with extensive book ratings
    and reviews. This fetcher scrapes book information by ISBN or title.
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """Initialize Douban fetcher.

        Args:
            config: Configuration dictionary with optional settings
        """
        self.config = config or {}
        self.base_url = self.config.get("base_url", "https://book.douban.com")
        self.timeout = self.config.get("timeout", 15)

        # Setup session with headers to mimic browser
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Referer": "https://book.douban.com/",
        })

    def search_by_isbn(self, isbn: str) -> Optional[DoubanBookInfo]:
        """Search book by ISBN.

        Args:
            isbn: ISBN number (10 or 13 digits)

        Returns:
            DoubanBookInfo if found, None otherwise
        """
        # Clean ISBN
        clean_isbn = re.sub(r"[^0-9Xx]", "", isbn)

        # Try ISBN URL redirect
        url = f"{self.base_url}/isbn/{clean_isbn}/"

        try:
            response = self.session.get(url, timeout=self.timeout, allow_redirects=True)

            if response.status_code == 200:
                # Ensure UTF-8 encoding for Douban pages
                response.encoding = 'utf-8'
                return self._parse_book_page(response.text, response.url)
            elif response.status_code == 404:
                # ISBN not found, try search
                return self._search_by_keyword(clean_isbn)

        except requests.RequestException as e:
            print(f"Douban request failed: {e}")

        return None

    def search_by_title(self, title: str, author: Optional[str] = None) -> Optional[DoubanBookInfo]:
        """Search book by title.

        Args:
            title: Book title
            author: Optional author name for better matching

        Returns:
            DoubanBookInfo if found, None otherwise
        """
        import re
        # 清理书名，去掉副标题和特殊字符
        clean_title = re.split(r'[：:·\-—\s]+', title)[0]
        # 如果清理后的标题太短，使用原标题
        if len(clean_title) < 2:
            clean_title = title

        # 只使用书名搜索（豆瓣suggest API不支持空格分隔的多关键词）
        result = self._search_by_suggest_api(clean_title)

        # 如果找到结果，检查作者是否匹配
        if result and author:
            # 简单检查作者名是否包含在结果中
            result_author = result.author or ''
            if author not in result_author and result_author not in author:
                # 作者不匹配，继续搜索下一本
                pass  # 暂时保留第一个结果

        return result

    def _search_by_suggest_api(self, keyword: str) -> Optional[DoubanBookInfo]:
        """Search using Douban's suggest API."""
        suggest_url = f"{self.base_url}/j/subject_suggest"
        params = {"q": keyword}

        try:
            response = self.session.get(suggest_url, params=params, timeout=self.timeout)

            if response.status_code == 200:
                # 确保正确解码UTF-8
                content = response.content.decode('utf-8', errors='replace')
                data = response.json() if content else []

                # 查找第一个书籍类型的结果 (type="b")
                for item in data:
                    if item.get("type") == "b":
                        # 获取详情页URL
                        url = item.get("url", "")
                        if url:
                            return self._fetch_book_detail(url)

        except requests.RequestException as e:
            print(f"Douban suggest API failed: {e}")

        return None

    def _search_by_keyword(self, keyword: str) -> Optional[DoubanBookInfo]:
        """Search Douban by keyword (fallback method)."""
        search_url = f"{self.base_url}/subject_search"
        params = {"search_text": keyword, "cat": "1001"}  # cat=1001 for books

        try:
            response = self.session.get(search_url, params=params, timeout=self.timeout)

            if response.status_code == 200:
                response.encoding = 'utf-8'
                return self._parse_search_results(response.text)

        except requests.RequestException as e:
            print(f"Douban search failed: {e}")

        return None

    def _parse_search_results(self, html: str) -> Optional[DoubanBookInfo]:
        """Parse search results page."""
        soup = BeautifulSoup(html, "html.parser")

        # Find first book result
        # Douban search results structure
        items = soup.select(".item-root, .subject-item, li[data-url]")

        if not items:
            # Try alternative selectors
            items = soup.select("a[href*='/subject/']")

        for item in items[:1]:  # Take first result
            link = item.select_one("a[href*='/subject/']")
            if link:
                href = link.get("href", "")
                if "/subject/" in href:
                    # Extract subject ID and build URL
                    match = re.search(r"/subject/(\d+)", href)
                    if match:
                        subject_url = f"{self.base_url}/subject/{match.group(1)}/"
                        return self._fetch_book_detail(subject_url)

        return None

    def _fetch_book_detail(self, url: str) -> Optional[DoubanBookInfo]:
        """Fetch and parse book detail page."""
        try:
            response = self.session.get(url, timeout=self.timeout)

            if response.status_code == 200:
                response.encoding = 'utf-8'
                return self._parse_book_page(response.text, url)

        except requests.RequestException as e:
            print(f"Failed to fetch book detail: {e}")

        return None

    def _parse_book_page(self, html: str, url: str) -> Optional[DoubanBookInfo]:
        """Parse Douban book page."""
        soup = BeautifulSoup(html, "html.parser")

        # Extract title
        title_elem = soup.select_one("h1 span[property='v:itemreviewed'], h1 a, #wrapper h1")
        title = title_elem.get_text(strip=True) if title_elem else "Unknown"

        # Extract rating
        rating = None
        rating_elem = soup.select_one("strong.rating_num, [property='v:average']")
        if rating_elem:
            try:
                rating = float(rating_elem.get_text(strip=True))
            except ValueError:
                pass

        # Extract rating count
        rating_count = None
        count_elem = soup.select_one("span.rating_people, [property='v:votes']")
        if count_elem:
            count_text = count_elem.get_text(strip=True)
            match = re.search(r"(\d+)", count_text)
            if match:
                rating_count = int(match.group(1))

        # Extract summary
        summary = None
        summary_elem = soup.select_one("#link-report .intro, div[property='v:summary'], .all.hidden")
        if summary_elem:
            summary = summary_elem.get_text(strip=True)
        else:
            # Try shorter intro
            summary_elem = soup.select_one(".intro")
            if summary_elem:
                summary = summary_elem.get_text(strip=True)

        # Extract cover image
        cover_url = None
        cover_elem = soup.select_one("#mainpic img, #cover img, img[rel='v:photo']")
        if cover_elem:
            cover_url = cover_elem.get("src") or cover_elem.get("data-src")

        # Extract book info from #info section
        info = self._parse_info_section(soup)

        # Extract tags
        tags = []
        tag_elems = soup.select(".tags-body a, [property='v:genre']")
        for tag in tag_elems[:10]:
            tag_text = tag.get_text(strip=True)
            if tag_text:
                tags.append(tag_text)

        return DoubanBookInfo(
            title=title,
            rating=rating,
            rating_count=rating_count,
            author=info.get("author"),
            publisher=info.get("publisher"),
            publish_date=info.get("publish_date"),
            isbn=info.get("isbn"),
            summary=summary,
            cover_url=cover_url,
            price=info.get("price"),
            pages=info.get("pages"),
            binding=info.get("binding"),
            douban_url=url,
            tags=tags
        )

    def _parse_info_section(self, soup) -> Dict[str, Optional[str]]:
        """Parse the info section for book details."""
        info = {}

        # Get info section text
        info_elem = soup.select_one("#info, .subject.clearfix")
        if not info_elem:
            return info

        info_text = info_elem.get_text()

        # Define patterns for extraction
        patterns = {
            "author": [r"作者[:：]\s*(.+?)(?=\n|出版社|$)", r"作者[:：](.+?)$", r"作\s*者[:：]\s*([^\n]+)"],
            "publisher": [r"出版社[:：]\s*([^\n]+)", r"出\s*版\s*社[:：]\s*([^\n]+)"],
            "publish_date": [r"出版年[:：]\s*([^\n]+)", r"出版年[:：](.+?)$"],
            "isbn": [r"ISBN[:：]\s*(\d+[\dXx]?)", r"ISBN[:：](\d+[\dXx]?)"],
            "pages": [r"页数[:：]\s*([^\n]+)", r"页\s*数[:：]\s*([^\n]+)"],
            "price": [r"定价[:：]\s*([^\n]+)", r"价\s*格[:：]\s*([^\n]+)"],
            "binding": [r"装帧[:：]\s*([^\n]+)", r"装\s*帧[:：]\s*([^\n]+)"],
        }

        for key, pattern_list in patterns.items():
            for pattern in pattern_list:
                match = re.search(pattern, info_text)
                if match:
                    value = match.group(1).strip()
                    # Clean up trailing spaces and slashes
                    value = re.sub(r"\s*/\s*$", "", value)
                    if value:
                        info[key] = value
                        break

        return info

    def get_book_by_douban_id(self, douban_id: str) -> Optional[DoubanBookInfo]:
        """Get book by Douban subject ID.

        Args:
            douban_id: Douban subject ID (e.g., "1234567")

        Returns:
            DoubanBookInfo if found, None otherwise
        """
        url = f"{self.base_url}/subject/{douban_id}/"
        return self._fetch_book_detail(url)