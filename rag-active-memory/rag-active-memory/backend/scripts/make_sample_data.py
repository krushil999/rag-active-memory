"""Generate the sample knowledge base about the imaginary "Project Nimbus" and "Project Nimbus Lite".

All text is original demo content. Run from the backend folder:
    python -m scripts.make_sample_data
It writes files into backend/sample_data/.
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

OUT = Path(__file__).resolve().parent.parent / "sample_data"

PDF_PAGES = [
    ("Project Nimbus - Architecture Overview", """
Project Nimbus is an imaginary open-source weather data platform built by the fictional Skylark Labs team.
It collects readings from community weather stations, cleans them, and serves forecasts through a public API.

This document has four pages. Page 2 covers the ingestion pipeline, page 3 covers storage and the forecast API,
and page 4 covers deployment and the release schedule.

Core principles: every reading is traceable to its station, data is never silently modified, and all
forecasts include an uncertainty band."""),
    ("Page 2 - Ingestion Pipeline", """
Stations push readings every 5 minutes over MQTT to the Gateway service. The Gateway validates the payload
signature and forwards it to a Kafka topic named raw-readings.

The Cleaner service consumes raw-readings. It removes readings outside physical limits (for example air
temperature below -90 C or above 60 C) and flags sudden jumps greater than 8 C within 10 minutes as suspect.
Suspect readings are kept but excluded from forecasts.

Backfill: if a station is offline, it may upload up to 72 hours of buffered readings when it reconnects.
Readings older than 72 hours are rejected with error code NIM-409."""),
    ("Page 3 - Storage and Forecast API", """
Clean readings are stored in TimescaleDB with a retention period of 400 days. Hourly aggregates are kept
forever. The forecast model, called Cirrus, is retrained every Sunday at 02:00 UTC.

The public Forecast API is versioned. Version v2 is current. Endpoint GET /v2/forecast?lat=..&lon=..
returns a 48-hour forecast. Anonymous clients are limited to 60 requests per hour; clients with an API token
get 1,000 requests per hour.

Authentication uses OAuth 2.0 client credentials. Tokens expire after 30 minutes."""),
    ("Page 4 - Deployment and Release Schedule", """
Nimbus runs on Kubernetes with three environments: dev, staging, and production. Every merge to main deploys
to staging automatically. Production deploys happen on Tuesdays and Thursdays after a manual approval by
the on-call engineer.

Release 3.0 is planned for June 2026 and will add air-quality readings (PM2.5 and PM10).
Release 3.1 will add a mobile dashboard.

The project lead is Dana Okafor. The on-call rotation changes every Monday at 09:00 local time."""),
]

LITE_MD = """# Project Nimbus Lite - Team Handbook

Project Nimbus Lite is a separate, smaller fictional project from Skylark Labs. It is a single-board
weather station kit for schools. It is not the same as the Nimbus data platform, although Lite stations
can send data to Nimbus.

## Hardware

- Board: a Raspberry Pi Pico W
- Sensors: temperature, humidity, and pressure (BME280)
- Power: a 6 V solar panel with a 2,000 mAh battery

## Release schedule

Nimbus Lite version 1.2 is planned for September 2026. It adds a rain gauge.

## Rate limits

Lite stations upload at most once every 15 minutes to save battery.

## Contacts

The Lite project lead is Priya Raman. Questions go to the #nimbus-lite channel.
"""

FAQ_TXT = """Skylark Labs FAQ (fictional)

Q: How do I report a broken station?
A: Open a ticket in the Station Health board with the station ID and a photo of the device.

Q: What does error NIM-409 mean?
A: The station tried to upload readings older than the backfill window. Those readings were discarded.

Q: Can I use Nimbus forecasts commercially?
A: Yes, under the CC BY 4.0 licence, as long as you credit Skylark Labs.

Q: What is the coding style guide?
A: Python code follows PEP 8 with a maximum line length of 100. Commit messages use the Conventional Commits format.

Q: Who approves production deployments?
A: The on-call engineer approves every production deployment.
"""


def build_pdf(path: Path) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    for title, body in PDF_PAGES:
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 16)
        pdf.multi_cell(0, 10, title)
        pdf.ln(2)
        pdf.set_font("Helvetica", size=11)
        for para in body.strip().split("\n\n"):
            pdf.multi_cell(0, 6, " ".join(para.split()))
            pdf.ln(3)
    pdf.output(str(path))


def build_docx(path: Path) -> None:
    import docx

    d = docx.Document()
    d.add_heading("Skylark Labs - New Contributor Onboarding", level=1)
    d.add_paragraph(
        "Welcome to Skylark Labs (a fictional organisation). New contributors spend their first week on the "
        "Nimbus data platform. Day 1: set up the dev environment with Docker Compose. Day 2: read the "
        "architecture overview. Day 3: pair with a mentor on a good-first-issue ticket."
    )
    d.add_paragraph(
        "Code review: every pull request needs one approval from a maintainer. Pull requests that touch the "
        "Cleaner service need two approvals because they can change which readings are excluded from forecasts."
    )
    table = d.add_table(rows=3, cols=2)
    for row, (role, person) in zip(table.rows, [("Role", "Person"), ("Mentor coordinator", "Leo Martins"),
                                                ("Security contact", "Aisha Bello")]):
        row.cells[0].text, row.cells[1].text = role, person
    d.save(str(path))


def main() -> None:
    OUT.mkdir(exist_ok=True)
    build_pdf(OUT / "nimbus_architecture.pdf")
    (OUT / "nimbus_lite_handbook.md").write_text(LITE_MD, encoding="utf-8")
    build_docx(OUT / "skylark_onboarding.docx")
    (OUT / "skylark_faq.txt").write_text(FAQ_TXT, encoding="utf-8")
    print(f"Sample data written to {OUT}")


if __name__ == "__main__":
    main()
