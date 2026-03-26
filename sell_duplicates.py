#!/usr/bin/env python3
"""
MLB The Show 26 - Auto Duplicate Seller

Automatically finds and sells duplicate items from your MLB The Show 26 inventory.

Usage:
    python sell_duplicates.py [--sell-mode market|quick] [--headless] [--dry-run] [--min-price N]

The script will:
1. Open a Chrome browser for you to log in via Xbox/PSN/Nintendo
2. Fetch your full inventory via the authenticated API
3. Identify all duplicate items (quantity > 1, sellable)
4. Sell the extra copies on the Community Market or via Quick Sell
"""

import argparse
import json
import sys
import time
from typing import Optional

import requests
import undetected_chromedriver as uc
from bs4 import BeautifulSoup
from selenium.common.exceptions import (
    NoSuchElementException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

# ---------- Configuration ----------

BASE_URL = "https://mlb26.theshow.com"
INVENTORY_API = f"{BASE_URL}/apis/inventory.json"
LISTING_API = f"{BASE_URL}/apis/listing.json"

# Item types to scan for duplicates
ITEM_TYPES = ["mlb_card", "stadium", "equipment", "sponsorship", "unlockable"]

# Rarity -> quick-sell value mapping (approximate, update as needed)
QUICK_SELL_VALUES = {
    "Common": 5,
    "Bronze": 25,
    "Silver": 100,
    "Gold": 1000,
    "Diamond": 5000,
    "Red Diamond": 10000,
}

# Delay between sell actions to avoid rate limiting (seconds)
SELL_DELAY = 2.0

# Maximum pages to fetch per item type
MAX_PAGES = 200


class MLBDuplicateSeller:
    """Automates selling duplicate items in MLB The Show 26."""

    def __init__(self, sell_mode: str = "market", headless: bool = False,
                 dry_run: bool = False, min_price: int = 0):
        """
        Initialize the duplicate seller.

        Args:
            sell_mode: "market" to sell on Community Market, "quick" for quick sell
            headless: Run browser in headless mode (requires pre-existing cookies)
            dry_run: If True, only show what would be sold without actually selling
            min_price: Skip market items whose best-buy price is below this threshold
        """
        self.sell_mode = sell_mode
        self.headless = headless
        self.dry_run = dry_run
        self.min_price = min_price
        self.driver: Optional[uc.Chrome] = None
        self.session_cookies: dict = {}
        self.csrf_token: Optional[str] = None
        self.stats = {"sold": 0, "failed": 0, "skipped": 0, "total_stubs": 0}

    def start_browser(self):
        """Launch Chrome browser with undetected-chromedriver."""
        print("[*] Starting browser...")
        options = uc.ChromeOptions()
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--disable-blink-features=AutomationControlled")

        if self.headless:
            options.add_argument("--headless=new")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")

        # Try to detect installed Chrome version and match the driver
        chrome_version = self._detect_chrome_version()
        try:
            if chrome_version:
                print(f"[*] Detected Chrome version: {chrome_version}")
                self.driver = uc.Chrome(options=options, version_main=chrome_version)
            else:
                self.driver = uc.Chrome(options=options)
        except Exception as e:
            err_msg = str(e)
            # Handle version mismatch by extracting browser version from error
            if "Current browser version is" in err_msg:
                import re
                match = re.search(r"Current browser version is (\d+)", err_msg)
                if match:
                    detected = int(match.group(1))
                    print(f"[*] Retrying with detected Chrome version: {detected}")
                    self.driver = uc.Chrome(options=options, version_main=detected)
                else:
                    raise
            else:
                raise

        print("[+] Browser started successfully.")

    @staticmethod
    def _detect_chrome_version() -> Optional[int]:
        """Try to detect the installed Chrome major version."""
        import subprocess
        import re
        # Common Chrome paths by OS
        commands = [
            # Windows
            r'reg query "HKEY_CURRENT_USER\Software\Google\Chrome\BLBeacon" /v version',
            # macOS
            r'/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --version',
            # Linux
            "google-chrome --version",
            "google-chrome-stable --version",
            "chromium-browser --version",
            "chromium --version",
        ]
        for cmd in commands:
            try:
                output = subprocess.check_output(cmd, shell=True, stderr=subprocess.DEVNULL, timeout=5)
                match = re.search(r"(\d+)\.\d+\.\d+", output.decode())
                if match:
                    return int(match.group(1))
            except Exception:
                continue
        return None

    def wait_for_login(self):
        """Navigate to the login page and wait for user to authenticate."""
        print("[*] Navigating to MLB The Show...")
        self.driver.get(f"{BASE_URL}/inventory")
        print()
        print("=" * 60)
        print("  Please log in with your Xbox account in the browser.")
        print("  The script will continue automatically after login.")
        print("=" * 60)
        print()

        # Wait up to 5 minutes for the user to log in
        # We detect login by checking if the inventory page loads successfully
        max_wait = 300  # 5 minutes
        poll_interval = 3
        elapsed = 0

        while elapsed < max_wait:
            time.sleep(poll_interval)
            elapsed += poll_interval

            current_url = self.driver.current_url
            page_source = self.driver.page_source

            # Check if we're on the inventory page (logged in)
            if "inventory" in current_url and "account.theshow.com" not in current_url:
                # Verify we're actually logged in by checking for inventory content
                if "Hi, Guest" not in page_source or "inventory" in page_source.lower():
                    # Try to check if the user is actually logged in
                    try:
                        # If we can find inventory items or the logged-in header, we're good
                        if "Hi, Guest" not in self.driver.find_element(By.CLASS_NAME, "global-header").text:
                            print("[+] Login detected! Continuing...")
                            break
                    except NoSuchElementException:
                        pass

            # Also check if redirected back to inventory after login
            if BASE_URL in current_url and "account.theshow.com" not in current_url:
                try:
                    WebDriverWait(self.driver, 5).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, "meta[name='csrf-token']"))
                    )
                    # Check we're not a guest
                    header_text = self.driver.find_element(By.CSS_SELECTOR, ".global-header").text
                    if "Guest" not in header_text:
                        print("[+] Login detected! Continuing...")
                        break
                except (TimeoutException, NoSuchElementException):
                    pass

            if elapsed % 30 == 0:
                print(f"[*] Still waiting for login... ({elapsed}s elapsed)")

        if elapsed >= max_wait:
            print("[!] Login timeout. Please try again.")
            return False

        # Extract session cookies from the browser
        self._extract_cookies()
        self._extract_csrf_token()
        return True

    def _extract_cookies(self):
        """Extract authentication cookies from the browser session."""
        cookies = self.driver.get_cookies()
        self.session_cookies = {}
        for cookie in cookies:
            self.session_cookies[cookie["name"]] = cookie["value"]
        print(f"[+] Extracted {len(self.session_cookies)} cookies from browser session.")

    def _extract_csrf_token(self):
        """Extract CSRF token from the current page."""
        try:
            meta = self.driver.find_element(By.CSS_SELECTOR, "meta[name='csrf-token']")
            self.csrf_token = meta.get_attribute("content")
            print(f"[+] CSRF token extracted.")
        except NoSuchElementException:
            print("[!] Could not find CSRF token. Sell orders may fail.")

    def _refresh_cookies(self):
        """
        Re-extract cookies and CSRF token from the live browser session.

        Called before every sell action so that long-running scans (20+ minutes
        on large inventories) never attempt a sell with stale/expired cookies.
        A silent 401 or server-side redirect caused by expired session cookies
        would look like a failed sell, so we proactively refresh here.
        """
        try:
            self._extract_cookies()
            self._extract_csrf_token()
        except Exception as e:
            print(f"[!] Warning: could not refresh cookies: {e}")

    def _get_browser_user_agent(self) -> str:
        """Return the live browser User-Agent so requests look identical to Chrome."""
        try:
            return self.driver.execute_script("return navigator.userAgent;")
        except Exception:
            return (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"
            )

    def _make_api_request(self, url: str, params: Optional[dict] = None,
                          retries: int = 3, backoff: float = 2.0) -> Optional[dict]:
        """
        Make an authenticated API request using browser cookies.

        Mirrors the exact headers a logged-in Chrome tab would send and retries
        on transient 5xx / 429 responses with exponential back-off.
        """
        headers = {
            "User-Agent": self._get_browser_user_agent(),
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{BASE_URL}/inventory",
            "Origin": BASE_URL,
            "Connection": "keep-alive",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }

        for attempt in range(1, retries + 1):
            try:
                response = requests.get(
                    url,
                    params=params,
                    cookies=self.session_cookies,
                    headers=headers,
                    timeout=20,
                )
                if response.status_code == 200:
                    return response.json()
                elif response.status_code in (429, 502, 503, 504):
                    wait = backoff * attempt
                    print(f"[!] HTTP {response.status_code} on attempt {attempt}/{retries} "
                          f"— retrying in {wait:.0f}s...")
                    time.sleep(wait)
                else:
                    print(f"[!] API request failed with status {response.status_code}: {url}")
                    return None
            except requests.RequestException as e:
                wait = backoff * attempt
                print(f"[!] API request error (attempt {attempt}/{retries}): {e}")
                if attempt < retries:
                    time.sleep(wait)

        return None

    def fetch_inventory(self, item_type: str = "mlb_card",
                        scan_progress_callback=None) -> list:
        """
        Fetch all inventory items of a given type.

        Tries the JSON API first (with retry/back-off).  Falls back to the
        browser's authenticated session when the API fails.  A single page
        failure no longer aborts the whole scan — it is skipped with a warning
        so other item types still get processed.

        Args:
            item_type: Type of items to fetch (mlb_card, stadium, equipment, etc.)
            scan_progress_callback: Optional callable(item_type, page, total_pages)
                invoked after each successful page fetch for progress reporting.

        Returns:
            List of inventory items
        """
        all_items = []
        page = 1
        consecutive_failures = 0
        MAX_CONSECUTIVE_FAILURES = 3

        while page <= MAX_PAGES:
            data = self._make_api_request(INVENTORY_API, {"type": item_type, "page": page})

            if data is None:
                print(f"[!] API request failed for {item_type} page {page}, trying browser...")
                data = self._fetch_inventory_via_browser(item_type, page)

            if data is None:
                consecutive_failures += 1
                print(f"[!] Could not fetch {item_type} page {page} "
                      f"({consecutive_failures}/{MAX_CONSECUTIVE_FAILURES} consecutive failures)")
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    print(f"[!] Too many consecutive failures for {item_type} — stopping scan of this type")
                    break
                page += 1
                time.sleep(1.0)
                continue

            consecutive_failures = 0  # reset on success

            items = data.get("inventory", [])
            if not items:
                break  # Reached the last page

            all_items.extend(items)

            total_pages = data.get("total_pages", 1)

            # Fire the progress callback so callers (e.g. WebUISeller) can
            # update their UI without polling.
            if scan_progress_callback is not None:
                try:
                    scan_progress_callback(item_type, page, total_pages)
                except Exception:
                    pass  # Never let a callback crash the scan

            if page >= total_pages:
                break

            page += 1
            time.sleep(0.5)  # Small delay between pages

        return all_items

    def _fetch_inventory_via_browser(self, item_type: str, page: int) -> Optional[dict]:
        """
        Fetch inventory by navigating in the existing browser tab as a fallback.

        Uses driver.get() directly rather than opening a new tab, so the existing
        authenticated session is always active.  Navigates back to the inventory
        page afterwards so the main session cookie stays fresh.
        """
        url = f"{INVENTORY_API}?type={item_type}&page={page}"
        current_url = self.driver.current_url
        try:
            self.driver.get(url)
            # Wait for the raw JSON body to appear (no page chrome, just text)
            WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.TAG_NAME, "body"))
            )
            body = self.driver.find_element(By.TAG_NAME, "body").text.strip()

            # If the server returned a redirect/login page instead of JSON, body
            # will start with "<" or be empty — detect that early.
            if not body or body.startswith("<"):
                print(f"[!] Browser fallback got HTML instead of JSON (session may have expired)")
                return None

            data = json.loads(body)
            return data

        except json.JSONDecodeError as e:
            print(f"[!] Browser fallback failed (bad JSON): {e}")
            return None
        except Exception as e:
            print(f"[!] Browser fallback failed: {e}")
            return None
        finally:
            # Always return to a valid inventory page so cookies stay alive
            try:
                self.driver.get(f"{BASE_URL}/inventory")
                time.sleep(1)
            except Exception:
                pass

    def find_duplicates(self, scan_progress_callback=None) -> list:
        """
        Scan all inventory types and find duplicate items.

        Args:
            scan_progress_callback: Optional callable(item_type, page, total_pages)
                called after each page fetch so callers can report progress.

        Returns:
            List of duplicate items with their details
        """
        duplicates = []

        for item_type in ITEM_TYPES:
            print(f"[*] Scanning {item_type} inventory...")
            items = self.fetch_inventory(item_type, scan_progress_callback=scan_progress_callback)

            type_dupes = 0
            for item in items:
                # API can return quantity as int, str, or None.
                # int(None) raises; "or 0" covers the None case safely.
                quantity = int(item.get("quantity") or 0)
                is_sellable = item.get("is_sellable", False)

                if quantity > 1 and is_sellable:
                    extra_copies = quantity - 1
                    duplicates.append({
                        "uuid": item["uuid"],
                        "name": item.get("name", "Unknown"),
                        "type": item_type,
                        "rarity": item.get("rarity", "Unknown"),
                        "quantity": quantity,
                        "extra_copies": extra_copies,
                        "is_sellable": is_sellable,
                    })
                    type_dupes += extra_copies

            if type_dupes > 0:
                print(f"    Found {type_dupes} duplicate(s) to sell in {item_type}.")
            else:
                print(f"    No duplicates found in {item_type}.")

        return duplicates

    def get_market_price(self, uuid: str) -> dict:
        """
        Get the current market price for an item.

        Args:
            uuid: The item's UUID

        Returns:
            Dict with best_sell_price and best_buy_price
        """
        data = self._make_api_request(LISTING_API, {"uuid": uuid})
        if data:
            return {
                "best_sell_price": data.get("best_sell_price", "-"),
                "best_buy_price": data.get("best_buy_price", "-"),
                "listing_name": data.get("listing_name", "Unknown"),
            }
        return {"best_sell_price": "-", "best_buy_price": "-", "listing_name": "Unknown"}

    def sell_on_market(self, item: dict) -> bool:
        """
        Place a sell order on the Community Market for one copy of an item.

        Uses the browser to navigate to the item page and submit a sell order.

        Args:
            item: Dict with item details (uuid, name, rarity, etc.)

        Returns:
            True if the sell order was placed successfully
        """
        uuid = item["uuid"]
        item_url = f"{BASE_URL}/items/{uuid}"

        try:
            # Navigate to the item's page
            self.driver.get(item_url)
            time.sleep(2)

            # Wait for the item page to be interactive: the item title or sell
            # form section must be present.  Waiting for <body> is meaningless
            # because it is always in the DOM immediately after navigation.
            try:
                WebDriverWait(self.driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR,
                        "h1.item-title, .item-detail-title, "
                        "input[name='price'], .sell-order, #sell-price"))
                )
            except TimeoutException:
                # Page structure didn't match any known selector; proceed anyway
                # with a brief hard wait so JS has time to hydrate.
                time.sleep(2)

            # Refresh CSRF token from this page
            self._extract_csrf_token()

            # Get the current best buy price (for instant sell)
            market = self.get_market_price(uuid)
            best_buy = market.get("best_buy_price", "-")

            if best_buy == "-" or best_buy == 0:
                # Fall back to quick sell value if no market orders exist
                print(f"    No buy orders available. Consider using --sell-mode quick")
                return False

            # Parse the best-buy price robustly.  str.isdigit() returns False
            # for floats like "1500.0" and comma-formatted numbers like "1,500",
            # silently producing sell_price=0 and failing every market sell.
            try:
                sell_price = int(float(str(best_buy).replace(",", "")))
            except (ValueError, TypeError):
                sell_price = 0
            if sell_price <= 0:
                print(f"    Invalid sell price for {item['name']}")
                return False

            # Try to find and fill the sell order form
            # The sell form typically has price inputs - find the sell order section
            try:
                # Look for sell order price input
                # On the item page when logged in, there should be sell order form
                sell_inputs = self.driver.find_elements(By.CSS_SELECTOR, "input[name='price']")

                if not sell_inputs:
                    # Try alternative selectors
                    sell_inputs = self.driver.find_elements(By.CSS_SELECTOR, ".sell-order input, #sell-price, input.sell-price")

                if not sell_inputs:
                    # Last resort: try to find any price input in the sell section
                    sell_sections = self.driver.find_elements(By.XPATH, "//*[contains(text(), 'Sell')]/ancestor::div//input[@name='price']")
                    sell_inputs = sell_sections

                if sell_inputs:
                    # Use the sell order price input (typically the last price input)
                    sell_input = sell_inputs[-1] if len(sell_inputs) > 1 else sell_inputs[0]
                    sell_input.clear()
                    sell_input.send_keys(str(sell_price))
                    sell_input.send_keys(Keys.RETURN)
                    time.sleep(1)

                    print(f"    Sell order placed for {item['name']} at {sell_price} stubs")
                    return True
                else:
                    # Fallback: try POST request directly
                    return self._sell_via_post(item, sell_price)

            except (NoSuchElementException, WebDriverException) as e:
                print(f"    Could not find sell form via browser: {e}")
                return self._sell_via_post(item, sell_price)

        except Exception as e:
            print(f"    Error selling {item['name']}: {e}")
            return False

    def _sell_via_post(self, item: dict, price: int) -> bool:
        """
        Place a sell order via HTTP POST request as a fallback.

        Args:
            item: Dict with item details
            price: The sell price in stubs

        Returns:
            True if the order was placed successfully
        """
        uuid = item["uuid"]
        sell_url = f"{BASE_URL}/items/{uuid}/create_sell_order"

        if not self.csrf_token:
            # Try to get CSRF token from the page
            try:
                page_response = requests.get(
                    f"{BASE_URL}/items/{uuid}",
                    cookies=self.session_cookies,
                    headers={"User-Agent": self._get_browser_user_agent()},
                    timeout=10,
                )
                soup = BeautifulSoup(page_response.text, "html.parser")
                meta = soup.find("meta", {"name": "csrf-token"})
                if meta:
                    self.csrf_token = meta["content"]
            except Exception:
                pass

        if not self.csrf_token:
            print(f"    No CSRF token available. Cannot place sell order.")
            return False

        form_data = {
            "authenticity_token": self.csrf_token,
            "price": price,
        }

        try:
            response = requests.post(
                sell_url,
                data=form_data,
                cookies=self.session_cookies,
                headers={
                    "User-Agent": self._get_browser_user_agent(),
                    "Referer": f"{BASE_URL}/items/{uuid}",
                    "X-CSRF-Token": self.csrf_token,
                },
                timeout=15,
                allow_redirects=True,
            )

            if response.status_code in (200, 201, 302):
                print(f"    Sell order placed for {item['name']} at {price} stubs")
                return True
            else:
                print(f"    Sell order failed (HTTP {response.status_code}) for {item['name']}")
                return False

        except requests.RequestException as e:
            print(f"    POST request failed: {e}")
            return False

    def quick_sell(self, item: dict) -> bool:
        """
        Quick sell one copy of an item (instant sell at fixed rarity-based price).

        Args:
            item: Dict with item details

        Returns:
            True if quick sell was successful
        """
        uuid = item["uuid"]
        item_url = f"{BASE_URL}/items/{uuid}"

        try:
            self.driver.get(item_url)
            time.sleep(2)

            # Look for the Quick Sell button
            try:
                quick_sell_btn = WebDriverWait(self.driver, 5).until(
                    EC.element_to_be_clickable((By.XPATH, "//a[contains(text(), 'Quick Sell')] | //button[contains(text(), 'Quick Sell')]"))
                )
                quick_sell_btn.click()
                time.sleep(1)

                # Confirm the quick sell if there's a confirmation dialog
                try:
                    confirm_btn = WebDriverWait(self.driver, 3).until(
                        EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Confirm')] | //a[contains(text(), 'Confirm')] | //button[contains(text(), 'Yes')]"))
                    )
                    confirm_btn.click()
                    time.sleep(1)
                except TimeoutException:
                    pass  # No confirmation needed

                qs_value = QUICK_SELL_VALUES.get(item["rarity"], 0)
                print(f"    Quick sold {item['name']} for ~{qs_value} stubs")
                return True

            except TimeoutException:
                print(f"    Quick Sell button not found for {item['name']}")
                return False

        except Exception as e:
            print(f"    Error quick selling {item['name']}: {e}")
            return False

    def sell_duplicates(self):
        """Main method: find all duplicates and sell them."""
        print()
        print("=" * 60)
        print("  MLB The Show 26 - Auto Duplicate Seller")
        print("=" * 60)
        print()

        # Step 1: Find duplicates
        print("[*] Scanning inventory for duplicates...")
        duplicates = self.find_duplicates()

        if not duplicates:
            print()
            print("[+] No duplicates found! Your inventory is clean.")
            return

        # Step 2: Display summary
        total_extras = sum(d["extra_copies"] for d in duplicates)
        print()
        print(f"[*] Found {len(duplicates)} items with duplicates ({total_extras} total extra copies)")
        print()
        print(f"{'Name':<35} {'Rarity':<15} {'Type':<15} {'Qty':<5} {'Extra':<5}")
        print("-" * 80)

        for item in duplicates:
            print(f"{item['name'][:34]:<35} {item['rarity']:<15} {item['type']:<15} {item['quantity']:<5} {item['extra_copies']:<5}")

        print()

        if self.dry_run:
            print("[*] DRY RUN mode - no items will be sold.")
            print("[*] Run without --dry-run to actually sell these items.")
            return

        # Step 3: Get market prices for market sell mode
        if self.sell_mode == "market":
            print("[*] Fetching market prices...")
            for item in duplicates:
                market = self.get_market_price(item["uuid"])
                item["best_sell_price"] = market["best_sell_price"]
                item["best_buy_price"] = market["best_buy_price"]
                time.sleep(0.3)

            print()
            print(f"{'Name':<30} {'Rarity':<12} {'Best Buy':<12} {'Best Sell':<12} {'Copies to Sell':<5}")
            print("-" * 80)
            for item in duplicates:
                print(
                    f"{item['name'][:29]:<30} {item['rarity']:<12} "
                    f"{str(item['best_buy_price']):<12} {str(item['best_sell_price']):<12} "
                    f"{item['extra_copies']:<5}"
                )
            print()

            # Apply --min-price filter
            if self.min_price > 0:
                before = len(duplicates)
                duplicates = [
                    d for d in duplicates
                    if isinstance(d.get("best_buy_price"), (int, float))
                    and d["best_buy_price"] >= self.min_price
                ]
                skipped = before - len(duplicates)
                if skipped:
                    print(f"[*] Skipped {skipped} item(s) below --min-price {self.min_price} stubs.")
                total_extras = sum(d["extra_copies"] for d in duplicates)

        # Step 4: Confirm with user
        confirm = input(f"[?] Sell {total_extras} duplicate(s) via {self.sell_mode} sell? (yes/no): ").strip().lower()
        if confirm not in ("yes", "y"):
            print("[*] Cancelled. No items were sold.")
            return

        # Step 5: Sell each duplicate
        print()
        print(f"[*] Starting to sell {total_extras} duplicate(s)...")
        print()

        for item in duplicates:
            for copy_num in range(item["extra_copies"]):
                print(f"  [{self.stats['sold'] + self.stats['failed'] + 1}/{total_extras}] "
                      f"Selling {item['name']} (copy {copy_num + 1}/{item['extra_copies']})...")

                if self.sell_mode == "market":
                    self._refresh_cookies()
                    success = self.sell_on_market(item)
                else:
                    self._refresh_cookies()
                    success = self.quick_sell(item)

                if success:
                    self.stats["sold"] += 1
                    if self.sell_mode == "market":
                        price = item.get("best_buy_price", 0)
                        if isinstance(price, (int, float)):
                            self.stats["total_stubs"] += int(price * 0.9)  # 10% tax
                    else:
                        self.stats["total_stubs"] += QUICK_SELL_VALUES.get(item["rarity"], 0)
                else:
                    self.stats["failed"] += 1

                time.sleep(SELL_DELAY)

        # Step 6: Print summary
        self._print_summary()

    def _print_summary(self):
        """Print the final sell summary."""
        print()
        print("=" * 60)
        print("  SELL SUMMARY")
        print("=" * 60)
        print(f"  Items sold:       {self.stats['sold']}")
        print(f"  Items failed:     {self.stats['failed']}")
        print(f"  Est. stubs earned: ~{self.stats['total_stubs']:,}")
        print("=" * 60)
        print()

    def cleanup(self):
        """Close the browser and clean up resources."""
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            print("[*] Browser closed.")


