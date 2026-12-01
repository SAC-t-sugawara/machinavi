#!/usr/bin/env python3
"""
イベント自動収集スクリプト
高岡市のイベント情報をWebから収集し、data/spots.json を更新する

使い方:
    ローカル: python scripts/collect_events.py
    GitHub Actions: .github/workflows/collect_events.yml から自動実行

処理の流れ:
    1. 既存の spots.json を読み込む
    2. 各イベントソース（市HP・観光協会等）をスクレイピング
    3. 新しいイベントを抽出・構造化
    4. 住所を緯度経度に変換（ジオコーディング・キャッシュ付き）
    5. 決定論的IDで既存データとマージ（重複排除）
    6. spots.json に書き戻す
"""

import json
import os
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path

# 必要に応じてインストール:
# pip install requests beautifulsoup4
# try:
#     import requests
#     from bs4 import BeautifulSoup
# except ImportError:
#     print("⚠️ requests / beautifulsoup4 が未インストールです。")
#     print("   pip install requests beautifulsoup4")
#     requests = None
#     BeautifulSoup = None


# ============================================================
# 設定
# ============================================================
DATA_PATH = Path(__file__).parent.parent / "data" / "spots.json"
CACHE_PATH = Path(__file__).parent.parent / "data" / ".geocache.json"

# 決定論的ID生成用のネームスペース
NAMESPACE = uuid.UUID('6ba7b810-9dad-11d1-80b4-00c04fd430c8')

# 高岡市の自治体コード
MUNICIPALITY_CODE = "16202"


def make_id(category: str, name: str, valid_from: str) -> str:
    """同じイベントはいつも同じIDになる"""
    raw = f"{MUNICIPALITY_CODE}:{category}:{name}:{valid_from}"
    return str(uuid.uuid5(NAMESPACE, raw))


def load_json(path: Path) -> dict:
    """JSONファイルを読み込む"""
    if not path.exists():
        return {"spots": [], "generated_at": datetime.now().isoformat(), "municipality": {"code": MUNICIPALITY_CODE, "name": "高岡市"}}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(data: dict, path: Path):
    """JSONファイルを保存する"""
    data["generated_at"] = datetime.now().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"✅ {path} に保存しました（{len(data['spots'])}件）")


# ============================================================
# ジオコーディング（住所→緯度経度）+ ローカルキャッシュ
# ============================================================
def load_geocache() -> dict:
    """住所→緯度経度のキャッシュを読み込む"""
    if CACHE_PATH.exists():
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_geocache(cache: dict):
    """キャッシュを保存する"""
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def geocode_address(address: str) -> dict:
    """
    住所を緯度経度に変換する
    キャッシュがあれば即返す。なければAPIを叩く。

    実装時は以下のいずれかを使用:
    - Geolonia API（無料・日本高精度）: https://geolonia.github.io/api/
    - 国土地理院API（無料）: https://msearch.gsi.go.jp/address-search/AddressSearch

    今はダミー実装（高岡市中心部付近を返す）
    """
    cache = load_geocache()

    # キャッシュヒット
    if address in cache:
        print(f"  📦 キャッシュヒット: {address}")
        return cache[address]

    # TODO: 実際のAPI呼び出しをここに実装
    # 例（国土地理院API）:
    # import requests
    # url = "https://msearch.gsi.go.jp/address-search/AddressSearch"
    # res = requests.get(url, params={"q": address})
    # data = res.json()
    # if data:
    #     lon, lat = data[0]["geometry"]["coordinates"]
    #     result = {"lat": lat, "lng": lon}

    # ダミー: 高岡市中心部付近にランダムオフセット
    import random
    base_lat, base_lng = 36.7541, 137.0255
    result = {
        "lat": round(base_lat + random.uniform(-0.02, 0.02), 4),
        "lng": round(base_lng + random.uniform(-0.02, 0.02), 4)
    }

    # キャッシュに保存
    cache[address] = result
    save_geocache(cache)
    print(f"  🌐 ジオコーディング完了: {address} → {result}")
    return result


