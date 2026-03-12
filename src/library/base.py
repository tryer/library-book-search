"""Base library adapter interface and data models."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from enum import Enum


class BookStatus(Enum):
    """Book availability status."""
    AVAILABLE = "可借"
    BORROWED = "借出"
    RESERVED = "预约"
    UNKNOWN = "未知"


@dataclass
class HoldingInfo:
    """Information about a book holding in a specific location."""
    location: str  # 馆藏位置
    call_number: str  # 索书号
    status: BookStatus  # 借阅状态
    floor: Optional[int] = None  # 楼层
    shelf: Optional[str] = None  # 书架
    barcode: Optional[str] = None  # 条形码
    due_date: Optional[str] = None  # 应还日期（如果已借出）

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "location": self.location,
            "call_number": self.call_number,
            "status": self.status.value,
            "floor": self.floor,
            "shelf": self.shelf,
            "barcode": self.barcode,
            "due_date": self.due_date
        }


@dataclass
class BookInfo:
    """Complete book information from library."""
    title: str  # 书名
    book_id: Optional[str] = None  # 图书ID（用于查询详情）
    author: Optional[str] = None  # 作者
    isbn: Optional[str] = None  # ISBN
    publisher: Optional[str] = None  # 出版社
    publish_year: Optional[str] = None  # 出版年份
    pages: Optional[int] = None  # 页数
    price: Optional[str] = None  # 价格
    summary: Optional[str] = None  # 简介
    cover_url: Optional[str] = None  # 封面URL
    holdings: List[HoldingInfo] = field(default_factory=list)  # 馆藏信息
    library_url: Optional[str] = None  # 图书馆详情页URL

    @property
    def available_count(self) -> int:
        """Count available copies."""
        return sum(1 for h in self.holdings if h.status == BookStatus.AVAILABLE)

    @property
    def total_count(self) -> int:
        """Total copies count."""
        return len(self.holdings)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "title": self.title,
            "book_id": self.book_id,
            "author": self.author,
            "isbn": self.isbn,
            "publisher": self.publisher,
            "publish_year": self.publish_year,
            "pages": self.pages,
            "price": self.price,
            "summary": self.summary,
            "cover_url": self.cover_url,
            "holdings": [h.to_dict() for h in self.holdings],
            "library_url": self.library_url,
            "available_count": self.available_count,
            "total_count": self.total_count
        }


@dataclass
class SearchResult:
    """Search result from library."""
    books: List[BookInfo]
    total: int  # Total results found
    page: int  # Current page
    page_size: int  # Results per page
    has_more: bool  # More pages available

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "books": [b.to_dict() for b in self.books],
            "total": self.total,
            "page": self.page,
            "page_size": self.page_size,
            "has_more": self.has_more
        }


class BaseLibraryAdapter(ABC):
    """Abstract base class for library adapters.

    Each library (Zibo, Shanghai, Beijing, etc.) should implement
    this interface to provide search and detail functionality.
    """

    def __init__(self, config: Dict[str, Any]):
        """Initialize adapter with library configuration.

        Args:
            config: Library configuration from libraries.yaml
        """
        self.config = config
        self.name = config.get("name", "Unknown Library")
        self.base_url = config.get("base_url", "")
        self.encoding = config.get("encoding", "utf-8")

    @abstractmethod
    def search(self, keyword: str, page: int = 1, page_size: int = 10) -> SearchResult:
        """Search books by keyword.

        Args:
            keyword: Search keyword (title, author, ISBN, etc.)
            page: Page number (1-indexed)
            page_size: Results per page

        Returns:
            SearchResult with list of books
        """
        pass

    @abstractmethod
    def get_book_detail(self, book_id: str) -> Optional[BookInfo]:
        """Get detailed book information.

        Args:
            book_id: Book identifier from search results

        Returns:
            Complete book information with holdings, or None if not found
        """
        pass

    @abstractmethod
    def check_availability(self, book_id: str) -> List[HoldingInfo]:
        """Check real-time availability of a book.

        Args:
            book_id: Book identifier

        Returns:
            List of holdings with current status
        """
        pass

    def search_by_isbn(self, isbn: str) -> Optional[BookInfo]:
        """Search book by ISBN (convenience method).

        Args:
            isbn: ISBN number (10 or 13 digits)

        Returns:
            Book info if found, None otherwise
        """
        result = self.search(isbn, page_size=1)
        if result.books:
            return result.books[0]
        return None

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}: {self.name}>"