"""Web interface for library book search."""

import os
import sys
import json
from pathlib import Path

from flask import Flask, render_template, jsonify, request, Response

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.library import LibraryFactory
from src.douban import DoubanFetcher
from src.library.base import BookStatus, BookInfo
import yaml

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False  # Preserve Chinese characters in JSON

# Load configuration
def load_config():
    """Load configuration from YAML file."""
    config_path = Path(__file__).parent.parent / "config" / "libraries.yaml"
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

CONFIG = load_config()


@app.after_request
def after_request(response):
    """Add UTF-8 encoding header to all responses."""
    # Only set JSON content-type for API routes, not HTML pages
    if request.path.startswith('/api/'):
        response.headers.add('Content-Type', 'application/json; charset=utf-8')
    else:
        response.headers.add('Content-Type', 'text/html; charset=utf-8')
    response.headers.add('Access-Control-Allow-Origin', '*')
    return response


def get_library_adapter(library_name=None):
    """Get library adapter by name."""
    libraries = CONFIG.get("libraries", {})
    default_library = CONFIG.get("default_library", "zibo")
    library_key = library_name or default_library

    if library_key not in libraries:
        return None

    return LibraryFactory.create(libraries[library_key])


def get_douban_fetcher():
    """Get Douban fetcher instance."""
    return DoubanFetcher(CONFIG.get("douban", {}))


def book_to_dict(book, douban_info=None):
    """Convert book info to dictionary for JSON response."""
    def safe_str(s):
        """Safely convert string to UTF-8."""
        if s is None:
            return None
        if isinstance(s, str):
            return s
        return str(s)
    
    result = {
        "title": safe_str(book.title),
        "book_id": safe_str(book.book_id),
        "author": safe_str(book.author),
        "isbn": safe_str(book.isbn),
        "publisher": safe_str(book.publisher),
        "publish_year": safe_str(book.publish_year),
        "pages": book.pages,
        "price": safe_str(book.price),
        "summary": safe_str(book.summary),
        "cover_url": safe_str(book.cover_url),
        "library_url": safe_str(book.library_url),
        "available_count": book.available_count,
        "total_count": book.total_count,
        "holdings": [
            {
                "location": safe_str(h.location),
                "call_number": safe_str(h.call_number),
                "status": h.status.value,
                "floor": h.floor,
                "status_class": "text-success" if h.status == BookStatus.AVAILABLE else "text-danger"
            }
            for h in book.holdings
        ]
    }

    if douban_info:
        result["douban"] = {
            "rating": douban_info.rating,
            "rating_count": douban_info.rating_count,
            "summary": safe_str(douban_info.summary),
            "tags": douban_info.tags[:5] if douban_info.tags else [],
            "url": safe_str(douban_info.douban_url)
        }

    return result


@app.route("/")
def index():
    """Home page with search form."""
    libraries = CONFIG.get("libraries", {})
    default_library = CONFIG.get("default_library", "zibo")

    library_list = [
        {"key": key, "name": lib.get("name", key), "enabled": lib.get("enabled", True)}
        for key, lib in libraries.items()
    ]

    return render_template("index.html",
                          libraries=library_list,
                          default_library=default_library)


@app.route("/api/search")
def api_search():
    """API endpoint for book search."""
    keyword = request.args.get("q", "").strip()
    library_name = request.args.get("library")
    page = int(request.args.get("page", 1))
    fetch_douban = request.args.get("douban", "false").lower() == "true"

    if not keyword:
        return jsonify({"error": "Missing search keyword"}), 400

    library = get_library_adapter(library_name)
    if not library:
        return jsonify({"error": "Library not found"}), 404

    result = library.search(keyword, page=page)

    books = []
    douban_fetcher = get_douban_fetcher() if fetch_douban else None

    for book in result.books:
        douban_info = None
        if fetch_douban and douban_fetcher:
            # 优先使用ISBN搜索，否则使用书名+作者搜索
            if book.isbn:
                douban_info = douban_fetcher.search_by_isbn(book.isbn)
            if not douban_info and book.title:
                douban_info = douban_fetcher.search_by_title(book.title, book.author)
        books.append(book_to_dict(book, douban_info))

    return jsonify({
        "books": books,
        "total": result.total,
        "page": result.page,
        "has_more": result.has_more,
        "library_name": library.name
    })


@app.route("/api/book/<book_id>")
def api_book_detail(book_id):
    """API endpoint for book detail."""
    library_name = request.args.get("library")
    fetch_douban = request.args.get("douban", "true").lower() == "true"

    library = get_library_adapter(library_name)
    if not library:
        return jsonify({"error": "Library not found"}), 404

    book = library.get_book_detail(book_id)
    if not book:
        return jsonify({"error": "Book not found"}), 404

    douban_info = None
    if fetch_douban:
        douban_fetcher = get_douban_fetcher()
        # 优先使用ISBN搜索，否则使用书名+作者搜索
        if book.isbn:
            douban_info = douban_fetcher.search_by_isbn(book.isbn)
        if not douban_info and book.title:
            douban_info = douban_fetcher.search_by_title(book.title, book.author)

    return jsonify(book_to_dict(book, douban_info))


@app.route("/api/douban/<isbn>")
def api_douban_lookup(isbn):
    """API endpoint for Douban lookup."""
    fetcher = get_douban_fetcher()
    info = fetcher.search_by_isbn(isbn)

    if not info:
        return jsonify({"error": "Book not found on Douban"}), 404

    return jsonify({
        "title": info.title,
        "rating": info.rating,
        "rating_count": info.rating_count,
        "author": info.author,
        "publisher": info.publisher,
        "summary": info.summary,
        "tags": info.tags,
        "url": info.douban_url
    })


@app.route("/api/libraries")
def api_libraries():
    """API endpoint to list available libraries."""
    libraries = CONFIG.get("libraries", {})
    default_library = CONFIG.get("default_library", "zibo")

    result = []
    for key, lib in libraries.items():
        result.append({
            "key": key,
            "name": lib.get("name", key),
            "base_url": lib.get("base_url", ""),
            "enabled": lib.get("enabled", True)
        })

    return jsonify({
        "libraries": result,
        "default": default_library
    })


@app.route("/search")
def search_page():
    """Search results page."""
    keyword = request.args.get("q", "").strip()
    library_name = request.args.get("library")
    page = int(request.args.get("page", 1))

    if not keyword:
        return render_template("search.html", error="Please enter a search term")

    library = get_library_adapter(library_name)
    if not library:
        return render_template("search.html", error="Library not found")

    result = library.search(keyword, page=page)

    return render_template("search.html",
                          keyword=keyword,
                          library=library,
                          books=result.books,
                          total=result.total,
                          page=result.page,
                          has_more=result.has_more)


@app.route("/book/<book_id>")
def book_detail_page(book_id):
    """Book detail page."""
    library_name = request.args.get("library")
    library = get_library_adapter(library_name)

    if not library:
        return render_template("error.html", error="Library not found"), 404

    book = library.get_book_detail(book_id)

    if not book:
        return render_template("error.html", error="Book not found"), 404

    # Fetch Douban info
    douban_info = None
    if book.isbn:
        douban_fetcher = get_douban_fetcher()
        douban_info = douban_fetcher.search_by_isbn(book.isbn)

    return render_template("book.html",
                          library=library,
                          book=book,
                          douban_info=douban_info)


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(debug=debug, host="0.0.0.0", port=port)