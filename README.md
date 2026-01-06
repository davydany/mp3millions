# MP3Million Music Downloader

CLI tool to download and organize your purchased music from MP3Million.com.

## Installation

```bash
uv sync
uv run playwright install chromium
```

## Usage

### Login
```bash
uv run mp3millions login
```
Opens a browser for manual login (handles captcha). Session is saved for future use.

### List Downloads
```bash
uv run mp3millions list              # Show downloadable albums
uv run mp3millions list --all        # Include partial purchases
uv run mp3millions list --artist "Disturbed"
```

### Download Music
```bash
uv run mp3millions download                    # Download all to ./music
uv run mp3millions download -o ~/Music         # Custom output directory
uv run mp3millions download --artist "Disturbed"
uv run mp3millions download --dry-run          # Preview without downloading
```

### Organize Existing ZIPs
```bash
uv run mp3millions organize ./downloads -o ./music
```

## Output Structure
```
music/
  Artist Name/
    Year/
      Album Name/
        01 - Track Title.mp3
        02 - Track Title.mp3
        ...
```

## Commands

| Command | Description |
|---------|-------------|
| `login` | Login to MP3Million (opens browser) |
| `logout` | Clear saved session |
| `status` | Check login status |
| `list` | List available downloads |
| `download` | Download and organize music |
| `organize` | Organize existing ZIP files |
