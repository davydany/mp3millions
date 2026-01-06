"""Scraper for extracting download data from MP3Million."""

import re

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright, Page

from .auth import create_authenticated_context
from .models import Album, Session

BASE_URL = "https://www.mp3million.com"


def parse_album_from_card(card_div) -> Album | None:
    """
    Parse an album entry from a BeautifulSoup element.

    Expected structure:
    - div.ex-card-col containing:
      - h3.s-title: "Artist \ Album Name"
      - ul.fast-info with li elements: Year, Tracks, Size, Duration
      - li.ico-zip with a[title="Download in Zip"]
    """
    try:
        # Get heading text (contains "Artist \ Album Name")
        heading = card_div.find("h3", class_="s-title")
        if not heading:
            return None
        heading_text = heading.get_text(strip=True)

        # Parse artist and album name
        # Format: "Artist \ Album Name" or just "Album Name"
        if " \\ " in heading_text:
            parts = heading_text.split(" \\ ", 1)
            artist = parts[0].strip()
            album_name = parts[1].strip()
        elif "\\" in heading_text:
            parts = heading_text.split("\\", 1)
            artist = parts[0].strip()
            album_name = parts[1].strip()
        else:
            artist = "Unknown"
            album_name = heading_text.strip()

        # Parse metadata from ul.fast-info
        year = 0
        tracks_owned = 0
        tracks_total = 0
        size_mb = 0.0
        duration = ""
        download_url = None

        fast_info = card_div.find("ul", class_="fast-info")
        if fast_info:
            for li in fast_info.find_all("li"):
                text = li.get_text()

                if "Year:" in text:
                    year_match = re.search(r"Year:\s*(\d+)", text)
                    if year_match:
                        year = int(year_match.group(1))

                elif "Tracks:" in text:
                    tracks_match = re.search(r"Tracks:\s*(\d+)/(\d+)", text)
                    if tracks_match:
                        tracks_owned = int(tracks_match.group(1))
                        tracks_total = int(tracks_match.group(2))

                elif "Size, Mb:" in text:
                    size_match = re.search(r"Size, Mb:\s*([\d.]+)", text)
                    if size_match:
                        size_mb = float(size_match.group(1))

                elif "Duration:" in text:
                    duration_match = re.search(r"Duration:\s*([\d:]+)", text)
                    if duration_match:
                        duration = duration_match.group(1)

                # Check for download link - it's in li.ico-zip with title attr
                if "ico-zip" in li.get("class", []):
                    zip_link = li.find("a", title="Download in Zip")
                    if zip_link and zip_link.get("href"):
                        download_url = zip_link["href"]

        return Album(
            artist=artist,
            name=album_name,
            year=year,
            tracks_owned=tracks_owned,
            tracks_total=tracks_total,
            size_mb=size_mb,
            duration=duration,
            download_url=download_url,
        )

    except Exception as e:
        print(f"[scraper] Error parsing album: {e}")
        return None


def fetch_downloads_page(page: Page, page_num: int = 0) -> list[Album]:
    """
    Fetch a single page of downloads.

    Args:
        page: Playwright page instance
        page_num: Page number (0 for full list, 1+ for paginated)

    Returns:
        List of Album objects
    """
    url = f"{BASE_URL}/downloads?p={page_num}"
    print(f"[scraper] Navigating to {url}...")
    page.goto(url, wait_until="domcontentloaded")
    print(f"[scraper] Page loaded, current URL: {page.url}")

    # Check if we're on the auth page (session expired)
    if "/auth" in page.url:
        raise SessionExpiredError("Session expired, please login again")

    print("[scraper] Waiting for album content to load...")
    page.wait_for_selector("h3.s-title", timeout=30000)

    # Get all HTML at once - single browser call
    print("[scraper] Extracting page HTML...")
    html = page.content()

    # Parse with BeautifulSoup - fast local processing
    print("[scraper] Parsing with BeautifulSoup...")
    soup = BeautifulSoup(html, "html.parser")

    albums = []

    # Find all album cards by their class
    album_cards = soup.find_all("div", class_="ex-card-col")
    print(f"[scraper] Found {len(album_cards)} album cards")

    for i, card in enumerate(album_cards):
        album = parse_album_from_card(card)
        if album:
            albums.append(album)
            if (i + 1) % 25 == 0:
                print(f"[scraper] Parsed {len(albums)} albums...")

    print(f"[scraper] Done! Parsed {len(albums)} albums total")
    return albums


def fetch_all_downloads(session: Session, progress_callback=None) -> list[Album]:
    """
    Fetch all downloads using the full list endpoint.

    Args:
        session: Authenticated session
        progress_callback: Optional callback(message) for progress updates

    Returns:
        List of all Album objects
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = create_authenticated_context(browser, session)
        page = context.new_page()

        if progress_callback:
            progress_callback("Fetching downloads list...")

        # Use p=0 to get all downloads at once
        albums = fetch_downloads_page(page, page_num=0)

        if progress_callback:
            progress_callback(f"Found {len(albums)} albums")

        browser.close()
        return albums


def get_downloadable_albums(albums: list[Album]) -> list[Album]:
    """
    Filter albums to only those that can be downloaded (complete purchases with ZIP).

    Returns albums where:
    - All tracks are owned (tracks_owned == tracks_total)
    - Download URL is available
    """
    return [
        album
        for album in albums
        if album.is_complete and album.download_url is not None
    ]


def filter_by_artist(albums: list[Album], artist_name: str) -> list[Album]:
    """Filter albums by artist name (case-insensitive partial match)."""
    artist_lower = artist_name.lower()
    return [album for album in albums if artist_lower in album.artist.lower()]


class SessionExpiredError(Exception):
    """Raised when the session has expired."""

    pass
