import json
import math
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

import streamlit as st
import streamlit.components.v1 as components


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
@st.cache_data(ttl=60)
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


def date_to_ms(value, *, end_of_day=False):
    """
    タイムゾーンなしの日時は日本時間として扱う。
    終了日が日付だけの場合は、その日の終わりまで有効。
    """
    if not value:
        return None

    try:
        raw = str(value).strip()

        if len(raw) == 10:
            day = datetime.strptime(raw, "%Y-%m-%d").date()
            clock = time.max if end_of_day else time.min
            dt = datetime.combine(day, clock, tzinfo=JST)
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=JST)

        return int(dt.timestamp() * 1000)

    except (ValueError, TypeError, OverflowError, OSError):
        return None


spots, warning = load_spots()

normalized = []

for index, spot in enumerate(spots):
    lat, lng = valid_coordinates(spot.get("location"))

    normalized.append(
        {
            # 元データのIDが重複・未設定でもUIが壊れない内部ID
            "id": f"spot-{index}",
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

payload = {
    "spots": normalized,
    "warning": warning,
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
