#!/usr/bin/env python3
"""
高岡市のイベント情報を自動収集して spots.json を更新するスクリプト
対象: とやまイベント予定帳（高岡市）
収集方式: HTMLテキストパース（サイト構造変更に強い）
"""

import json
import os
import re
import uuid
from datetime import datetime, timedelta
from urllib.parse import quote
import requests
from bs4 import BeautifulSoup

# ============================================
# 設定
# ============================================
MUNICIPALITY_CODE = "16202"
SOURCE_URL = "https://toyama-brand.jp/area/takaoka/"
SPOTS_FILE = os.path.join("data", "spots.json")
GEOCACHE_FILE = os.path.join("data", ".geocache.json")

# ============================================
# 既知の施設名 → 住所・緯度経度マッピング
# ============================================
KNOWN_VENUES = {
    "イオンモール高岡": {
        "address": "富山県高岡市下牧岡133番地",
        "location": {"lat": 36.7308, "lng": 137.0115}
    },
    "御旅屋セリオ": {
        "address": "富山県高岡市御旅屋町",
        "location": {"lat": 36.7545, "lng": 137.0125}
    },
    "高岡市生涯学習センターホール": {
        "address": "富山県高岡市",
        "location": {"lat": 36.7541, "lng": 137.0123}
    },
    "高岡市美術館": {
        "address": "富山県高岡市東上関1-1-30",
        "location": {"lat": 36.7361, "lng": 137.0178}
    },
    "富山県高岡文化ホール": {
        "address": "富山県高岡市広上町",
        "location": {"lat": 36.7520, "lng": 137.0150}
    },
    "高岡市立博物館": {
        "address": "富山県高岡市金屋町",
        "location": {"lat": 36.7380, "lng": 137.0150}
    },
    "高岡おとぎの森公園": {
        "address": "富山県高岡市木舟町",
        "location": {"lat": 36.7450, "lng": 137.0250}
    },
    "高岡古城公園": {
        "address": "富山県高岡市古城町",
        "location": {"lat": 36.7550, "lng": 137.0100}
    },
    "高岡市中心商店街": {
        "address": "富山県高岡市中心市街地",
        "location": {"lat": 36.7541, "lng": 137.0123}
    },
    "クルン高岡": {
        "address": "富山県高岡市駅南町",
        "location": {"lat": 36.7410, "lng": 137.0150}
    },
    "二上射水神社": {
        "address": "富山県高岡市二上町",
        "location": {"lat": 36.7700, "lng": 137.0100}
    },
    "氣多神社": {
        "address": "富山県高岡市氣多町",
        "location": {"lat": 36.7650, "lng": 137.0200}
    },
    "瑞龍寺": {
        "address": "富山県高岡市関野",
        "location": {"lat": 36.7350, "lng": 137.0100}
    },
    "伏木港": {
        "address": "富山県高岡市伏木町",
        "location": {"lat": 36.7900, "lng": 137.0500}
    },
    "ミュゼふくおかカメラ館": {
        "address": "富山県高岡市福岡町",
        "location": {"lat": 36.7600, "lng": 137.0000}
    },
    "高岡市万葉歴史館": {
        "address": "富山県高岡市金屋町",
        "location": {"lat": 36.7380, "lng": 137.0150}
    },
    "オタヤ子ども広場": {
        "address": "富山県高岡市御旅屋町 御旅屋セリオ3F",
        "location": {"lat": 36.7545, "lng": 137.0125}
    },
}

