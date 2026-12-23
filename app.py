import json
import math
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.lifecycle import (
    JST as LIFECYCLE_JST,
    datetime_milliseconds,
    is_expired,
)


# ============================================
# ページ設定
# ============================================
st.set_page_config(
    page_title="まちナビ · 高岡",
    page_icon="🗾",
    layout="wide",
    initial_sidebar_state="collapsed",
)

BASE_DIR = Path(__file__).resolve().parent
JST = ZoneInfo("Asia/Tokyo")


# ============================================
# Streamlit側の余白・スクロールをなくす
# ※内部UI側でリスト・詳細のスクロールを制御
# ============================================
st.markdown(
    """
    <style>
    html, body {
        margin: 0;
        overflow: hidden !important;
    }

    [data-testid="stHeader"] {
        display: none;
    }

    [data-testid="stAppViewContainer"],
    [data-testid="stMain"] {
        height: 100dvh;
        overflow: hidden !important;
    }

    .block-container {
        max-width: 100% !important;
        padding: 0 !important;
    }

    .st-key-machinavi {
        margin: 0 !important;
        padding: 0 !important;
    }

    .st-key-machinavi iframe {
        display: block;
        width: 100% !important;
        height: 100dvh !important;
        border: 0 !important;
    }

    footer {
        display: none;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================
# データ読み込み
# ============================================
@st.cache_data(ttl=300)
def load_spots():
    paths = [
        BASE_DIR / "data" / "spots.json",
        BASE_DIR / "spots.json",
    ]
    errors = []

    for path in paths:
        if not path.exists():
            continue

        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)

            if isinstance(data, dict):
                data = data.get("spots")

            if not isinstance(data, list):
                errors.append(f"{path.name} のデータ形式を確認してください。")
                continue

            records = [item for item in data if isinstance(item, dict)]

            warning = ""
            if len(records) != len(data):
                warning = "一部のデータは形式が不正なため表示していません。"

            return records, warning

        except (OSError, ValueError):
            errors.append(f"{path.name} を読み込めませんでした。")

    warning = (
        " ".join(errors)
        if errors
        else "data/spots.json または spots.json を配置してください。"
    )
    return [], warning


def text(value):
    return "" if value is None else str(value)


def safe_source_url(value):
    """外部リンクして使えるHTTP/HTTPSのURLだけを渡す。"""
    if not isinstance(value, str):
        return ""

    url = value.strip()

    if not url or any(ord(char) < 32 for char in url):
        return ""

    try:
        parsed = urlsplit(url)

        if (
            parsed.scheme.lower() in {"http", "https"}
            and parsed.hostname
            and not parsed.username
            and not parsed.password
        ):
            return url

    except ValueError:
        pass

    return ""


def valid_coordinates(location):
    """不正な座標をデフォルト位置に置き換えず、位置なしとして扱う。"""
    if not isinstance(location, dict):
        return None, None

    try:
        raw_lat = location.get("lat")
        raw_lng = location.get("lng")

        if isinstance(raw_lat, bool) or isinstance(raw_lng, bool):
            return None, None

        lat = float(raw_lat)
        lng = float(raw_lng)

        if (
            math.isfinite(lat)
            and math.isfinite(lng)
            and -90 <= lat <= 90
            and -180 <= lng <= 180
        ):
            return lat, lng

    except (TypeError, ValueError):
        pass

    return None, None


VENUE_COORDINATES = {
    "イオンモール高岡": {"lat": 36.723892, "lng": 137.017341},
    "ミュゼふくおかカメラ館": {"lat": 36.711472, "lng": 136.929806},
    "高岡市美術館": {"lat": 36.7512639, "lng": 137.026615},
    "富山県高岡文化ホール": {"lat": 36.750398, "lng": 137.028452},
    "富山県高岡文化ホール 大ホール": {"lat": 36.750398, "lng": 137.028452},
    "高岡市文化ホール": {"lat": 36.750398, "lng": 137.028452},
    "高岡市": {"lat": 36.7405, "lng": 137.0163},
    "高岡古城公園": {"lat": 36.755, "lng": 137.02},
}


def coordinates_for_spot(spot):
    location = spot.get("location")
    lat, lng = valid_coordinates(location)
    if lat is not None:
        return lat, lng

    venue = text(spot.get("venue")).strip()
    address = text(spot.get("address")).strip()

    for venue_name, coordinates in VENUE_COORDINATES.items():
        if venue_name in venue or venue_name in address:
            return coordinates["lat"], coordinates["lng"]

    if "下伏間江383" in address:
        return VENUE_COORDINATES["イオンモール高岡"]["lat"], VENUE_COORDINATES["イオンモール高岡"]["lng"]
    if "中川1-1-30" in address or "中川一丁目1番30号" in address:
        return VENUE_COORDINATES["高岡市美術館"]["lat"], VENUE_COORDINATES["高岡市美術館"]["lng"]
    if "中川園町13-1" in address:
        return VENUE_COORDINATES["富山県高岡文化ホール"]["lat"], VENUE_COORDINATES["富山県高岡文化ホール"]["lng"]

    return None, None


def date_to_ms(value, *, end_of_day=False):
    """
    タイムゾーンなしの日時は日本時間として扱う。
    終了日が日付だけの場合は、その日の終わりまで有効。
    """
    return datetime_milliseconds(value, end_of_day=end_of_day)


spots, warning = load_spots()

normalized = []
server_now = datetime.now(LIFECYCLE_JST)

for index, spot in enumerate(spots):
    if is_expired(spot, server_now):
        continue

    lat, lng = coordinates_for_spot(spot)

    normalized.append(
        {
            # 元データのIDが重複・未設定でもUIが壊れない内部ID
            "id": f"spot-{index}",
            "municipality_code": text(spot.get("municipality_code")),
            "name": text(spot.get("name")).strip() or "名称未設定",
            "category": text(spot.get("category")).strip(),
            "address": text(spot.get("address")),
            "description": text(spot.get("description")),
            "phone": text(spot.get("phone")),
            "source_url": safe_source_url(spot.get("source_url")),
            "lat": lat,
            "lng": lng,
            "fromMs": date_to_ms(spot.get("valid_from")),
            "untilMs": date_to_ms(
                spot.get("valid_until"),
                end_of_day=True,
            ),
        }
    )

try:
    with (BASE_DIR / "data" / "municipalities.json").open("r", encoding="utf-8") as f:
        municipality_config = json.load(f)
except (OSError, ValueError, json.JSONDecodeError):
    municipality_config = {"default": "takaoka", "municipalities": []}

municipality_items = municipality_config.get("municipalities", [])
municipality_regions = {}

for municipality in municipality_items:
    if not isinstance(municipality, dict):
        continue

    key = municipality.get("key")
    boundary_file = municipality.get("boundaryFile")
    boundary = None

    if key and boundary_file:
        try:
            with (BASE_DIR / boundary_file).open("r", encoding="utf-8") as f:
                boundary = json.load(f)
        except (OSError, ValueError):
            pass

    municipality_regions[key] = {
        "boundary": boundary,
        "center": municipality.get("center"),
        "bounds": municipality.get("bounds"),
    }

payload = {
    "spots": normalized,
    "warning": warning,
    "municipalities": municipality_config,
    "regions": municipality_regions,
}

# </script> 等によるHTMLへの割り込みを防ぐ
payload_json = (
    json.dumps(payload, ensure_ascii=False, allow_nan=False)
    .replace("<", "\u003c")
    .replace(">", "\u003e")
    .replace("&", "\u0026")
    .replace(" ", "\u2028")
    .replace(" ", "\u2029")
)

ui_path = BASE_DIR / "ui.html"

if not ui_path.exists():
    st.error("app.py と同じ場所に ui.html を配置してください。")
    st.stop()

html = ui_path.read_text(encoding="utf-8")
html = html.replace("__APP_DATA__", payload_json)

with st.container(key="machinavi"):
    components.html(
        html,
        height=900,  # 実際の高さはCSSの100dvhで追従
        scrolling=False,
    )
