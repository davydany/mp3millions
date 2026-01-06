# MP3Million Music Downloader - Specification

## Overview
A CLI tool to download purchased music from MP3Million.com and organize it into a structured folder hierarchy.

## Target Structure
```
output/
  Artist Name/
    Year/
      Album Name/
        01 - Song Title.mp3
        02 - Song Title.mp3
        ...
```

## Site Analysis (Discovered via Playwright)

### Authentication
- Login URL: `https://www.mp3million.com/auth`
- Required fields: Email, Password, Security Question (math captcha)
- Session maintained via cookies

### Downloads Page
- URL: `https://www.mp3million.com/downloads`
- Pagination: `?p=0` for full list, `?p=1`, `?p=2`, etc.
- 30 albums per page by default

### Album Data Structure
Each album entry contains:
- **Artist**: From heading (e.g., "VA \\ Album Name" → Artist = "VA")
- **Album Name**: Link text
- **Year**: In metadata list
- **Tracks**: Format "owned/total" (e.g., "33/33")
- **Size (MB)**: In metadata
- **Duration**: In metadata
- **Download URL**: Direct ZIP link (only for complete albums)

### Download URL Pattern
```
https://zp.mp3million.com/{album_id}/{hash_token}/{URL_encoded_filename}.zip
```

Example:
```
https://zp.mp3million.com/1012024/382f65070bfa56e1afe16822d4540577t8ex22/VA%20-%20Clubland%20X-Treme%20Hardcore%209%20%28Mixed%20By%20Hixxy%20%26%20Gammer%29%20CD3.zip
```

### Important Notes
- Albums with partial purchases (e.g., "2/18 tracks") do NOT have a ZIP download option
- Must be authenticated to access download links
- Download links contain session-specific tokens

## CLI Design

### Commands

```bash
# Login and save session
mp3millions login --email <email>

# List available downloads
mp3millions list [--page N] [--all]

# Download all music
mp3millions download [--output-dir ./music] [--skip-existing]

# Download specific artist
mp3millions download --artist "Disturbed" [--output-dir ./music]

# Organize existing downloads
mp3millions organize <source-dir> [--output-dir ./music]
```

### Options
- `--output-dir` / `-o`: Output directory (default: `./music`)
- `--skip-existing`: Skip albums that already exist
- `--verbose` / `-v`: Verbose output
- `--dry-run`: Show what would be downloaded without downloading
- `--artist`: Filter by artist name
- `--concurrent` / `-c`: Number of concurrent downloads (default: 3)

## Architecture

### Modules

1. **auth.py** - Authentication handling
   - Login with Playwright
   - Save/load session cookies
   - Validate session

2. **scraper.py** - Data extraction
   - Fetch downloads page
   - Parse album data
   - Handle pagination

3. **downloader.py** - File downloads
   - Download ZIP files with progress
   - Resume interrupted downloads
   - Concurrent download support

4. **organizer.py** - File organization
   - Extract ZIP files
   - Rename/organize by Artist/Year/Album/Songs
   - Handle ID3 tags for additional metadata

5. **cli.py** - Click CLI interface
   - Command definitions
   - Progress display
   - Error handling

### Data Models

```python
@dataclass
class Album:
    artist: str
    name: str
    year: int
    tracks_owned: int
    tracks_total: int
    size_mb: float
    duration: str
    download_url: str | None  # None if partial purchase

@dataclass
class DownloadProgress:
    album: Album
    bytes_downloaded: int
    bytes_total: int
    status: str  # pending, downloading, extracting, organizing, complete, error
```

## Dependencies

- **click**: CLI framework
- **playwright**: Browser automation for auth and scraping
- **httpx**: HTTP client for downloads
- **rich**: Progress bars and console output
- **tqdm**: Download progress (alternative)
- **mutagen**: ID3 tag reading for song metadata

## Flow

1. **Login Flow**
   - User runs `mp3millions login`
   - Playwright opens browser for manual login (handles captcha)
   - Cookies saved to `~/.mp3millions/session.json`

2. **Download Flow**
   - Load saved session
   - Fetch full downloads list (`/downloads?p=0`)
   - Parse all album data
   - Filter complete albums (tracks_owned == tracks_total)
   - Download ZIPs concurrently
   - Extract and organize each album

3. **Organization Flow**
   - Extract ZIP to temp directory
   - Read ID3 tags from MP3 files (for track numbers, titles)
   - Create folder structure: `Artist/Year/Album/`
   - Move files with proper naming: `01 - Title.mp3`
   - Clean up temp files

## Error Handling

- Session expired → Prompt re-login
- Download failed → Retry with exponential backoff
- Partial download → Resume from last position
- Invalid ZIP → Log error, skip album
- Missing metadata → Use filename as fallback

## Configuration

Location: `~/.mp3millions/config.json`

```json
{
  "output_dir": "./music",
  "concurrent_downloads": 3,
  "skip_existing": true,
  "session_file": "~/.mp3millions/session.json"
}
```
