"""Download and read the Nova Scotia Energy Board's gas price PDF."""
import re
import subprocess
from datetime import datetime
from decimal import Decimal
from urllib.error import URLError
from urllib.request import Request, urlopen

PDF_URL = "https://nserbt.ca/sites/default/files/documents/gas/gasprice.pdf"

# FuelFare's fuel name: the name at the start of the row in the PDF
FUEL_ROWS = {
    "Regular": "regular unleaded",
    "Premium": "premium unleaded",
    "Diesel": "ultra-low sulfur diesel",
}
LOWEST, HIGHEST = Decimal("50"), Decimal("400")  # cents per litre


class BoardPriceError(Exception):
    """The prices couldn't be downloaded, or didn't look right."""


def download_pdf():
    request = Request(PDF_URL, headers={"User-Agent": "FuelFare (NSCC student project)"})
    try:
        with urlopen(request, timeout=30) as response:
            return response.read()
    except (URLError, OSError) as error:
        raise BoardPriceError(f"Couldn't download the price PDF: {error}") from error


def pdf_to_text(pdf):
    """Turn the PDF into text with pdftotext, which the Dockerfile installs."""
    if not pdf.startswith(b"%PDF"):
        raise BoardPriceError("That isn't a PDF file.")
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", "-", "-"],
            input=pdf, capture_output=True, check=True, timeout=30,
        )
    except FileNotFoundError as error:
        raise BoardPriceError(
            "pdftotext isn't installed. Rebuild the image: docker compose up -d --build"
        ) from error
    except subprocess.SubprocessError as error:
        raise BoardPriceError("The price PDF couldn't be read.") from error
    return result.stdout.decode("utf-8", errors="replace")


def parse_prices(text):
    """Return (effective date, {(zone number, fuel name): (min, max)}) in cents per litre.

    Raises BoardPriceError if anything is missing or doesn't add up, so a changed
    layout can never save wrong prices.
    """
    found = re.search(
        r"effective on and after 12:01\s*a\.?m\.?,?\s*(?:on\s+)?(?:\w+day,?\s+)?"
        r"(\w+\s+\d{1,2},\s+\d{4})",
        text, re.IGNORECASE,
    )
    if not found:
        raise BoardPriceError("No effective date found.")
    try:
        effective = datetime.strptime(" ".join(found[1].split()), "%B %d, %Y").date()
    except ValueError as error:
        raise BoardPriceError(f"Couldn't understand the date '{found[1]}'.") from error

    prices = {}
    zone = None
    for line in text.splitlines():
        line = " ".join(line.split()).lower()
        # The price table ends here. Later pages list fees with similar names.
        if line.startswith("decision and order"):
            break
        heading = re.fullmatch(r"zone (\d)", line)
        if heading:
            zone = int(heading[1])
            continue
        for fuel, row_name in FUEL_ROWS.items():
            if zone and line.startswith(row_name + " "):
                if (zone, fuel) in prices:
                    raise BoardPriceError(f"Zone {zone} {fuel} is listed twice.")
                numbers = line.removeprefix(row_name).split()
                prices[zone, fuel] = read_row(numbers, f"Zone {zone} {fuel}")

    expected = {(zone, fuel) for zone in range(1, 7) for fuel in FUEL_ROWS}
    if set(prices) != expected:
        wrong = sorted(f"Zone {zone} {fuel}" for zone, fuel in set(prices) ^ expected)
        raise BoardPriceError(f"Missing or unexpected prices: {', '.join(wrong)}.")
    return effective, prices


def read_row(numbers, label):
    """Check one row of the price table and return its self-service (min, max)."""
    if len(numbers) != 8 or not all(re.fullmatch(r"\d+\.\d+", n) for n in numbers):
        raise BoardPriceError(f"{label} doesn't have the 8 numbers expected.")
    base, federal, provincial, wholesale, low, high, _, _ = map(Decimal, numbers)
    # The wholesale price must equal its parts, which catches misread columns.
    if base + federal + provincial != wholesale:
        raise BoardPriceError(f"{label} doesn't add up to its wholesale price.")
    if not max(LOWEST, wholesale) < low <= high < HIGHEST:
        raise BoardPriceError(f"{label} has an unlikely price: {low} to {high}.")
    return low, high
