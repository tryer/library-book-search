"""Zibo Library adapter implementation."""

import re
import urllib.parse
from typing import Dict, Any, List, Optional

import requests
from bs4 import BeautifulSoup

from .base import (
    BaseLibraryAdapter, BookInfo, HoldingInfo,
    BookStatus, SearchResult
)
from .factory import LibraryFactory


@LibraryFactory.register("opac")
class OPACLibraryAdapter(BaseLibraryAdapter):
    """Generic OPAC (Online Public Access Catalog) library adapter.

    This adapter works with standard OPAC systems commonly used
    by Chinese public libraries. It can be configured via the
    libraries.yaml configuration file.
    """

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.search_url = config.get("search_url", "")
        self.detail_url = config.get("detail_url", "")
        self.selectors = config.get("selectors", {})
        self.search_params = config.get("search_params", {})
        self.location_mapping = config.get("location_mapping", {})

        # Setup session with headers
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })

    def search(self, keyword: str, page: int = 1, page_size: int = 10) -> SearchResult:
        """Search books by keyword."""
        try:
            # Build search parameters based on library config
            params = {}

            # Add keyword parameter
            keyword_param = self.search_params.get("keyword", "q")
            params[keyword_param] = keyword

            # Add pagination - some libraries use 0-based start offset
            page_param = self.search_params.get("page", "start")
            if page_param == "start":
                # 0-based offset (e.g., start=0 for first page)
                params[page_param] = (page - 1) * page_size
            else:
                # 1-based page number
                params[page_param] = page

            # Add page size/rows
            rows_param = self.search_params.get("page_size", "rows")
            params[rows_param] = page_size

            # Add optional search parameters if configured
            if self.search_params.get("search_way"):
                params[self.search_params["search_way"]] = "title"
            if self.search_params.get("search_source"):
                params[self.search_params["search_source"]] = "reader"

            response = self.session.get(
                self.search_url,
                params=params,
                timeout=15
            )
            # Use content and decode manually for better encoding handling
            response.encoding = self.encoding
            html_content = response.content.decode(self.encoding, errors='replace')

            return self._parse_search_results(html_content, page, page_size)

        except requests.RequestException as e:
            print(f"Search request failed: {e}")
            return SearchResult(books=[], total=0, page=page, page_size=page_size, has_more=False)

    def _parse_search_results(self, html: str, page: int, page_size: int) -> SearchResult:
        """Parse search results HTML."""
        soup = BeautifulSoup(html, "html.parser")
        books = []

        # For Zibo library, use div[bookrecno] selector (most reliable)
        book_items = soup.select("div[bookrecno]")

        # Fallback to other common selectors
        if not book_items:
            book_items = (
                soup.select(self.selectors.get("book_list", ".book-item")) or
                soup.select(".resultTable tr") or
                soup.select(".search-result-item") or
                soup.select(".result-item") or
                soup.select("tr[id^='record']") or
                soup.select(".list-group-item")
            )

        for item in book_items[:page_size]:
            book = self._parse_search_item(item)
            if book:
                books.append(book)

        # Try to extract total count from search_meta section
        total = self._extract_total_count(soup)
        has_more = len(books) == page_size and total > page * page_size

        return SearchResult(
            books=books,
            total=total,
            page=page,
            page_size=page_size,
            has_more=has_more
        )

    def _parse_search_item(self, item) -> Optional[BookInfo]:
        """Parse a single search result item."""
        try:
            # Extract title - try multiple selectors for different OPAC systems
            title_elem = (
                item.select_one(self.selectors.get("book_title", ".title")) or
                item.select_one("a[href*='book']") or
                item.select_one("a[href*='detail']") or
                item.select_one(".bookname a") or
                item.select_one(".bookmetaTitle a") or
                item.select_one(".title-link") or
                item.select_one("a.title-link")
            )
            if not title_elem:
                return None

            title = title_elem.get_text(strip=True)

            # Extract book ID - first check if item itself has bookrecno attribute
            book_id = item.get("bookrecno")

            # Extract from href or onclick/JavaScript
            if not book_id:
                href = title_elem.get("href", "")
                book_id = self._extract_book_id(href)

                if not book_id:
                    onclick = item.get("onclick", "")
                    book_id = self._extract_book_id_from_js(onclick or href)

                if not book_id:
                    bookrecno_elem = item.select_one("[bookrecno]")
                    if bookrecno_elem:
                        book_id = bookrecno_elem.get("bookrecno")

            # Extract other info with extended selectors
            author = self._extract_text(item, "book_author", ".author")
            if not author:
                author_elem = item.select_one(".author-link")
                if author_elem:
                    author = author_elem.get_text(strip=True)
            
            isbn = self._extract_text(item, "book_isbn", ".isbn")
            publisher = self._extract_text(item, "book_publisher", ".publisher")
            if not publisher:
                pub_elem = item.select_one(".publisher-link")
                if pub_elem:
                    publisher = pub_elem.get_text(strip=True)

            # Build detail URL
            if book_id:
                detail_url = f"{self.detail_url}/{book_id}"
            else:
                detail_url = None

            return BookInfo(
                title=title,
                book_id=book_id,
                author=author,
                isbn=self._clean_isbn(isbn),
                publisher=publisher,
                library_url=detail_url
            )

        except Exception as e:
            print(f"Error parsing search item: {e}")
            return None

    def _extract_text(self, item, selector_key: str, fallback: str) -> Optional[str]:
        """Extract text using selector from config or fallback."""
        selector = self.selectors.get(selector_key, fallback)
        elem = item.select_one(selector)
        if elem:
            text = elem.get_text(strip=True)
            # Clean up common prefixes
            for prefix in ["作者：", "Author:", "出版社：", "Publisher:", "ISBN："]:
                text = text.replace(prefix, "")
            return text.strip() or None
        return None

    def _extract_book_id(self, url: str) -> Optional[str]:
        """Extract book ID from URL."""
        patterns = [
            r"/book/(\d+)",
            r"/detail/(\d+)",
            r"[?&]id=(\d+)",
            r"/(\d+)$"
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None

    def _extract_book_id_from_js(self, js_code: str) -> Optional[str]:
        """Extract book ID from JavaScript function calls like bookDetail(900030495,1,0)."""
        if not js_code:
            return None
        
        # Patterns for common OPAC JavaScript functions
        patterns = [
            r"bookDetail\((\d+)",
            r"viewBook\((\d+)",
            r"showDetail\((\d+)",
            r"goToDetail\((\d+)",
        ]
        for pattern in patterns:
            match = re.search(pattern, js_code)
            if match:
                return match.group(1)
        return None

    def _extract_total_count(self, soup) -> int:
        """Extract total result count from page."""
        # For Zibo library, look for the search_meta section with result count
        search_meta = soup.select_one("#search_meta")
        if search_meta:
            text = search_meta.get_text()
            # Pattern: "检索到: 1 条结果" or "检索结果：63 条"
            match = re.search(r'检索到[:：]?\s*(\d+)\s*条', text)
            if match:
                return int(match.group(1))
            match = re.search(r'检索结果[:：]?\s*(\d+)\s*条', text)
            if match:
                return int(match.group(1))

        # Fallback to common patterns in full page text
        text = soup.get_text()
        patterns = [
            r'检索到[:：]?\s*(\d+)\s*条',
            r'检索结果[:：]?\s*(\d+)\s*条',
            r"共\s*(\d+)\s*条",
            r"找到\s*(\d+)\s*条",
            r"总计\s*(\d+)\s*条",
            r"(\d+)\s*results",
            r"Total:\s*(\d+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return int(match.group(1))

        return 0

    def get_book_detail(self, book_id: str) -> Optional[BookInfo]:
        """Get detailed book information."""
        try:
            # 获取书籍基本信息
            api_url = f"{self.base_url}/opac/api/book/{book_id}"
            response = self.session.get(api_url, timeout=15)

            book_info = None
            if response.status_code == 200:
                response.encoding = 'utf-8'
                data = response.json()
                if data and 'biblios' in data:
                    book_info = self._parse_api_response(data, book_id)

            # 单独获取馆藏信息
            holdings = self._fetch_holdings(book_id)

            if book_info:
                book_info.holdings = holdings
                return book_info

            # 回退到HTML解析
            detail_url = f"{self.detail_url}/{book_id}"
            response = self.session.get(detail_url, timeout=15)

            if response.status_code != 200:
                return None

            # Decode with proper encoding
            html_content = response.content.decode(self.encoding, errors='replace')
            book_info = self._parse_book_detail(html_content, book_id)
            if book_info:
                book_info.holdings = holdings if holdings else book_info.holdings
            return book_info

        except requests.RequestException as e:
            print(f"Failed to get book detail: {e}")
            return None

    def _fetch_holdings(self, book_id: str) -> List[HoldingInfo]:
        """Fetch holdings information from separate API."""
        holdings = []
        try:
            holding_url = f"{self.base_url}/opac/api/holding/{book_id}"
            params = {
                "limitLibcodes": "",
                "isCluster": "false"
            }
            response = self.session.get(holding_url, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()
                holding_list = data.get('holdingList', [])
                local_map = data.get('localMap', {})

                for h in holding_list:
                    local_code = h.get('curlocal', '')
                    location = local_map.get(local_code, local_code)

                    # 状态: state 字段，需要判断
                    # 根据实际数据，state 可能是数字: 1=可借, 3=借出 等
                    state = h.get('state', 0)
                    status = self._parse_holding_state(state)

                    holdings.append(HoldingInfo(
                        location=location,
                        call_number=h.get('callno', ''),
                        status=status,
                        barcode=h.get('barcode'),
                        floor=self._map_location_to_floor(location)
                    ))
        except Exception as e:
            print(f"Failed to fetch holdings: {e}")

        return holdings

    def _parse_holding_state(self, state: int) -> BookStatus:
        """Parse holding state number to BookStatus."""
        # 根据图书馆系统状态码映射
        # 1 = 在馆可借, 3 = 借出, 其他状态需要根据实际情况调整
        state_map = {
            1: BookStatus.AVAILABLE,
            2: BookStatus.AVAILABLE,  # 可能是其他可借状态
            3: BookStatus.BORROWED,
            4: BookStatus.RESERVED,
        }
        return state_map.get(state, BookStatus.UNKNOWN)

    def _parse_api_response(self, data: dict, book_id: str) -> Optional[BookInfo]:
        """Parse API response for book detail."""
        biblios = data.get('biblios', {})
        holdings_data = data.get('holdings', [])

        # 解析馆藏信息
        holdings = []
        for h in holdings_data:
            status_text = h.get('bookstatname', '')
            status = self._parse_status(status_text)
            holdings.append(HoldingInfo(
                location=h.get('localname', ''),
                call_number=h.get('callno', ''),
                status=status,
                floor=self._map_location_to_floor(h.get('localname', ''))
            ))

        return BookInfo(
            title=biblios.get('title', ''),
            book_id=book_id,
            author=biblios.get('author'),
            isbn=biblios.get('isbn'),
            publisher=biblios.get('publisher'),
            publish_year=biblios.get('pubdate'),
            pages=biblios.get('page'),
            price=biblios.get('price'),
            summary=biblios.get('summary'),
            cover_url=biblios.get('coverUrl'),
            holdings=holdings,
            library_url=f"{self.detail_url}/{book_id}"
        )

    def _parse_book_detail(self, html: str, book_id: str) -> Optional[BookInfo]:
        """Parse book detail page."""
        soup = BeautifulSoup(html, "html.parser")

        # For Zibo library, parse the book info table (usually the second table)
        tables = soup.select("table")
        title = None
        author = None
        publisher = None
        publish_year = None
        
        if len(tables) >= 2:
            # Second table usually contains book info
            info_table = tables[1]
            rows = info_table.select("tr")
            
            # Row 0: Title (e.g., "三体：Ⅲ")
            if len(rows) > 0:
                title_text = rows[0].get_text(strip=True)
                if title_text and ":" not in title_text and "/" not in title_text:
                    title = title_text
            
            # Row 1: Title/Author (e.g., "题名/责任者：三体/\n刘慈欣")
            if len(rows) > 1:
                row1_text = rows[1].get_text()
                if "/" in row1_text:
                    parts = row1_text.split("/")
                    if len(parts) >= 3:
                        # Format: "题名/责任者：三体/刘慈欣"
                        # Part 2 should be author
                        author = ' '.join(parts[2].split())
                    elif len(parts) == 2:
                        # Extract title from first part after :
                        title_part = parts[0]
                        if ":" in title_part or ":" in title_part:
                            title = title_part.split(":", 1)[-1].split(":", 1)[-1].strip()
                        # Extract author from second part - clean up whitespace
                        author_raw = parts[1]
                        # Remove tabs, newlines, extra spaces
                        author = ' '.join(author_raw.split())
            
            # Row 2: Publisher/Year (e.g., "出版发行::重庆出版社，\n2010")
            if len(rows) > 2:
                row2_text = rows[2].get_text()
                # Look for year (4 digits)
                import re
                year_match = re.search(r'(20\d{2})', row2_text)
                if year_match:
                    publish_year = year_match.group(1)
                # Extract publisher
                if "出版社" in row2_text:
                    pub_match = re.search(r'[:：]\s*([^\n，,]+出版社)', row2_text)
                    if pub_match:
                        publisher = pub_match.group(1).strip()

        # Try standard selectors as fallback
        if not title:
            title = self._extract_detail_text(soup, [".book-title", "h1.title", "#bookname", ".bookname", "h1"])
        if not author:
            author = self._extract_detail_text(soup, [".author", "#author", "[itemprop='author']", "a[href*='author']"])
        if not publisher:
            publisher = self._extract_detail_text(soup, [".publisher", "#publisher", "[itemprop='publisher']", "a[href*='publisher']"])
        if not publish_year:
            publish_year = self._extract_detail_text(soup, [".year", "#pubdate", ".publish-date"])
        
        isbn = self._clean_isbn(self._extract_detail_text(soup, [".isbn", "#isbn", "[itemprop='isbn']"]))
        pages = self._extract_detail_text(soup, [".pages", "#pages", "[itemprop='numberOfPages']"])
        price = self._extract_detail_text(soup, [".price", "#price", "[itemprop='price']"])
        summary = self._extract_detail_text(soup, [".summary", "#intro", ".intro", "[itemprop='description']", ".book-summary"])
        cover_url = self._extract_cover_url(soup)

        # Parse holdings
        holdings = self._parse_holdings(soup)

        return BookInfo(
            title=title or f"Book {book_id}",
            book_id=book_id,
            author=author,
            isbn=isbn,
            publisher=publisher,
            publish_year=publish_year,
            pages=int(pages) if pages and pages.isdigit() else None,
            price=price,
            summary=summary,
            cover_url=cover_url,
            holdings=holdings,
            library_url=f"{self.detail_url}/{book_id}"
        )

    def _extract_detail_text(self, soup, selectors: List[str]) -> Optional[str]:
        """Extract text using multiple possible selectors."""
        for selector in selectors:
            elem = soup.select_one(selector)
            if elem:
                text = elem.get_text(strip=True)
                # Remove common label prefixes
                text = re.sub(r'^[^:：]+[：:]\s*', '', text)
                return text or None
        return None

    def _extract_cover_url(self, soup) -> Optional[str]:
        """Extract book cover URL."""
        img_selectors = ["#cover img", ".book-cover img", "img.cover", "#mainpic img"]
        for selector in img_selectors:
            elem = soup.select_one(selector)
            if elem:
                return elem.get("src") or elem.get("data-src")
        return None

    def _parse_holdings(self, soup) -> List[HoldingInfo]:
        """Parse holdings information from detail page."""
        holdings = []

        # For Zibo library, look for holdingPreviewDiv or table-based holdings
        holding_div = soup.select_one("#holdingPreviewDiv")
        if holding_div:
            # Try to parse from holding preview div
            rows = holding_div.select("tr")
            for row in rows:
                holding = self._parse_holding_row(row)
                if holding:
                    holdings.append(holding)
            if holdings:
                return holdings

        # Try table-based holdings (common in OPAC)
        table_selectors = [
            ".holding-table tr",
            ".holding-list tr",
            "#holding-list tr",
            "table.holding tbody tr",
            ".copy-info tr",
            ".expressTable tr"
        ]

        rows = []
        for selector in table_selectors:
            rows = soup.select(selector)
            if rows:
                break

        for row in rows:
            holding = self._parse_holding_row(row)
            if holding:
                holdings.append(holding)

        return holdings

    def _parse_holding_row(self, row) -> Optional[HoldingInfo]:
        """Parse a single holding row."""
        try:
            cells = row.select("td")
            if len(cells) < 2:
                return None

            # Common patterns: [location, call_number, status, ...]
            location = cells[0].get_text(strip=True) if len(cells) > 0 else ""
            call_number = cells[1].get_text(strip=True) if len(cells) > 1 else ""
            status_text = cells[2].get_text(strip=True) if len(cells) > 2 else ""

            # Parse status
            status = self._parse_status(status_text)

            # Map location to floor
            floor = self._map_location_to_floor(location)

            return HoldingInfo(
                location=location,
                call_number=call_number,
                status=status,
                floor=floor
            )

        except Exception:
            return None

    def _parse_status(self, status_text: str) -> BookStatus:
        """Parse book status from text."""
        status_text = status_text.lower()

        if any(kw in status_text for kw in ["可借", "在馆", "available", "借阅"]):
            return BookStatus.AVAILABLE
        elif any(kw in status_text for kw in ["借出", "外借", "借阅", "borrowed", "借出"]):
            return BookStatus.BORROWED
        elif any(kw in status_text for kw in ["预约", "预订", "reserved"]):
            return BookStatus.RESERVED

        return BookStatus.UNKNOWN

    def _map_location_to_floor(self, location: str) -> Optional[int]:
        """Map location text to floor number."""
        for key, info in self.location_mapping.items():
            if key in location:
                return info.get("floor")
        return None

    def check_availability(self, book_id: str) -> List[HoldingInfo]:
        """Check real-time availability of a book."""
        book_info = self.get_book_detail(book_id)
        return book_info.holdings if book_info else []

    def _clean_isbn(self, isbn: Optional[str]) -> Optional[str]:
        """Clean ISBN string, keeping only digits and X."""
        if not isbn:
            return None
        return re.sub(r"[^0-9Xx]", "", isbn)