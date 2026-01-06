"""CLI interface for MP3Million downloader."""

from pathlib import Path

import click
from rich.console import Console
from rich.progress import (
    Progress,
    SpinnerColumn,
    TextColumn,
    BarColumn,
    DownloadColumn,
    TransferSpeedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from . import __version__
from .auth import (
    load_session,
    login_interactive,
    clear_session,
    validate_session,
)
from .downloader import download_albums
from .models import Album, DownloadProgress, DownloadStatus
from .organizer import organize_album, organize_existing_zips
from .scraper import (
    fetch_all_downloads,
    get_downloadable_albums,
    filter_by_artist,
    SessionExpiredError,
)

console = Console()


def get_valid_session():
    """Get a valid session or prompt for login."""
    session = load_session()

    if session is None:
        console.print("[yellow]No saved session found. Please login first.[/yellow]")
        console.print("Run: [bold]mp3millions login[/bold]")
        raise click.Abort()

    if not validate_session(session):
        console.print("[yellow]Session expired. Please login again.[/yellow]")
        console.print("Run: [bold]mp3millions login[/bold]")
        raise click.Abort()

    return session


@click.group()
@click.version_option(version=__version__)
def main():
    """MP3Million Music Downloader - Download and organize your music."""
    pass


@main.command()
def login():
    """Login to MP3Million (opens browser for manual authentication)."""
    console.print("[bold]MP3Million Login[/bold]")
    console.print("A browser window will open for you to login manually.")
    console.print("[dim]This is required because of the math captcha.[/dim]\n")

    try:
        session = login_interactive()
        console.print(f"\n[green]Successfully logged in![/green]")
        if session.user_email:
            console.print(f"Email: {session.user_email}")
        if session.balance:
            console.print(f"Balance: {session.balance}")
        console.print("\n[dim]Session saved. You can now use other commands.[/dim]")
    except Exception as e:
        console.print(f"[red]Login failed: {e}[/red]")
        raise click.Abort()


@main.command()
def logout():
    """Clear saved session."""
    clear_session()
    console.print("[green]Session cleared.[/green]")


@main.command()
def status():
    """Check login status and account info."""
    session = load_session()

    if session is None:
        console.print("[yellow]Not logged in.[/yellow]")
        return

    console.print("[bold]Checking session...[/bold]")

    if validate_session(session):
        console.print("[green]Session is valid.[/green]")
        if session.user_email:
            console.print(f"Email: {session.user_email}")
        if session.balance:
            console.print(f"Balance: {session.balance}")
    else:
        console.print("[yellow]Session expired. Please login again.[/yellow]")


@main.command("list")
@click.option("--all", "show_all", is_flag=True, help="Show all albums including partial purchases")
@click.option("--artist", "artist_filter", help="Filter by artist name")
def list_downloads(show_all: bool, artist_filter: str | None):
    """List available downloads."""
    session = get_valid_session()

    with console.status("[bold]Fetching downloads list...[/bold]"):
        try:
            albums = fetch_all_downloads(session)
        except SessionExpiredError:
            console.print("[red]Session expired. Please login again.[/red]")
            raise click.Abort()

    # Filter if needed
    if artist_filter:
        albums = filter_by_artist(albums, artist_filter)

    if not show_all:
        albums = get_downloadable_albums(albums)

    if not albums:
        console.print("[yellow]No albums found matching criteria.[/yellow]")
        return

    # Create table
    table = Table(title=f"Downloads ({len(albums)} albums)")
    table.add_column("Artist", style="cyan")
    table.add_column("Album", style="white")
    table.add_column("Year", style="dim")
    table.add_column("Tracks", style="green")
    table.add_column("Size", style="blue")
    table.add_column("Download", style="yellow")

    for album in albums:
        tracks_str = f"{album.tracks_owned}/{album.tracks_total}"
        if album.tracks_owned < album.tracks_total:
            tracks_str = f"[red]{tracks_str}[/red]"

        download_status = "[green]Yes[/green]" if album.download_url else "[red]No[/red]"

        table.add_row(
            album.artist,
            album.name,
            str(album.year),
            tracks_str,
            f"{album.size_mb:.1f} MB",
            download_status,
        )

    console.print(table)

    # Summary
    downloadable = get_downloadable_albums(albums)
    total_size = sum(a.size_mb for a in downloadable)
    console.print(f"\n[bold]Downloadable:[/bold] {len(downloadable)} albums, {total_size:.1f} MB total")


@main.command()
@click.option("-o", "--output-dir", type=click.Path(), default="./music", help="Output directory")
@click.option("--artist", "artist_filter", help="Filter by artist name")
@click.option("--skip-existing", is_flag=True, default=True, help="Skip already downloaded albums")
@click.option("-c", "--concurrent", default=3, help="Number of concurrent downloads")
@click.option("--dry-run", is_flag=True, help="Show what would be downloaded without downloading")
@click.option("--zip-only", is_flag=True, help="Download ZIPs only, don't organize")
def download(
    output_dir: str,
    artist_filter: str | None,
    skip_existing: bool,
    concurrent: int,
    dry_run: bool,
    zip_only: bool,
):
    """Download and organize music from MP3Million."""
    session = get_valid_session()
    output_path = Path(output_dir).resolve()
    zip_dir = output_path / ".zips"  # Hidden folder for ZIP files

    # Fetch album list
    with console.status("[bold]Fetching downloads list...[/bold]"):
        try:
            albums = fetch_all_downloads(session)
        except SessionExpiredError:
            console.print("[red]Session expired. Please login again.[/red]")
            raise click.Abort()

    # Filter
    if artist_filter:
        albums = filter_by_artist(albums, artist_filter)

    albums = get_downloadable_albums(albums)

    if not albums:
        console.print("[yellow]No downloadable albums found.[/yellow]")
        return

    # Check what needs downloading
    to_download = []
    for album in albums:
        zip_path = zip_dir / f"{album.safe_filename}.zip"
        album_path = output_path / album.artist / str(album.year) / album.name

        if skip_existing and (zip_path.exists() or album_path.exists()):
            continue
        to_download.append(album)

    console.print(f"\n[bold]Found {len(albums)} downloadable albums[/bold]")
    console.print(f"[dim]To download: {len(to_download)} albums[/dim]")

    if not to_download:
        console.print("[green]All albums already downloaded![/green]")
        return

    total_size = sum(a.size_mb for a in to_download)
    console.print(f"[dim]Total size: {total_size:.1f} MB[/dim]\n")

    if dry_run:
        console.print("[bold]Dry run - would download:[/bold]")
        for album in to_download:
            console.print(f"  - {album.display_name} ({album.size_mb:.1f} MB)")
        return

    # Download phase
    console.print("[bold]Downloading...[/bold]\n")

    completed = 0
    failed = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        # Track overall progress
        overall_task = progress.add_task(
            f"[cyan]Overall (0/{len(to_download)})",
            total=len(to_download),
        )

        # Track per-album progress
        album_tasks = {}

        def progress_callback(album: Album, dp: DownloadProgress):
            nonlocal completed

            if album not in album_tasks:
                album_tasks[album] = progress.add_task(
                    f"[dim]{album.artist} - {album.name[:30]}...[/dim]",
                    total=dp.bytes_total or 100,
                )

            task_id = album_tasks[album]

            if dp.status == DownloadStatus.DOWNLOADING:
                progress.update(task_id, completed=dp.bytes_downloaded)
            elif dp.status == DownloadStatus.COMPLETE:
                progress.update(task_id, completed=dp.bytes_total, visible=False)
                completed += 1
                progress.update(overall_task, completed=completed, description=f"[cyan]Overall ({completed}/{len(to_download)})")
            elif dp.status == DownloadStatus.ERROR:
                progress.update(task_id, visible=False)
                failed.append((album, dp.error_message))
            elif dp.status == DownloadStatus.SKIPPED:
                progress.update(task_id, visible=False)
                completed += 1
                progress.update(overall_task, completed=completed)

        results = download_albums(
            to_download,
            session,
            zip_dir,
            concurrent=concurrent,
            skip_existing=skip_existing,
            progress_callback=progress_callback,
        )

    # Report results
    console.print()
    success_count = sum(1 for r in results if r.status == DownloadStatus.COMPLETE)
    skip_count = sum(1 for r in results if r.status == DownloadStatus.SKIPPED)

    console.print(f"[green]Downloaded: {success_count}[/green]")
    if skip_count:
        console.print(f"[dim]Skipped: {skip_count}[/dim]")
    if failed:
        console.print(f"[red]Failed: {len(failed)}[/red]")
        for album, error in failed:
            console.print(f"  [red]- {album.display_name}: {error}[/red]")

    if zip_only:
        console.print(f"\n[dim]ZIPs saved to: {zip_dir}[/dim]")
        return

    # Organize phase
    console.print("\n[bold]Organizing music...[/bold]\n")

    successful_downloads = [r.album for r in results if r.status == DownloadStatus.COMPLETE]

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Organizing...", total=len(successful_downloads))

        for album in successful_downloads:
            zip_path = zip_dir / f"{album.safe_filename}.zip"
            if zip_path.exists():
                try:
                    progress.update(task, description=f"[cyan]{album.name[:40]}...")
                    organize_album(zip_path, album, output_path)
                    # Delete ZIP after successful organization
                    zip_path.unlink()
                except Exception as e:
                    console.print(f"[red]Failed to organize {album.name}: {e}[/red]")
            progress.advance(task)

    console.print(f"\n[green]Music organized to: {output_path}[/green]")


@main.command()
@click.argument("source_dir", type=click.Path(exists=True))
@click.option("-o", "--output-dir", type=click.Path(), default="./music", help="Output directory")
@click.option("--delete-zips", is_flag=True, help="Delete ZIP files after organizing")
def organize(source_dir: str, output_dir: str, delete_zips: bool):
    """Organize existing ZIP files into Artist/Year/Album structure."""
    source_path = Path(source_dir).resolve()
    output_path = Path(output_dir).resolve()

    zip_files = list(source_path.glob("*.zip"))

    if not zip_files:
        console.print(f"[yellow]No ZIP files found in {source_path}[/yellow]")
        return

    console.print(f"[bold]Found {len(zip_files)} ZIP files[/bold]\n")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Organizing...", total=len(zip_files))

        def progress_callback(filename: str, msg: str):
            progress.update(task, description=f"[cyan]{filename[:40]}...")

        results = organize_existing_zips(
            source_path,
            output_path,
            delete_zips=delete_zips,
            progress_callback=progress_callback,
        )

        progress.update(task, completed=len(zip_files))

    # Report results
    success = sum(1 for v in results.values() if isinstance(v, Path))
    failed = sum(1 for v in results.values() if isinstance(v, Exception))

    console.print(f"\n[green]Organized: {success}[/green]")
    if failed:
        console.print(f"[red]Failed: {failed}[/red]")
        for filename, error in results.items():
            if isinstance(error, Exception):
                console.print(f"  [red]- {filename}: {error}[/red]")

    console.print(f"\n[dim]Output: {output_path}[/dim]")


if __name__ == "__main__":
    main()
