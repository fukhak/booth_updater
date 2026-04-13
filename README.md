# boothUpdater

Tools for syncing purchased items from BOOTH and exporting a CSV list of downloaded items.

## What This Project Does

- Downloads and syncs your BOOTH library into a local `Booth/` folder.
- Keeps preview images in `Booth/image/`.
- Writes metadata for removed pages when possible.
- Generates `Booth/booth.csv` from downloaded item metadata.

## Requirements

- Linux
- Python 3.10+
- `rsync` available in PATH
- A BOOTH downloader binary available as `./BoothDownloader-Linux-64`

Python dependencies are listed in [requirements.txt](requirements.txt):

- `requests`
- `beautifulsoup4`

## Setup

1. Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Configure environment variables:

```bash
cp .env.example .env
```

Set `BOOTH_SESSION_TOKEN` in `.env` (or export it directly in your shell).

Example:

```bash
export BOOTH_SESSION_TOKEN="your_session_token"
```

## Usage

### Sync BOOTH library

Run the downloader:

```bash
python boothDownload_refactored.py
```

Dry-run mode (no writes/downloads):

```bash
python boothDownload_refactored.py --dry-run
```

Custom log path:

```bash
python boothDownload_refactored.py --log-file logs/boothDownload.log
```

### Generate CSV list

After syncing, generate a CSV summary:

```bash
python generateItemList.py
```

Output file:

- `Booth/booth.csv`

## Project Files

- [boothDownload_refactored.py](boothDownload_refactored.py): Main sync/downloader script.
- [generateItemList.py](generateItemList.py): Generates CSV from local metadata.
- [BDConfig.json](BDConfig.json): Legacy config file kept in repo.
- [.env.example](.env.example): Environment variable template.

## Notes

- The downloader expects the BOOTH page format used by the current parser.
- If an item page is removed, the script may create local metadata and cover image placeholders.
- Keep your BOOTH session token private. Do not commit `.env`.
