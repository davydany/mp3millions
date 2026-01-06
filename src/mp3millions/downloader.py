"""Download handler for MP3Million ZIP files."""

import tempfile
from pathlib import Path
from typing import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx

from .models import Album, DownloadProgress, DownloadStatus, Session


def get_cookies_dict(session: Session) -> dict[str, str]:
    """Convert session cookies to dict format for httpx."""
    return {cookie["name"]: cookie["value"] for cookie in session.cookies}


def download_album(
    album: Album,
    session: Session,
    output_dir: Path,
    progress_callback: Callable[[DownloadProgress], None] | None = None,
) -> DownloadProgress:
    """
    Download a single album ZIP file.

    Args:
        album: Album to download
        session: Authenticated session
        output_dir: Directory to save the ZIP file
        progress_callback: Optional callback for progress updates

    Returns:
        DownloadProgress with final status
    """
    progress = DownloadProgress(album=album)

    if not album.download_url:
        progress.status = DownloadStatus.ERROR
        progress.error_message = "No download URL available"
        if progress_callback:
            progress_callback(progress)
        return progress

    # Create output filename
    output_file = output_dir / f"{album.safe_filename}.zip"

    # Check if already exists
    if output_file.exists():
        progress.status = DownloadStatus.SKIPPED
        if progress_callback:
            progress_callback(progress)
        return progress

    # Ensure output directory exists
    output_dir.mkdir(parents=True, exist_ok=True)

    # Download with progress tracking
    progress.status = DownloadStatus.DOWNLOADING
    if progress_callback:
        progress_callback(progress)

    cookies = get_cookies_dict(session)

    try:
        with httpx.Client(cookies=cookies, follow_redirects=True, timeout=300.0) as client:
            with client.stream("GET", album.download_url) as response:
                response.raise_for_status()

                # Get total size from headers
                total_size = int(response.headers.get("content-length", 0))
                progress.bytes_total = total_size

                # Download to temp file first, then move
                temp_file = output_file.with_suffix(".zip.tmp")

                with open(temp_file, "wb") as f:
                    for chunk in response.iter_bytes(chunk_size=8192):
                        f.write(chunk)
                        progress.bytes_downloaded += len(chunk)
                        if progress_callback:
                            progress_callback(progress)

                # Move temp file to final location
                temp_file.rename(output_file)

        progress.status = DownloadStatus.COMPLETE
        if progress_callback:
            progress_callback(progress)

    except httpx.HTTPStatusError as e:
        progress.status = DownloadStatus.ERROR
        progress.error_message = f"HTTP error: {e.response.status_code}"
        if progress_callback:
            progress_callback(progress)
        # Clean up partial download
        temp_file = output_file.with_suffix(".zip.tmp")
        if temp_file.exists():
            temp_file.unlink()

    except Exception as e:
        progress.status = DownloadStatus.ERROR
        progress.error_message = str(e)
        if progress_callback:
            progress_callback(progress)
        # Clean up partial download
        temp_file = output_file.with_suffix(".zip.tmp")
        if temp_file.exists():
            temp_file.unlink()

    return progress


def download_albums(
    albums: list[Album],
    session: Session,
    output_dir: Path,
    concurrent: int = 3,
    skip_existing: bool = True,
    progress_callback: Callable[[Album, DownloadProgress], None] | None = None,
) -> list[DownloadProgress]:
    """
    Download multiple albums concurrently.

    Args:
        albums: List of albums to download
        session: Authenticated session
        output_dir: Directory to save ZIP files
        concurrent: Number of concurrent downloads
        skip_existing: Skip albums where ZIP already exists
        progress_callback: Optional callback(album, progress) for updates

    Returns:
        List of DownloadProgress for each album
    """
    results = []

    # Filter out albums without download URLs
    downloadable = [a for a in albums if a.download_url is not None]

    if skip_existing:
        # Filter out already downloaded
        to_download = []
        for album in downloadable:
            output_file = output_dir / f"{album.safe_filename}.zip"
            if output_file.exists():
                # Mark as skipped
                progress = DownloadProgress(album=album, status=DownloadStatus.SKIPPED)
                results.append(progress)
                if progress_callback:
                    progress_callback(album, progress)
            else:
                to_download.append(album)
        downloadable = to_download

    def download_with_callback(album: Album) -> DownloadProgress:
        def inner_callback(progress: DownloadProgress):
            if progress_callback:
                progress_callback(album, progress)

        return download_album(album, session, output_dir, inner_callback)

    # Download concurrently
    with ThreadPoolExecutor(max_workers=concurrent) as executor:
        future_to_album = {
            executor.submit(download_with_callback, album): album
            for album in downloadable
        }

        for future in as_completed(future_to_album):
            album = future_to_album[future]
            try:
                progress = future.result()
                results.append(progress)
            except Exception as e:
                progress = DownloadProgress(
                    album=album,
                    status=DownloadStatus.ERROR,
                    error_message=str(e),
                )
                results.append(progress)
                if progress_callback:
                    progress_callback(album, progress)

    return results
