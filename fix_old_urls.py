#!/usr/bin/env python3
"""Reparera platshållarlänkar för 2011 till 2014 i en arbetskopia."""

import re
from urllib.parse import urljoin

from fetch_all_details import BASE_URL, fetch_missing_cases, matches_case_url
from maintenance import maintenance_copy


def get_correct_urls_from_year(year):
    """Hämta korrekta URL:er från årets listningssida."""
    import requests
    from bs4 import BeautifulSoup

    url = f"{BASE_URL}/sv/meddelade-domar/arkiverade-domar/{year}/"
    print(f"Hämtar URL:er för {year}...")

    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')

        urls = {}
        # Hitta alla länkar till domar
        for link in soup.find_all('a', href=re.compile(rf'{year}/\d{{4}}-\d{{2}}-\d{{2}}-ad-{year}-nr-\d+')):
            href = link['href']
            full_url = urljoin(BASE_URL, href)

            # Extrahera målnummer från URL
            match = re.search(rf'ad-{year}-nr-(\d+)', href)
            if match:
                case_num = int(match.group(1))
                malnummer = f"AD {year} nr {case_num}"
                urls[malnummer] = full_url

        print(f"  Hittade {len(urls)} URL:er")
        return urls

    except requests.RequestException as e:
        print(f"  Fel: {e}")
        return {}


def update_urls_in_db(conn, year_urls):
    updated = 0
    for name, url in year_urls.items():
        if not matches_case_url(url, name):
            continue
        year = name.split()[1]
        if not "2011" <= year <= "2014":
            continue
        slug = name.lower().replace(" ", "-")
        placeholder = f"{BASE_URL}/sv/meddelade-domar/arkiverade-domar/{year}/{year}-01-01-{slug}/"
        updated += conn.execute("""
            UPDATE domar SET url = ?, source_ref = CASE WHEN source_ref = url THEN ? ELSE source_ref END
            WHERE malnummer = ? AND source_name = 'arbetsdomstolen.se'
              AND url = ? AND url != ?
        """, (url, url, name, placeholder, url)).rowcount
    return updated


if __name__ == "__main__":
    with maintenance_copy() as conn:
        changed = sum(update_urls_in_db(conn, get_correct_urls_from_year(year))
                      for year in range(2011, 2015))
        updated = fetch_missing_cases(conn)
    print(f"Korrigerade {changed} länkar och kompletterade {updated} domar i arbetskopian.")
