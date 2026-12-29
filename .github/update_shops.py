import json
import os
import re
import time
from urllib.parse import urljoin, quote
import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.relaxrelax.jp/"
AREAS = {
    "愛知県": "https://www.relaxrelax.jp/shop?category%5Barea%5D=258",
    "岐阜県": "https://www.relaxrelax.jp/shop?category%5Barea%5D=144",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}
WAIT_SEC = 1.2
DATA_FILE = "shops.json"

session = requests.Session()
session.headers.update(HEADERS)


def fetch_soup(url):
    res = session.get(url, timeout=15)
    res.raise_for_status()
    res.encoding = res.apparent_encoding
    return BeautifulSoup(res.text, "html.parser")


def collect_shop_urls(base_list_url):
    shop_urls = []
    seen = set()
    page = 1
    while True:
        url = base_list_url if page == 1 else f"{base_list_url}&p={page}"
        try:
            soup = fetch_soup(url)
        except Exception as e:
            print(f"一覧取得エラー {url}: {e}")
            break

        found = 0
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if re.search(r"/shop\d+/index\.html$", href):
                full_url = urljoin(BASE_URL, href)
                if full_url not in seen:
                    seen.add(full_url)
                    shop_urls.append(full_url)
                    found += 1

        if found == 0:
            break

        has_next = any(
            a.get_text(strip=True) == ">" or f"p={page + 1}" in a.get("href", "")
            for a in soup.find_all("a", href=True)
        )
        if not has_next:
            break

        page += 1
        time.sleep(WAIT_SEC)

    return shop_urls


def geocode_gsi(address):
    if not address:
        return None, None
    # 郵便番号と「〇〇近く」などの曖昧表記を軽く整形
    clean = re.sub(r"^〒?\d{3}-?\d{4}\s*", "", address).strip()
    url = f"https://msearch.gsi.go.jp/address-search/AddressSearch?q={quote(clean)}"
    try:
        res = session.get(url, timeout=10)
        res.raise_for_status()
        data = res.json()
        if data:
            lng, lat = data[0]["geometry"]["coordinates"]
            return lat, lng
    except Exception as e:
        print(f"ジオコーディングエラー ({clean}): {e}")
    return None, None


def parse_shop_detail(url, area_name):
    soup = fetch_soup(url)
    table = soup.find("table", id="basic_info")
    item = {
        "area": area_name,
        "name": "",
        "address": "",
        "hp": "",
        "url": url,
        "hours": "",
        "holiday": "",
        "tel": "",
        "access": "",
        "parking": "",
        "lat": None,
        "lng": None,
    }
    if not table:
        return item

    key_map = {
        "店舗名": "name",
        "営業時間": "hours",
        "定休日": "holiday",
        "電話番号/FAX": "tel",
        "アクセス": "access",
        "駐車場": "parking",
    }

    for tr in table.find_all("tr"):
        th, td = tr.find("th"), tr.find("td")
        if not th or not td:
            continue
        key = th.get_text(strip=True)
        if key == "ホームページ":
            a = td.find("a", href=True)
            item["hp"] = a["href"].strip() if a else td.get_text(strip=True)
        elif key == "住所":
            addr = re.sub(r"\s+", " ", td.get_text(separator=" ", strip=True))
            item["address"] = re.sub(r"^〒?\d{3}-?\d{4}\s*", "", addr).strip()
        elif key in key_map:
            item[key_map[key]] = re.sub(r"\s+", " ", td.get_text(separator=" ", strip=True))

    lat, lng = geocode_gsi(item["address"])
    item["lat"], item["lng"] = lat, lng
    return item


def main():
    existing = {}
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            for row in json.load(f):
                existing[row["url"]] = row

    updated_list = []
    for area_name, list_url in AREAS.items():
        print(f"=== {area_name} 一覧取得 ===")
        urls = collect_shop_urls(list_url)
        print(f"{area_name}: {len(urls)}件")

        for i, url in enumerate(urls, 1):
            if url in existing:
                updated_list.append(existing[url])
                continue

            print(f"[新規] {area_name} ({i}/{len(urls)}) {url}")
            try:
                item = parse_shop_detail(url, area_name)
                updated_list.append(item)
            except Exception as e:
                print(f"詳細取得エラー {url}: {e}")
            time.sleep(WAIT_SEC)

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(updated_list, f, ensure_ascii=False, indent=2)
    print(f"完了: 合計 {len(updated_list)}件")


if __name__ == "__main__":
    main()