# ============================================
# ジオコーディングキャッシュ
# ============================================
def load_geocache():
    if os.path.exists(GEOCACHE_FILE):
        try:
            with open(GEOCACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_geocache(cache):
    os.makedirs(os.path.dirname(GEOCACHE_FILE), exist_ok=True)
    with open(GEOCACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)

def geocode_address(address):
    """住所から度経度を取得（キャッシュ付き）"""
    cache = load_geocache()
    if address in cache:
        return cache[address]

    try:
        url = f"https://msearch.gsi.go.jp/address-search/AddressSearch?q={quote(address)}"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        if data and len(data) > 0:
            coords = data[0].get("geometry", {}).get("coordinates", [137.0123, 36.7541])
            result = {"lat": coords[1], "lng": coords[0]}
            cache[address] = result
            save_geocache(cache)
            return result
    except Exception as e:
        print(f"  ジオコーディング失敗: {address} - {e}")

    return None

def get_location(venue_name):
    """施設名から位置情報を取得"""
    # 既知の施設名で検索
    for known_name, info in KNOWN_VENUES.items():
        if known_name in venue_name or venue_name in known_name:
            return info["address"], info["location"]

    # 施設名でジオコーディング
    loc = geocode_address(venue_name)
    if loc:
        return venue_name, loc

    # デフォルト
    return "富山県高岡市", {"lat": 36.7541, "lng": 137.0123}

# ============================================
# 決定論的UUID生成
# ============================================
def generate_deterministic_id(municipality_code, category, name, valid_from):
    namespace = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
    key = f"{municipality_code}:{category}:{name}:{valid_from}"
    return str(uuid.uuid5(namespace, key))

# ============================================
# 日付パース
# ============================================
def parse_date_range(date_str, year=2026):
    """日付文字列をパースして valid_from, valid_until を返す"""
    date_str = date_str.strip().replace("\u3000", " ")

    # 範囲: "12/4金〜 12/25金" または "12/4金〜12/25金"
    range_pattern = r"(\d{1,2})/(\d{1,2}).*?〜.*? (\d{1,2})/(\d{1,2})"
    range_match = re.search(range_pattern, date_str)
    if range_match:
        m1, d1, m2, d2 = map(int, range_match.groups())
        y2 = year + 1 if m2 < m1 else year
        valid_from = f"{year}-{m1:02d}-{d1:02d}T00:00:00"
        valid_until = f"{y2}-{m2:02d}-{d2:02d}T23:59:59"
        return valid_from, valid_until

    # 単日: "12/5土"
    single_pattern = r"(\d{1,2})/(\d{1,2})"
    single_match = re.search(single_pattern, date_str)
    if single_match:
        m, d = map(int, single_match.groups())
        valid_from = f"{year}-{m:02d}-{d:02d}T00:00:00"
        valid_until = f"{year}-{m:02d}-{d:02d}T23:59:59"
        return valid_from, valid_until

    # デフォルト: 今日から7日間
    today = datetime.now()
    valid_from = today.strftime("%Y-%m-%dT00:00:00")
    valid_until = (today + timedelta(days=7)).strftime("%Y-%m-%dT23:59:59")
    return valid_from, valid_until

# ============================================
# イベント収集（テキストパース方式）
# ============================================
def fetch_events():
    """Webからイベント情報を収集（テキストベースパース）"""
    events = []

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        print(f"  取得中: {SOURCE_URL}")
        resp = requests.get(SOURCE_URL, headers=headers, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        # ページ全体のテキストを取得
        text = soup.get_text("\n")
        lines = [line.strip() for line in text.split("\n") if line.strip()]

        print(f"  ページ行数: {len(lines)}")

        # とやまイベント予定帳のパターンでイベントを抽出
        # パターン: 日付行 → イベント名 → 会場 → カテゴリ
        i = 0
        while i < len(lines):
            line = lines[i]

            # 日付パターンを検出（例: "12/4金〜 12/25金" または "12/5"）
            date_match = re.search(r"\d{1,2}/\d{1,2}[月火水木金土日]?", line)

            if date_match and ("〜" in line or len(line) < 15):
                date_str = line
                # 次の行をイベント名として取得
                if i + 1 < len(lines):
                    event_line = lines[i + 1]
                    # イベント名から不要な文字を除去
                    event_name = event_line.split("【")[0].split("(")[0].strip()

                    # 会場名を推定（次の行または既知の施設名を含むか）
                    venue = "高岡市"
                    for j in range(i + 1, min(i + 4, len(lines))):
                        check_line = lines[j]
                        for known in KNOWN_VENUES.keys():
                            if known in check_line:
                                venue = known
                                break
                        if venue != "高岡市":
                            break

                    # カテリ判定
                    category = "event"
                    cat_keywords = {
                        "childcare": ["子ども", "子育て", "親子", "0歳", "保育", "こども", "子供"],
                        "life": ["文化", "展示", "作品展", "マルシェ", "コンサート", "音楽"],
                        "disaster": ["防災", "避難", "地震", "災害"],
                    }
                    for cat, keywords in cat_keywords.items():
                        for kw in keywords:
                            if kw in event_line or kw in date_str:
                                category = cat
                                break

                    valid_from, valid_until = parse_date_range(date_str)
                    address, location = get_location(venue)

                    # イベント名が有効かチェック
                    if len(event_name) > 3 and not event_name.startswith("http"):
                        event = {
                            "id": generate_deterministic_id(MUNICIPALITY_CODE, category, event_name, valid_from),
                            "municipality_code": MUNICIPALITY_CODE,
                            "category": category,
                            "name": event_name,
                            "description": f"{venue}で開催。{date_str}",
                            "address": address,
                            "location": location,
                            "phone": None,
                            "valid_from": valid_from,
                            "valid_until": valid_until,
                            "is_sponsored": False,
                            "source_url": SOURCE_URL,
                        }
                        events.append(event)
                        print(f"  + [{category}] {event_name} ({date_str})")

                    i += 2  # 日付行+イベント名行をスキップ
                    continue

            i += 1

        print(f"  抽出イベント数: {len(events)}")

        # イベントが0件の場合は警告
        if len(events) == 0:
            print("  警告: イベントを取得できませんでした。サイト構造が変更された可能性があります。")

    except Exception as e:
        print(f"  イベント取得エラー: {e}")

    return events

# ============================================
# spots.json の読み書き
# ============================================
def load_existing_spots():
    if not os.path.exists(SPOTS_FILE):
        return {"spots": []}
    try:
        with open(SPOTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and "spots" in data:
                return data
            elif isinstance(data, list):
                return {"spots": data}
    except Exception as e:
        print(f"  spots.json読み込みエラー: {e}")
    return {"spots": []}

def save_spots(data):
    os.makedirs(os.path.dirname(SPOTS_FILE), exist_ok=True)
    with open(SPOTS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ============================================
# メイン処理
# ============================================
def main():
    print("=" * 50)
    print("高岡市イベント自動収集開始")
    print(f"対象: {SOURCE_URL}")
    print("=" * 50)

    # 既存データを読み込み
    data = load_existing_spots()
    existing_ids = {s["id"] for s in data["spots"]}
    print(f"\n既存スポット数: {len(existing_ids)}")

    # イベントを収集
    new_events = fetch_events()
    added = 0
    skipped = 0

    print(f"\n--- 重複チェック ---")
    for event in new_events:
        if event["id"] not in existing_ids:
            data["spots"].append(event)
            existing_ids.add(event["id"])
            added += 1
        else:
            skipped += 1
            print(f"  = スキップ（重複）: {event['name']}")

    # 保存
    save_spots(data)
    print(f"\n{'=' * 50}")
    print("収集完了")
    print(f"  新規追加: {added}件")
    print(f"  重複スキップ: {skipped}件")
    print(f"  合計スポット数: {len(data['spots'])}件")
    print(f"{'=' * 50}")

if __name__ == "__main__":
    main()
