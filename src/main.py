"""Command-line interface for library book search."""

import sys
import json
from pathlib import Path
from typing import Optional

import click
import yaml
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich import print as rprint

from .library import LibraryFactory, BaseLibraryAdapter
from .library.base import BookInfo, BookStatus
from .douban import DoubanFetcher, DoubanBookInfo


console = Console()


def load_config(config_path: Optional[str] = None) -> dict:
    """Load configuration from YAML file."""
    if config_path is None:
        # Default config path - use project root
        config_path = Path(__file__).parent.parent / "config" / "libraries.yaml"

    config_path = Path(config_path)
    if not config_path.exists():
        console.print(f"[red]Error: Config file not found: {config_path}[/red]")
        sys.exit(1)

    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_library_adapter(library_name: Optional[str] = None, config: Optional[dict] = None) -> BaseLibraryAdapter:
    """Get library adapter by name."""
    if config is None:
        config = load_config()

    libraries = config.get("libraries", {})
    default_library = config.get("default_library", "zibo")

    library_key = library_name or default_library

    if library_key not in libraries:
        console.print(f"[red]Error: Library '{library_key}' not found in config[/red]")
        console.print(f"[yellow]Available libraries: {', '.join(libraries.keys())}[/yellow]")
        sys.exit(1)

    lib_config = libraries[library_key]

    if not lib_config.get("enabled", True):
        console.print(f"[yellow]Warning: Library '{library_key}' is disabled[/yellow]")

    return LibraryFactory.create(lib_config)


def get_douban_fetcher(config: Optional[dict] = None) -> DoubanFetcher:
    """Get Douban fetcher instance."""
    if config is None:
        config = load_config()
    return DoubanFetcher(config.get("douban", {}))


