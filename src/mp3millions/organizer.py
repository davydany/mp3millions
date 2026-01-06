"""File organization for downloaded music."""

import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Callable

from mutagen.easyid3 import EasyID3
from mutagen.mp3 import MP3

from .models import Album


def sanitize_filename(name: str) -> str:
    """Remove or replace characters that are problematic in filenames."""
    # Replace problematic characters
    for char in ['/', '\\', ':', '*', '?', '"', '<', '>', '|']:
        name = name.replace(char, '_')
    # Remove leading/trailing whitespace and dots
    name = name.strip().strip('.')
    return name


def get_track_info(mp3_path: Path) -> dict:
    """
    Extract track information from MP3 ID3 tags.

    Returns dict with: title, track_number, artist, album, year
    """
    info = {
        "title": mp3_path.stem,  # Default to filename without extension
        "track_number": None,
        "artist": None,
        "album": None,
        "year": None,
    }

    try:
        audio = MP3(mp3_path, ID3=EasyID3)

        if "title" in audio:
            info["title"] = audio["title"][0]

        if "tracknumber" in audio:
            track_str = audio["tracknumber"][0]
            # Handle formats like "1", "01", "1/12", "01/12"
            if "/" in track_str:
                track_str = track_str.split("/")[0]
            try:
                info["track_number"] = int(track_str)
            except ValueError:
                pass

        if "artist" in audio:
            info["artist"] = audio["artist"][0]

        if "album" in audio:
            info["album"] = audio["album"][0]

        if "date" in audio:
            year_str = audio["date"][0]
            # Extract just the year
            match = re.match(r"(\d{4})", year_str)
            if match:
                info["year"] = int(match.group(1))

    except Exception:
        # If we can't read tags, try to parse track number from filename
        # Common patterns: "01 - Title.mp3", "01. Title.mp3", "01_Title.mp3"
        filename = mp3_path.stem
        match = re.match(r"^(\d+)[\s._-]+(.+)$", filename)
        if match:
            try:
                info["track_number"] = int(match.group(1))
                info["title"] = match.group(2).strip()
            except ValueError:
                pass

    return info


def format_track_filename(track_number: int | None, title: str) -> str:
    """Format a track filename with proper numbering."""
    safe_title = sanitize_filename(title)
    if track_number is not None:
        return f"{track_number:02d} - {safe_title}.mp3"
    return f"{safe_title}.mp3"


def organize_album(
    zip_path: Path,
    album: Album,
    output_dir: Path,
    progress_callback: Callable[[str], None] | None = None,
) -> Path:
    """
    Extract and organize a single album.

    Creates structure: output_dir/Artist/Year/Album/tracks

    Args:
        zip_path: Path to the ZIP file
        album: Album metadata
        output_dir: Base output directory
        progress_callback: Optional callback for status updates

    Returns:
        Path to the organized album directory
    """
    # Create target directory structure
    artist_dir = sanitize_filename(album.artist)
    year_dir = str(album.year) if album.year else "Unknown Year"
    album_dir = sanitize_filename(album.name)

    target_dir = output_dir / artist_dir / year_dir / album_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    if progress_callback:
        progress_callback(f"Extracting {album.display_name}...")

    # Extract to temp directory first
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)

        # Extract ZIP
        try:
            with zipfile.ZipFile(zip_path, 'r') as zf:
                zf.extractall(temp_path)
        except zipfile.BadZipFile:
            raise ValueError(f"Invalid ZIP file: {zip_path}")

        # Find all MP3 files
        mp3_files = list(temp_path.rglob("*.mp3"))

        if progress_callback:
            progress_callback(f"Organizing {len(mp3_files)} tracks...")

        # Process each MP3
        for mp3_path in mp3_files:
            track_info = get_track_info(mp3_path)

            # Generate target filename
            target_filename = format_track_filename(
                track_info["track_number"],
                track_info["title"],
            )
            target_path = target_dir / target_filename

            # Handle duplicates
            if target_path.exists():
                # Add a suffix to avoid overwriting
                base = target_path.stem
                suffix = 1
                while target_path.exists():
                    target_path = target_dir / f"{base} ({suffix}).mp3"
                    suffix += 1

            # Move file
            shutil.move(str(mp3_path), str(target_path))

    return target_dir


