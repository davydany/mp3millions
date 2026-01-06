"""Data models for MP3Million downloader."""

from dataclasses import dataclass, field
from enum import Enum


class DownloadStatus(Enum):
    """Status of a download operation."""

    PENDING = "pending"
    DOWNLOADING = "downloading"
    EXTRACTING = "extracting"
    ORGANIZING = "organizing"
    COMPLETE = "complete"
    ERROR = "error"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class Album:
    """Represents an album available for download."""

    artist: str
    name: str
    year: int
    tracks_owned: int
    tracks_total: int
    size_mb: float
    duration: str
    download_url: str | None = None  # None if partial purchase

    @property
    def is_complete(self) -> bool:
        """Check if all tracks are owned."""
        return self.tracks_owned == self.tracks_total

    @property
    def display_name(self) -> str:
        """Return a formatted display name."""
        return f"{self.artist} - {self.name} ({self.year})"

    @property
    def safe_filename(self) -> str:
        """Return a filesystem-safe filename."""
        # Replace problematic characters
        name = f"{self.artist} - {self.name}"
        for char in ['/', '\\', ':', '*', '?', '"', '<', '>', '|']:
            name = name.replace(char, '_')
        return name


@dataclass
class DownloadProgress:
    """Tracks progress of a download operation."""

    album: Album
    bytes_downloaded: int = 0
    bytes_total: int = 0
    status: DownloadStatus = DownloadStatus.PENDING
    error_message: str | None = None

    @property
    def progress_percent(self) -> float:
        """Return download progress as percentage."""
        if self.bytes_total == 0:
            return 0.0
        return (self.bytes_downloaded / self.bytes_total) * 100


@dataclass
class Session:
    """Represents an authenticated session."""

    cookies: list[dict] = field(default_factory=list)
    user_email: str | None = None
    balance: str | None = None

    @property
    def is_valid(self) -> bool:
        """Check if session has cookies."""
        return len(self.cookies) > 0
