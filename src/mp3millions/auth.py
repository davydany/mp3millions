"""Authentication handling for MP3Million."""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright, Browser, BrowserContext

from .models import Session

CONFIG_DIR = Path.home() / ".mp3millions"
SESSION_FILE = CONFIG_DIR / "session.json"
BASE_URL = "https://www.mp3million.com"


def ensure_config_dir() -> None:
    """Create config directory if it doesn't exist."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def save_session(session: Session) -> None:
    """Save session to disk."""
    ensure_config_dir()
    with open(SESSION_FILE, "w") as f:
        json.dump(
            {
                "cookies": session.cookies,
                "user_email": session.user_email,
                "balance": session.balance,
            },
            f,
            indent=2,
        )


def load_session() -> Session | None:
    """Load session from disk."""
    if not SESSION_FILE.exists():
        return None
    try:
        with open(SESSION_FILE) as f:
            data = json.load(f)
            return Session(
                cookies=data.get("cookies", []),
                user_email=data.get("user_email"),
                balance=data.get("balance"),
            )
    except (json.JSONDecodeError, KeyError):
        return None


def clear_session() -> None:
    """Remove saved session."""
    if SESSION_FILE.exists():
        SESSION_FILE.unlink()


def login_interactive() -> Session:
    """
    Open browser for interactive login.

    User must manually:
    1. Enter email
    2. Enter password
    3. Solve captcha (math question)
    4. Click login

    Returns session with cookies after successful login.
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        # Navigate to auth page
        page.goto(f"{BASE_URL}/auth")

        print("\n" + "=" * 60)
        print("Please login in the browser window:")
        print("1. Enter your email")
        print("2. Enter your password")
        print("3. Solve the math captcha")
        print("4. Click 'Login'")
        print("=" * 60 + "\n")

        # Wait for successful login (redirect away from /auth)
        # or user info to appear
        page.wait_for_function(
            """() => {
                // Check if we're logged in by looking for user email display
                const welcome = document.body.innerText;
                return welcome.includes('Welcome,') && !window.location.pathname.includes('/auth');
            }""",
            timeout=300000,  # 5 minute timeout for manual login
        )

        # Extract user info
        user_email = None
        balance = None
        try:
            welcome_text = page.locator("dt").first.inner_text()
            if "Welcome," in welcome_text:
                user_email = welcome_text.replace("Welcome,", "").strip().rstrip("x").strip()
            balance_elem = page.locator("p:has-text('Balance:') strong").first
            balance = balance_elem.inner_text()
        except Exception:
            pass

        # Get cookies
        cookies = context.cookies()

        browser.close()

        session = Session(
            cookies=cookies,
            user_email=user_email,
            balance=balance,
        )

        # Save session
        save_session(session)

        return session


def create_authenticated_context(browser: Browser, session: Session) -> BrowserContext:
    """Create a browser context with session cookies."""
    context = browser.new_context()
    context.add_cookies(session.cookies)
    return context


def validate_session(session: Session) -> bool:
    """
    Check if session is still valid by making a request.

    Returns True if session is valid, False otherwise.
    """
    if not session.is_valid:
        return False

    with sync_playwright() as p:
        print("[auth] Launching browser to validate session...")
        browser = p.chromium.launch(headless=False)
        context = create_authenticated_context(browser, session)
        page = context.new_page()

        try:
            print(f"[auth] Navigating to {BASE_URL}/downloads...")
            page.goto(f"{BASE_URL}/downloads", wait_until="domcontentloaded")
            print(f"[auth] Page loaded, current URL: {page.url}")
            # Check if we're redirected to auth page
            is_valid = "/auth" not in page.url
            print(f"[auth] Session valid: {is_valid}")
            browser.close()
            return is_valid
        except Exception as e:
            print(f"[auth] Error validating session: {e}")
            browser.close()
            return False