def organize_all_albums(
    zip_dir: Path,
    albums: list[Album],
    output_dir: Path,
    delete_zips: bool = False,
    progress_callback: Callable[[Album, str], None] | None = None,
) -> dict[Album, Path | Exception]:
    """
    Organize all downloaded albums.

    Args:
        zip_dir: Directory containing ZIP files
        albums: List of albums to organize
        output_dir: Base output directory for organized music
        delete_zips: Whether to delete ZIP files after successful organization
        progress_callback: Optional callback(album, message) for updates

    Returns:
        Dict mapping Album to either target Path or Exception if failed
    """
    results = {}

    for album in albums:
        zip_path = zip_dir / f"{album.safe_filename}.zip"

        if not zip_path.exists():
            results[album] = FileNotFoundError(f"ZIP not found: {zip_path}")
            continue

        try:
            def inner_callback(msg: str):
                if progress_callback:
                    progress_callback(album, msg)

            target_dir = organize_album(zip_path, album, output_dir, inner_callback)
            results[album] = target_dir

            if delete_zips:
                zip_path.unlink()
                if progress_callback:
                    progress_callback(album, "Deleted ZIP file")

        except Exception as e:
            results[album] = e
            if progress_callback:
                progress_callback(album, f"Error: {e}")

    return results


def organize_existing_zips(
    source_dir: Path,
    output_dir: Path,
    delete_zips: bool = False,
    progress_callback: Callable[[str, str], None] | None = None,
) -> dict[str, Path | Exception]:
    """
    Organize ZIP files without album metadata.

    Parses artist/album info from ZIP filename pattern: "Artist - Album.zip"

    Args:
        source_dir: Directory containing ZIP files
        output_dir: Base output directory for organized music
        delete_zips: Whether to delete ZIP files after successful organization
        progress_callback: Optional callback(filename, message) for updates

    Returns:
        Dict mapping filename to either target Path or Exception
    """
    results = {}

    zip_files = list(source_dir.glob("*.zip"))

    for zip_path in zip_files:
        filename = zip_path.stem

        # Try to parse "Artist - Album" pattern
        if " - " in filename:
            parts = filename.split(" - ", 1)
            artist = parts[0].strip()
            album_name = parts[1].strip()
        else:
            artist = "Unknown Artist"
            album_name = filename

        # Create a temporary Album object
        # Year will be extracted from ID3 tags if possible
        temp_album = Album(
            artist=artist,
            name=album_name,
            year=0,  # Will try to extract from first MP3
            tracks_owned=0,
            tracks_total=0,
            size_mb=0,
            duration="",
        )

        try:
            def inner_callback(msg: str):
                if progress_callback:
                    progress_callback(filename, msg)

            # Extract to temp to check year from ID3
            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir)

                with zipfile.ZipFile(zip_path, 'r') as zf:
                    zf.extractall(temp_path)

                mp3_files = list(temp_path.rglob("*.mp3"))
                if mp3_files:
                    track_info = get_track_info(mp3_files[0])
                    if track_info["year"]:
                        temp_album.year = track_info["year"]
                    if track_info["artist"]:
                        temp_album.artist = track_info["artist"]
                    if track_info["album"]:
                        temp_album.name = track_info["album"]

            target_dir = organize_album(zip_path, temp_album, output_dir, inner_callback)
            results[filename] = target_dir

            if delete_zips:
                zip_path.unlink()

        except Exception as e:
            results[filename] = e
            if progress_callback:
                progress_callback(filename, f"Error: {e}")

    return results