# ============================================================
# イベント収集（スクレイピング）
# ============================================================
def fetch_takaoka_events() -> list:
    """
    高岡市のイベント情報を収集する

    実装時は以下のサイトから取得:
    - 高岡市観光協会: https://www.takaoka-kanko.jp/
    - 高岡市HP イベントカレンダー: https://www.city.takaoka.toyama.jp/
    - 高岡市商工会議所: https://www.takaoka-cci.jp/

    今はダミーデータを返す（実装の骨格）
    """
    print("🔍 高岡市のイベント情報を収集中...")

    # TODO: 実際のスクレイピングをここに実装
    # 例:
    # import requests
    # from bs4 import BeautifulSoup
    # url = "https://www.takaoka-kanko.jp/event/"
    # res = requests.get(url, timeout=30)
    # soup = BeautifulSoup(res.text, "html.parser")
    # events = []
    # for item in soup.select(".event-item"):
    #     name = item.select_one(".event-title").text.strip()
    #     ...

    # ダミー: 来週のイベントを2件生成
    today = datetime.now()
    next_saturday = today + timedelta(days=(5 - today.weekday()) % 7)

    dummy_events = [
        {
            "name": f"高岡駅前マルシェ ({next_saturday.strftime('%m/%d')})",
            "description": "地元野菜・手工芸品の販売。子供連れOK。",
            "address": "富山県高岡市駅前通り",
            "phone": "0766-22-3333",
            "valid_from": next_saturday.replace(hour=10, minute=0).isoformat(),
            "valid_until": next_saturday.replace(hour=15, minute=0).isoformat(),
            "source_url": "https://takaoka-event.jp/marche"
        },
        {
            "name": "高岡市市民文化会館 特別展",
            "description": "高岡銅器の歴史と現代作家展。入場無料。",
            "address": "富山県高岡市定塱町",
            "phone": None,
            "valid_from": today.replace(hour=9, minute=0).isoformat(),
            "valid_until": (today + timedelta(days=14)).replace(hour=17, minute=0).isoformat(),
            "source_url": "https://www.city.takaoka.toyama.jp/culture"
        }
    ]

    print(f"  📋 {len(dummy_events)}件のイベントを発見")
    return dummy_events


def event_to_spot(event: dict) -> dict:
    """イベント辞書を spots.json のスキーマに変換する"""
    location = geocode_address(event["address"])

    return {
        "id": make_id("event", event["name"], event["valid_from"]),
        "municipality_code": MUNICIPALITY_CODE,
        "category": "event",
        "name": event["name"],
        "description": event["description"],
        "address": event["address"],
        "location": location,
        "phone": event.get("phone"),
        "valid_from": event["valid_from"],
        "valid_until": event["valid_until"],
        "is_sponsored": False,
        "source_url": event["source_url"]
    }


# ============================================================
# メイン処理
# ============================================================
def main():
    print("=" * 55)
    print("まちナビ · イベント自動収集スクリプト")
    print(f"実行時刻: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 55)

    # 1. 既存データを読み込む
    data = load_json(DATA_PATH)
    existing_spots = data.get("spots", [])
    print(f"📂 既存データ: {len(existing_spots)}件")

    # 2. 既存のイベントIDをセット化（重複判定用）
    existing_ids = {spot["id"] for spot in existing_spots}

    # 3. イベントを収集
    raw_events = fetch_takaoka_events()

    # 4. スポット形式に変換・マージ
    new_count = 0
    for event in raw_events:
        spot = event_to_spot(event)
        if spot["id"] not in existing_ids:
            existing_spots.append(spot)
            existing_spots.append(spot)
            new_count += 1
            print(f"  ✨ 新規追加: {spot['name']}")
        else:
            print(f"  ⏭️ スキップ（重複）: {spot['name']}")

    # 5. 有効期限切れのイベントを削除（オプション）
    now = datetime.now().isoformat()
    before_count = len(existing_spots)
    # valid_until が過去のイベントを非表示（削除しないで is_expired フラグを付ける選択肢もあり）
    # ここではそのまま保（履歴として残す）

    # 6. 保存
    data["spots"] = existing_spots
    save_json(data, DATA_PATH)

    print(f"\n📊 収集結果:")
    print(f"  新規追加: {new_count}件")
    print(f"  合計: {len(existing_spots)}件")
    print(f"\n🚀 GitHub Actions が自動的にコミット・プッシュします")
    print(f"   → Streamlit Cloud が再デプロイされます")


if __name__ == "__main__":
    main()
