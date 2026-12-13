#!/usr/bin/env python3
"""Hämta enbart saknade detaljer för äldre avgöranden från Arbetsdomstolen."""

import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin

from extract_pdf_text import PDF_DIR, extract_text_from_pdf, pdf_path_for
from maintenance import fill_missing_details, maintenance_copy

BASE_URL = "https://arbetsdomstolen.se"


def matches_case_url(url, name):
    match = re.fullmatch(r"AD (\d{4}) nr (\d+)", name)
    if not match:
        return False
    year, number = match.groups()
    path = rf"/sv/meddelade-domar/(?:arkiverade-domar/)?{year}/{year}-\d{{2}}-\d{{2}}-ad-{year}-nr-{number}/?"
    return url.startswith(BASE_URL + "/") and bool(re.fullmatch(path, url[len(BASE_URL):], re.I))


def get_cases_to_fetch(conn):
    # The 2026 supplement has its own verification and redaction pipeline.
    rows = conn.execute("""
        SELECT malnummer, url FROM domar
        WHERE refererad = 1 AND url LIKE 'https://arbetsdomstolen.se/%'
          AND source_name = 'arbetsdomstolen.se'
          AND substr(malnummer, 4, 4) BETWEEN '2011' AND '2025'
          AND (fulltext IS NULL OR fulltext = '')
          AND (pdf_path IS NULL OR pdf_path = '')
        ORDER BY datum DESC
    """)
    return [(name, url) for name, url in rows if matches_case_url(url, name)]


def fetch_case_details(url):
    import requests
    from bs4 import BeautifulSoup

    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        if response.url.rstrip('/') != url.rstrip('/'):
            return None
        soup = BeautifulSoup(response.text, 'html.parser')

        details = {
            'sammanfattning': None,
            'parter': None,
            'lagrum': None,
            'rattsfragor': None,
            'domslut': None,
            'pdf_url': None
        }

        # Hitta PDF-länk
        pdf_link = soup.find('a', href=re.compile(r'\.pdf$', re.I))
        if pdf_link:
            details['pdf_url'] = urljoin(BASE_URL, pdf_link['href'])

        # Hitta sammanfattning - leta efter rätt sektion
        # Struktur varierar, så vi testar flera metoder

        # Metod 1: Leta efter rubrik "Sammanfattning" följt av text
        for header in soup.find_all(['h2', 'h3', 'h4', 'strong']):
            text = header.get_text(strip=True).lower()
            if 'sammanfattning' in text:
                # Hämta nästa sibling eller parent's text
                next_elem = header.find_next_sibling()
                if next_elem:
                    details['sammanfattning'] = next_elem.get_text(strip=True)
                    break

        # Metod 2: Leta efter div med klass som innehåller summary
        if not details['sammanfattning']:
            summary_div = soup.find('div', class_=re.compile(r'summary|sammanfattning', re.I))
            if summary_div:
                details['sammanfattning'] = summary_div.get_text(strip=True)

        # Leta efter parter
        for header in soup.find_all(['h2', 'h3', 'h4', 'strong', 'dt']):
            text = header.get_text(strip=True).lower()
            if 'parter' in text or 'part' in text:
                next_elem = header.find_next_sibling()
                if next_elem:
                    details['parter'] = next_elem.get_text(strip=True)
                    break

        # Leta efter lagrum
        for header in soup.find_all(['h2', 'h3', 'h4', 'strong', 'dt']):
            text = header.get_text(strip=True).lower()
            if 'lagrum' in text:
                next_elem = header.find_next_sibling()
                if next_elem:
                    details['lagrum'] = next_elem.get_text(strip=True)
                    break

        # Leta efter rättsfrågor/sökord
        for header in soup.find_all(['h2', 'h3', 'h4', 'strong', 'dt']):
            text = header.get_text(strip=True).lower()
            if 'rättsfråg' in text or 'sökord' in text:
                next_elem = header.find_next_sibling()
                if next_elem:
                    details['rattsfragor'] = next_elem.get_text(strip=True)
                    break

        return details

    except requests.RequestException as e:
        print(f"  Fel vid hämtning av {url}: {e}")
        return None


def download_pdf(pdf_url, name):
    import requests

    if not pdf_url.startswith(BASE_URL + "/") or PDF_DIR.is_symlink():
        return None
    path = pdf_path_for(name)
    if path.is_symlink():
        return None
    try:
        if path.exists():
            extract_text_from_pdf(path, name)
        else:
            PDF_DIR.mkdir(exist_ok=True)
            response = requests.get(pdf_url, timeout=60)
            response.raise_for_status()
            if not response.url.startswith(BASE_URL + "/"):
                return None
            with tempfile.TemporaryDirectory(dir=PDF_DIR) as tmp:
                staged = Path(tmp) / path.name
                staged.write_bytes(response.content)
                extract_text_from_pdf(staged, name)
                staged.chmod(0o600)
                os.link(staged, path)
        return str(path)
    except (OSError, ValueError, requests.RequestException) as exc:
        print(f"{name} hoppades över. {exc}")
        return None


def fetch_missing_cases(conn):
    updated = 0
    for name, url in get_cases_to_fetch(conn):
        details = fetch_case_details(url)
        if details:
            if details.get("pdf_url"):
                details["pdf_path"] = download_pdf(details["pdf_url"], name)
            updated += fill_missing_details(conn, name, details)
        time.sleep(0.3)
    return updated


if __name__ == "__main__":
    with maintenance_copy() as conn:
        updated = fetch_missing_cases(conn)
    print(f"Kompletterade {updated} domar i arbetskopian.")
