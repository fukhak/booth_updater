from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup, Tag

OUTPUT_FOLDER = Path("Booth")
BOOTH_LIBRARY_URL = "https://accounts.booth.pm/library/"
TMP_FOLDER = Path("tmp")
LOG_FILE = Path("boothDownload.log")

LOGGER = logging.getLogger("booth_downloader")

RESET = "\033[0m"
COLORS = {
    "DEBUG": "\033[36m",
    "INFO": "\033[32m",
    "WARNING": "\033[33m",
    "ERROR": "\033[31m",
    "CRITICAL": "\033[35m",
}


class ColorFormatter(logging.Formatter):
    def __init__(self, use_color: bool) -> None:
        super().__init__("%(asctime)s [%(levelname)s] %(message)s")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        if not self.use_color:
            return message
        color = COLORS.get(record.levelname)
        if not color:
            return message
        return f"{color}{message}{RESET}"


def setup_logging(log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    LOGGER.setLevel(logging.INFO)
    LOGGER.handlers.clear()

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(ColorFormatter(use_color=sys.stdout.isatty()))

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))

    LOGGER.addHandler(console_handler)
    LOGGER.addHandler(file_handler)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync purchased items from BOOTH")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned actions without downloading or writing files",
    )
    parser.add_argument(
        "--log-file",
        default=str(LOG_FILE),
        help="Log file path (default: boothDownload.log)",
    )
    return parser.parse_args()


def get_token() -> str:
    token = os.getenv("BOOTH_SESSION_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Missing BOOTH_SESSION_TOKEN environment variable")
    return token


@dataclass
class Owner:
    name: str
    url: str
    image: str


@dataclass
class BoothItem:
    item_id: str
    name: str
    url: str
    image: str
    files: list[str]
    has_music: bool
    owner: Owner


def item_format(item: BoothItem, page: int) -> str:
    return f"Item ID {item.item_id}, Name: {item.name}, page: {page}"


def is_store_removed(url: str, session: requests.Session) -> bool:
    return session.get(url, timeout=20).status_code == 404


def run_downloader(item_id: str, dry_run: bool) -> None:
    if dry_run:
        LOGGER.info("[dry-run] would download item %s via BoothDownloader", item_id)
        return

    subprocess.run(
        [
            "./BoothDownloader-Linux-64",
            "--output-dir",
            str(TMP_FOLDER),
            "--booth",
            f"https://booth.pm/en/items/{item_id}",
        ],
        check=False,
    )

    src = TMP_FOLDER / item_id
    if src.exists():
        subprocess.run(["rsync", "-a", str(src), str(OUTPUT_FOLDER)], check=False)

    # Keep tmp clean without relying on shell wildcard expansion.
    for child in TMP_FOLDER.iterdir() if TMP_FOLDER.exists() else []:
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)


def get_booth_page(page: int, session: requests.Session) -> str | None:
    token = get_token()
    response = session.get(
        url=f"{BOOTH_LIBRARY_URL}?page={page}",
        headers={"Cookie": f"adult=t; _plaza_session_nktz7u={token}"},
        timeout=30,
    )

    items = set(re.findall(r'href="https://booth.pm/en/items/(.*?)"', response.text))
    if not items:
        return None
    return response.text


def extract_all_item_from_page(text_body: str) -> list[BoothItem]:
    soup = BeautifulSoup(text_body, "html.parser")
    html_main = soup.select_one("main")
    if html_main is None:
        return []

    wrapper = html_main.select_one(":scope > div.w-full")
    if wrapper is None:
        return []

    html_items = wrapper.select("div .mb-16")
    return [extract_item(item) for item in html_items]


def extract_item(content: Tag) -> BoothItem:
    product_html_header: Tag = content.contents[0]

    item_link_tag = product_html_header.contents[1].contents[0]
    owner_link_tag = product_html_header.contents[1].contents[1]

    owner = Owner(
        name=owner_link_tag.contents[0].contents[1].text,
        url=owner_link_tag.attrs["href"],
        image=owner_link_tag.contents[0].contents[0].attrs["src"],
    )

    product_html_music: Tag | None = None
    product_html_file: Tag | None = None

    if len(content.contents) == 3:
        product_html_music = content.contents[1]
        product_html_file = content.contents[2]
    elif len(content.contents) == 2:
        classes = content.contents[1].attrs.get("class", [])
        if len(classes) == 1 and classes[0] == "mt-16":
            product_html_file = content.contents[1]
        else:
            product_html_music = content.contents[1]

    files = extract_product_html_file(product_html_file) if product_html_file is not None else []

    return BoothItem(
        name=item_link_tag.contents[0].contents[0].text,
        url=item_link_tag.attrs["href"],
        item_id=str(item_link_tag.attrs["href"]).removeprefix("https://booth.pm/en/items/"),
        image=product_html_header.contents[0].contents[0].attrs["src"],
        files=files,
        has_music=product_html_music is not None,
        owner=owner,
    )


