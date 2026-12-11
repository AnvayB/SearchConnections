"""Turn a raw LinkedIn connections export into a list the app can load.

The owner is the first name in the file name; a last name and an underscore are
optional and ignored. original_files/MandarBhatkandeConnections-112926.csv
becomes updated_data/mandar-connections_updated.csv. Then add the owner to OWNERS
in script.js and give them a colour in style.css (see README, "Adding a list").

    python3 clean_linkedin_export.py original_files/MandarBhatkandeConnections-112926.csv [...]

What it does:
  - skips LinkedIn's "Notes:" preamble and drops the Email Address column
  - drops blank rows (deleted or private accounts: no name and no URL)
  - trims stray whitespace, and removes emails and decorative symbols from names
  - writes the app's columns, with the employment columns and Hidden left empty
It refuses to overwrite an existing list (they are curated by hand) unless --force is given.
"""
import argparse
import csv
import io
import re
import sys
import unicodedata
from pathlib import Path

OUTPUT_DIR = Path("updated_data")
COLUMNS = [
    "First Name", "Last Name", "URL", "Company", "Position", "Connected On",
    "Still_Employed", "Employment_Changed", "Previous_Company", "Previous_Position",
    "Scraped_Company", "Scraped_Position", "Hidden",
]
COPIED = ["First Name", "Last Name", "URL", "Company", "Position", "Connected On"]
# <First>[<Last>][_]Connections; the last name starts at its capital letter and is not used.
OWNER_RE = re.compile(r"^([A-Z]?[a-z]+)(?:[A-Z][A-Za-z]*)?_?Connections(?![A-Za-z])")


def owner_from_filename(path):
    match = OWNER_RE.match(Path(path).name)
    if not match:
        raise ValueError(f"{path}: file name must start with <First>[<Last>][_]Connections, e.g. MandarBhatkandeConnections-112926.csv")
    return match.group(1).lower()


def read_export(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    lines = text.splitlines(keepends=True)
    try:
        header = next(i for i, line in enumerate(lines) if line.startswith("First Name,"))
    except StopIteration:
        raise ValueError(f"{path}: no 'First Name,...' header line found") from None
    reader = csv.DictReader(io.StringIO("".join(lines[header:])))
    missing = [c for c in COPIED if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"{path}: missing column(s) {', '.join(missing)}")
    return list(reader)


# Some people put their email in their LinkedIn name, e.g. "Smith (jo@example.com)".
EMAIL_IN_NAME_RE = re.compile(r"\(?\s*[\w.%+-]+@[\w-]+(?:\.[\w-]+)+\s*\)?")


def clean(value):
    return re.sub(r"\s+", " ", value or "").strip()


def strip_symbols(value):
    """Drop decorations people add to their name (chess pieces, clouds, emoji)."""
    return "".join(c for c in value if unicodedata.category(c) != "So" and c not in "\ufe0f\u200d")


def transform(rows):
    out, blank = [], 0
    for row in rows:
        if not (clean(row["First Name"]) or clean(row["Last Name"]) or clean(row["URL"])):
            blank += 1
            continue
        new = dict.fromkeys(COLUMNS, "")
        new.update({k: clean(row[k]) for k in COPIED})
        for k in ("First Name", "Last Name"):
            new[k] = clean(strip_symbols(EMAIL_IN_NAME_RE.sub(" ", new[k])))
        out.append(new)
    return out, blank


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("exports", nargs="+", type=Path, help="raw LinkedIn export CSV(s)")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--force", action="store_true", help="overwrite an existing list")
    args = parser.parse_args(argv)

    for path in args.exports:
        owner = owner_from_filename(path)
        target = args.output_dir / f"{owner}-connections_updated.csv"
        if target.exists() and not args.force:
            print(f"skip {path}: {target} already exists (use --force to overwrite)", file=sys.stderr)
            continue
        rows, blank = transform(read_export(path))
        with target.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"{owner}: {len(rows)} people -> {target} ({blank} blank rows dropped)")


if __name__ == "__main__":
    main()