def display_book_list(books: list, show_details: bool = False):
    """Display list of books in a table."""
    if not books:
        console.print("[yellow]No books found[/yellow]")
        return

    table = Table(title="Search Results", show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Title", style="cyan", max_width=40)
    table.add_column("Author", style="green", max_width=20)
    table.add_column("Publisher", style="blue", max_width=20)
    table.add_column("Available", style="yellow", width=8)

    for i, book in enumerate(books, 1):
        available = f"{book.available_count}/{book.total_count}" if book.holdings else "?"
        table.add_row(
            str(i),
            book.title[:40] + "..." if len(book.title) > 40 else book.title,
            (book.author or "")[:20],
            (book.publisher or "")[:20],
            available
        )

    console.print(table)


def display_book_detail(book: BookInfo, douban_info: Optional[DoubanBookInfo] = None):
    """Display detailed book information."""
    # Title
    console.print()
    console.print(Panel(book.title, style="bold cyan", title="Book Details"))

    # Basic info
    info_table = Table.grid(padding=(0, 2))
    info_table.add_column("Key", style="yellow")
    info_table.add_column("Value", style="white")

    if book.author:
        info_table.add_row("Author", book.author)
    if book.isbn:
        info_table.add_row("ISBN", book.isbn)
    if book.publisher:
        info_table.add_row("Publisher", book.publisher)
    if book.publish_year:
        info_table.add_row("Year", book.publish_year)
    if book.pages:
        info_table.add_row("Pages", str(book.pages))
    if book.price:
        info_table.add_row("Price", book.price)

    console.print(info_table)
    console.print()

    # Douban info
    if douban_info:
        douban_panel = Table.grid(padding=(0, 2))
        douban_panel.add_column("Key", style="yellow")
        douban_panel.add_column("Value", style="white")

        if douban_info.rating:
            rating_text = f"[bold green]{douban_info.rating}[/bold green]"
            if douban_info.rating_count:
                rating_text += f" ({douban_info.rating_count:,} ratings)"
            douban_panel.add_row("Douban Rating", rating_text)

        if douban_info.tags:
            douban_panel.add_row("Tags", ", ".join(douban_info.tags[:5]))

        console.print(Panel(douban_panel, title="Douban Info", style="green"))

        # Summary
        if douban_info.summary:
            summary = douban_info.summary
            if len(summary) > 300:
                summary = summary[:300] + "..."
            console.print()
            console.print(Panel(summary, title="Summary", style="dim"))

    # Holdings
    if book.holdings:
        console.print()
        holdings_table = Table(title="Holdings Information", show_header=True)
        holdings_table.add_column("Location", style="cyan")
        holdings_table.add_column("Call Number", style="yellow")
        holdings_table.add_column("Status", style="white")
        holdings_table.add_column("Floor", style="dim")

        for holding in book.holdings:
            status_style = {
                BookStatus.AVAILABLE: "green",
                BookStatus.BORROWED: "red",
                BookStatus.RESERVED: "yellow",
                BookStatus.UNKNOWN: "dim"
            }.get(holding.status, "white")

            holdings_table.add_row(
                holding.location,
                holding.call_number,
                f"[{status_style}]{holding.status.value}[/{status_style}]",
                str(holding.floor) if holding.floor else "-"
            )

        console.print(holdings_table)
    else:
        console.print()
        console.print("[yellow]No holdings information available[/yellow]")


def display_douban_info(info: DoubanBookInfo):
    """Display Douban book information."""
    console.print()
    console.print(Panel(info.title, style="bold green", title="Douban Info"))

    table = Table.grid(padding=(0, 2))
    table.add_column("Key", style="yellow")
    table.add_column("Value", style="white")

    if info.rating:
        rating_text = f"[bold green]{info.rating}[/bold green]"
        if info.rating_count:
            rating_text += f" ({info.rating_count:,} ratings)"
        table.add_row("Rating", rating_text)

    if info.author:
        table.add_row("Author", info.author)
    if info.publisher:
        table.add_row("Publisher", info.publisher)
    if info.publish_date:
        table.add_row("Published", info.publish_date)
    if info.isbn:
        table.add_row("ISBN", info.isbn)
    if info.price:
        table.add_row("Price", info.price)
    if info.pages:
        table.add_row("Pages", info.pages)
    if info.binding:
        table.add_row("Binding", info.binding)
    if info.tags:
        table.add_row("Tags", ", ".join(info.tags))

    console.print(table)

    if info.summary:
        summary = info.summary
        if len(summary) > 500:
            summary = summary[:500] + "..."
        console.print()
        console.print(Panel(summary, title="Summary", style="dim"))

    if info.douban_url:
        console.print()
        console.print(f"[link={info.douban_url}]Open in Douban[/link]")


# CLI Commands
@click.group()
@click.version_option(version="1.0.0")
def cli():
    """Library Book Search - Search library catalogs and get Douban ratings."""
    pass


@cli.command()
@click.argument("keyword")
@click.option("-l", "--library", "library_name", help="Library name (zibo, shanghai, beijing)")
@click.option("-p", "--page", default=1, help="Page number")
@click.option("-n", "--number", "page_size", default=10, help="Results per page")
@click.option("-d", "--douban", is_flag=True, help="Fetch Douban ratings")
@click.option("-j", "--json", "json_output", is_flag=True, help="Output as JSON")
def search(keyword: str, library_name: Optional[str], page: int, page_size: int,
           douban: bool, json_output: bool):
    """Search for books in library catalog.

    KEYWORD can be a title, author, ISBN, or any search term.

    Examples:
        book-search search "三体"
        book-search search "9787544253994" --douban
        book-search search "百年孤独" -l zibo -p 2
    """
    config = load_config()
    library = get_library_adapter(library_name, config)

    console.print(f"[dim]Searching in {library.name}...[/dim]")

    result = library.search(keyword, page=page, page_size=page_size)

    if json_output:
        output = result.to_dict()
        if douban:
            douban_fetcher = get_douban_fetcher(config)
            for book in output["books"]:
                if book.get("isbn"):
                    db_info = douban_fetcher.search_by_isbn(book["isbn"])
                    if db_info:
                        book["douban"] = db_info.to_dict()
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    display_book_list(result.books)

    console.print()
    console.print(f"[dim]Total: {result.total} results, Page {result.page}[/dim]")

    if result.has_more:
        console.print(f"[dim]Use -p {page + 1} for next page[/dim]")

    # Show Douban info if requested
    if douban and result.books:
        console.print()
        douban_fetcher = get_douban_fetcher(config)

        for book in result.books[:3]:  # Only first 3 to avoid rate limiting
            if book.isbn:
                console.print(f"[dim]Fetching Douban info for: {book.title}...[/dim]")
                db_info = douban_fetcher.search_by_isbn(book.isbn)
                if db_info:
                    console.print(f"  [green]Rating: {db_info.rating} ({db_info.rating_count} ratings)[/green]")
                else:
                    console.print(f"  [yellow]Not found on Douban[/yellow]")


@cli.command()
@click.argument("book_id")
@click.option("-l", "--library", "library_name", help="Library name")
@click.option("-d", "--douban", is_flag=True, help="Fetch Douban info")
@click.option("-j", "--json", "json_output", is_flag=True, help="Output as JSON")
def detail(book_id: str, library_name: Optional[str], douban: bool, json_output: bool):
    """Get detailed book information by ID.

    BOOK_ID is the identifier from search results.

    Examples:
        book-search detail 12345
        book-search detail 12345 --douban
    """
    config = load_config()
    library = get_library_adapter(library_name, config)

    console.print(f"[dim]Fetching details from {library.name}...[/dim]")

    book = library.get_book_detail(book_id)

    if not book:
        console.print("[red]Book not found[/red]")
        sys.exit(1)

    # Fetch Douban info
    douban_info = None
    if douban and book.isbn:
        douban_fetcher = get_douban_fetcher(config)
        console.print("[dim]Fetching Douban info...[/dim]")
        douban_info = douban_fetcher.search_by_isbn(book.isbn)

    if json_output:
        output = book.to_dict()
        if douban_info:
            output["douban"] = douban_info.to_dict()
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    display_book_detail(book, douban_info)


@cli.command()
@click.argument("isbn")
@click.option("-j", "--json", "json_output", is_flag=True, help="Output as JSON")
def douban(isbn: str, douban_info, json_output: bool):
    """Look up book on Douban by ISBN.

    Examples:
        book-search douban 9787544253994
    """
    config = load_config()
    fetcher = get_douban_fetcher(config)

    console.print(f"[dim]Looking up ISBN {isbn} on Douban...[/dim]")

    info = fetcher.search_by_isbn(isbn)

    if not info:
        console.print("[red]Book not found on Douban[/red]")
        sys.exit(1)

    if json_output:
        print(json.dumps(info.to_dict(), ensure_ascii=False, indent=2))
        return

    display_douban_info(info)


@cli.command()
@click.argument("isbn")
@click.option("-l", "--library", "library_name", help="Library name")
@click.option("-j", "--json", "json_output", is_flag=True, help="Output as JSON")
def find(isbn: str, library_name: Optional[str], json_output: bool):
    """Find a book by ISBN in library and show full details.

    This is a convenience command that combines library search
    with Douban lookup.

    Examples:
        book-search find 9787544253994
    """
    config = load_config()
    library = get_library_adapter(library_name, config)

    console.print(f"[dim]Searching {library.name} for ISBN {isbn}...[/dim]")

    # Search library
    book = library.search_by_isbn(isbn)

    if not book:
        console.print("[red]Book not found in library[/red]")

        # Still try Douban
        console.print()
        console.print("[dim]Looking up on Douban...[/dim]")
        douban_fetcher = get_douban_fetcher(config)
        douban_info = douban_fetcher.search_by_isbn(isbn)
        if douban_info:
            display_douban_info(douban_info)
        return

    # Get full details
    if book.library_url:
        book_id = book.library_url.split("/")[-1] or book.library_url.split("=")[-1]
        book = library.get_book_detail(book_id) or book

    # Fetch Douban info
    douban_fetcher = get_douban_fetcher(config)
    douban_info = douban_fetcher.search_by_isbn(isbn)

    if json_output:
        output = book.to_dict()
        if douban_info:
            output["douban"] = douban_info.to_dict()
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    display_book_detail(book, douban_info)


@cli.command()
def libraries():
    """List available libraries."""
    config = load_config()
    libs = config.get("libraries", {})

    table = Table(title="Available Libraries")
    table.add_column("Name", style="cyan")
    table.add_column("Key", style="yellow")
    table.add_column("URL", style="dim")
    table.add_column("Status", style="green")

    for key, lib in libs.items():
        status = "Enabled" if lib.get("enabled", True) else "Disabled"
        status_style = "green" if lib.get("enabled", True) else "dim"
        table.add_row(
            lib.get("name", key),
            key,
            lib.get("base_url", ""),
            f"[{status_style}]{status}[/{status_style}]"
        )

    console.print(table)
    console.print()
    console.print(f"[dim]Default: {config.get('default_library', 'zibo')}[/dim]")


def main():
    """Main entry point."""
    cli()


if __name__ == "__main__":
    main()