def extract_product_html_file(content: Tag) -> list[str]:
    return [entry.contents[0].contents[0].text for entry in content.contents]


def ensure_cover_and_image(item: BoothItem, dry_run: bool) -> None:
    image_dir = OUTPUT_FOLDER / "image"
    if dry_run:
        LOGGER.info("[dry-run] ensure image directory exists: %s", image_dir)
    else:
        image_dir.mkdir(parents=True, exist_ok=True)

    if not image_dir.exists():
        exists = False
    else:
        exists = any(str(file_name).startswith(f"{item.item_id}.") for file_name in os.listdir(image_dir))

    if not exists:
        ext = item.image.split(".")[-1]
        output = image_dir / f"{item.item_id}.{ext}"
        if dry_run:
            LOGGER.info("[dry-run] would download preview image %s -> %s", item.image, output)
        else:
            urllib.request.urlretrieve(item.image, output)


def create_removed_page_metadata(item: BoothItem, dry_run: bool) -> None:
    item_dir = OUTPUT_FOLDER / item.item_id
    binary_dir = item_dir / "Binary"
    if not dry_run:
        item_dir.mkdir(parents=True, exist_ok=True)
        binary_dir.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "name": item.name,
        "url": item.url,
        "shop": {
            "name": item.owner.name,
            "thumbnail_url": item.owner.image,
            "url": item.owner.url,
        },
    }

    if dry_run:
        LOGGER.info("[dry-run] would write metadata file: %s", item_dir / "_BoothPage.json")
        LOGGER.info("[dry-run] would download cover image: %s", item_dir / "cover.jpg")
        return

    with (item_dir / "_BoothPage.json").open("w", encoding="utf-8") as file_handle:
        file_handle.write(json.dumps(payload, ensure_ascii=False))

    urllib.request.urlretrieve(item.image, item_dir / "cover.jpg")


def has_missing_binary_files(item: BoothItem, binary_dir: Path) -> bool:
    if not binary_dir.exists():
        return bool(item.files)

    local_files = set(os.listdir(binary_dir))
    return any(remote_file not in local_files for remote_file in item.files)


def process_item(item: BoothItem, page: int, session: requests.Session, dry_run: bool) -> None:
    ensure_cover_and_image(item, dry_run)

    item_dir = OUTPUT_FOLDER / item.item_id
    binary_dir = item_dir / "Binary"

    if is_store_removed(item.url, session):
        if not item_dir.exists():
            LOGGER.info(
                f"{item_format(item, page)}, has removed store page, BoothDownloader cannot download, please download manually"
            )
            LOGGER.info("No local folder, create and fill metadata")
            create_removed_page_metadata(item, dry_run)
        elif has_missing_binary_files(item, binary_dir):
            LOGGER.info("%s, file list is not in sync with web list", item_format(item, page))
        return

    if item.has_music:
        if not item_dir.exists():
            run_downloader(item.item_id, dry_run)
        if binary_dir.exists() and len(os.listdir(binary_dir)) == len(item.files):
            LOGGER.info("%s, music folder has no additional files", item_format(item, page))
        return

    if item_dir.exists():
        if has_missing_binary_files(item, binary_dir):
            LOGGER.info("%s, file list not synced, trigger redownload", item_format(item, page))
            run_downloader(item.item_id, dry_run)
        LOGGER.info("%s, done", item_format(item, page))
        return

    LOGGER.info("%s, item not found, trigger redownload", item_format(item, page))
    run_downloader(item.item_id, dry_run)


def main() -> None:
    args = parse_args()
    setup_logging(Path(args.log_file))

    try:
        get_token()
    except RuntimeError as error:
        LOGGER.error(str(error))
        raise

    if args.dry_run:
        LOGGER.info("Dry-run mode enabled: no download or write actions will be executed")

    if not args.dry_run:
        OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
        (OUTPUT_FOLDER / "image").mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    page = 1

    while True:
        LOGGER.info("Fetching page: %s", page)
        body = get_booth_page(page, session)
        if body is None:
            break

        page_items = extract_all_item_from_page(body)
        for item in page_items:
            process_item(item, page, session, args.dry_run)

        page += 1


if __name__ == "__main__":
    main()