def main():
    parser = argparse.ArgumentParser(
        description="MLB The Show 26 - Auto Duplicate Seller",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python sell_duplicates.py                          # Sell duplicates on the market (default)
  python sell_duplicates.py --sell-mode quick         # Quick sell duplicates (instant, lower price)
  python sell_duplicates.py --dry-run                 # Preview duplicates without selling
  python sell_duplicates.py --sell-mode market         # Sell at best buy price on market
  python sell_duplicates.py --min-price 500            # Skip items with best-buy below 500 stubs
        """,
    )
    parser.add_argument(
        "--sell-mode",
        choices=["market", "quick"],
        default="market",
        help="Sell mode: 'market' for Community Market orders (default), 'quick' for instant quick sell",
    )
    parser.add_argument(
        "--min-price",
        type=int,
        default=0,
        help="Skip market items whose best-buy price is below this value (default: 0 = sell everything)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser in headless mode (you must already be logged in via cookies)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview duplicates without actually selling them",
    )

    args = parser.parse_args()

    seller = MLBDuplicateSeller(
        sell_mode=args.sell_mode,
        headless=args.headless,
        dry_run=args.dry_run,
        min_price=args.min_price,
    )

    try:
        seller.start_browser()

        # Login is always required — the inventory API needs an authenticated
        # session whether we're doing a live sell or a dry-run preview.
        if not seller.wait_for_login():
            print("[!] Could not detect login. Exiting.")
            sys.exit(1)

        seller.sell_duplicates()

    except KeyboardInterrupt:
        print("\n[!] Interrupted by user.")
    except Exception as e:
        print(f"\n[!] Unexpected error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        seller.cleanup()


if __name__ == "__main__":
    main()
