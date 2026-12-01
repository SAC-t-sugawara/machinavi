import streamlit as st
import json
import pydeck as pdk
import os
from datetime import datetime

# ============================================
# ページ設定
# ============================================
st.set_page_config(
    page_title="まちナビ · 高岡市",
    page_icon="🗾",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ============================================
# カスタムCSS
# ============================================
st.markdown("""
<style>
stButton > button {
    width: 100%;
    border-radius: 20px;
    font-size: 0.85rem;
    padding: 0.25rem 0.5rem;
    white-space: nowrap;
    min-height: 2.2rem;
}
[data-testid="stHorizontalBlock"] {
    gap: 0.4rem !important;
}
.block-container {
    padding-top: 1rem;
    padding-bottom: 1rem;
    max-width: 100%;
}
/* リストカードのホバー効果 */
.list-card {
    border: 1px solid #e5e7eb;
    border-radius: 12px;
    padding: 12px;
    margin-bottom: 8px;
    background: #fafafa;
    cursor: pointer;
    transition: all 0.2s;
}
.list-card:hover {
    border-color: #3b82f6;
    background: #eff6ff;
    transform: translateX(4px);
}
.list-card.active {
    border-color: #3b82f6;
    background: #dbeafe;
    border-width: 2px;
}
/* リストエリアのスクロール */
.list-container {
    max-height: 600px;
    overflow-y: auto;
    padding-right: 8px;
}
/* 日付バッジ */
.date-badge {
    display: inline-block;
    background: #fee2e2;
    color: #991b1b;
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 0.75em;
    font-weight: 600;
    margin-right: 4px;
}
.date-badge.ongoing {
    background: #dcfce7;
    color: #166534;
}
</style>
""", unsafe_allow_html=True)

# ============================================
# カテゴリ定義
# ============================================
CATEGORIES = {
    "all":       {"label": "すべて",   "icon": "📋", "pin": "📍", "color": [128, 128, 128]},
    "event":     {"label": "イベント", "icon": "🎪", "pin": "🎪", "color": [234,  88,  72]},
    "childcare": {"label": "子育て",   "icon": "🍼", "pin": "🍼", "color": [ 59, 130, 246]},
    "life":      {"label": "暮らし",   "icon": "🏠", "pin": "🏠", "color": [ 34, 197,  94]},
    "disaster":  {"label": "災",     "icon": "🚨", "pin": "🚨", "color": [239,  68,  68]},
}

def get_color(category: str) -> list:
    return CATEGORIES.get(category, CATEGORIES["all"])["color"]

def get_pin(category: str) -> str:
    return CATEGORIES.get(category, CATEGORIES["all"])["pin"]

# ============================================
# データ読み込み
# ============================================
@st.cache_data
def load_spots():
    paths_to_try = [os.path.join("data", "spots.json"), "spots.json"]
    for p in paths_to_try:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict) and "spots" in data:
                        return data["spots"]
                    elif isinstance(data, list):
                        return data
            except Exception:
                pass
    return []

spots = load_spots()

# ============================================
# 日付整形
# ============================================
def format_date_range(valid_from, valid_until):
    """ISO日付を「12/5(土)〜12/6(日)」形式に変換"""
    if not valid_from or not valid_until:
        return "日時未定"
    try:
        d1 = datetime.fromisoformat(valid_from.replace("Z", "+00:00").replace("+00:00", ""))
        d2 = datetime.fromisoformat(valid_until.replace("Z", "+00:00").replace("+00:00", ""))
        wd = ["月", "火", "水", "木", "金", "土", "日"]
        s1 = f"{d1.month}/{d1.day}({wd[d1.weekday()]}"
        s2 = f"{d2.month}/{d2.day}({wd[d2.weekday()]}"
        if d1.date() == d2.date():
            return s1 + ")"
        return f"{s1})〜{s2})"
    except Exception:
        return "日時未定"

def is_ongoing(valid_from, valid_until):
    """現在開催中かチェック"""
    try:
        now = datetime.now()
        d1 = datetime.fromisoformat(valid_from.replace("Z", "+00:00").replace("+00:00", ""))
        d2 = datetime.fromisoformat(valid_until.replace("Z", "+00:00").replace("+00:00", ""))
        return d1 <= now <= d2
    except Exception:
        return False

# ============================================
# ヘッダー
# ============================================
st.title("🗾 まちナビ · 高岡")
st.caption("日常の「どこ行く？」を解決する地域イベント＆生活インフラマップ")
st.caption(f"📊 読み込み済みータ: {len(spots)}件")

# ============================================
# カテゴリフィルター
# ============================================
st.subheader("カテゴリで絞り込み:")
cols = st.columns(5)
selected_category = "all"
for i, (key, info) in enumerate(CATEGORIES.items()):
    with cols[i]:
        if st.button(f"{info['icon']} {info['label']}", key=f"cat_{key}", use_container_width=True):
            selected_category = key

if selected_category == "all":
    filtered = spots
else:
    filtered = [s for s in spots if s.get("category") == selected_category]

# ============================================
# 現在地
# ============================================
loc_html = """
<script>
(function(){
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
        function(pos) {
            const data = {lat: pos.coords.latitude, lng: pos.coords.longitude};
            window.parent.postMessage({type: "streamlit:setComponentValue", value: data}, "*");
        },
        function() {
            window.parent.postMessage({type: "streamlit:setComponentValue", value: null}, "*");
        }
    );
})();
</script>
"""
import streamlit.components.v1 as components
loc_result = components.html(loc_html, height=0)

if "user_location" not in st.session_state:
    st.session_state.user_location = None
if "selected_spot" not in st.session_state:
    st.session_state.selected_spot = None

if st.button("📍 現在地を中心に", use_container_width=False, type="secondary"):
    st.session_state.recenter = True
    st.rerun()

# ============================================
# 地図中心の決定（選択アイテム or 現在地 or デフォルト）
# ============================================
DEFAULT_LAT, DEFAULT_LNG, ZOOM = 36.7541, 137.0123, 12
center_lat, center_lng, zoom = DEFAULT_LAT, DEFAULT_LNG, ZOOM

# リストで選択された場合
if st.session_state.get("selected_spot"):
    loc = st.session_state.selected_spot.get("location", {})
    center_lat = loc.get("lat", DEFAULT_LAT)
    center_lng = loc.get("lng", DEFAULT_LNG)
    zoom = 15
# 現在地ボタンが押された場合
elif st.session_state.get("recenter"):
    if loc_result and isinstance(loc_result, dict) and loc_result.get("lat"):
        center_lat = loc_result["lat"]
        center_lng = loc_result["lng"]
        zoom = 14
        st.session_state.user_location = loc_result
        st.session_state.recenter = False
        st.success(f"現在地を取得しました: {center_lat:.4f}, {center_lng:.4f}")
    else:
        st.warning("位置情報を取得できませんでした。ブラウザの位置情報許可を確認してください。")
        st.session_state.recenter = False

# ============================================
# レイヤーデータ
# ============================================
layer_data = []
for s in filtered:
    loc = s.get("location", {})
    cat = s.get("category", "")
    c = get_color(cat)
    is_sel = st.session_state.selected_spot and st.session_state.selected_spot.get("id") == s.get("id")
    layer_data.append({
        "lat": loc.get("lat", DEFAULT_LAT),
        "lng": loc.get("lng", DEFAULT_LNG),
        "name": s.get("name", ""),
        "category": cat,
        "category_label": CATEGORIES.get(cat, {}).get("label", ""),
        "pin": get_pin(cat),
        "address": s.get("address", ""),
        "phone": s.get("phone", "") or "-",
        "description": s.get("description", "")[:80] + "..." if len(s.get("description", "")) > 80 else s.get("description", ""),
        "date_range": format_date_range(s.get("valid_from"), s.get("valid_until")),
        "ongoing": is_ongoing(s.get("valid_from"), s.get("valid_until")),
        "color_r": c[0], "color_g": c[1], "color_b": c[2],
        "radius": 18 if is_sel else 14,  # 選択中は大きく
        "stroke_w": 3 if is_sel else 2,  # 選択中は枠太く
    })

# ============================================
# メイン: 2カラム（左: 地図, 右: リスト）
# ============================================
left_col, right_col = st.columns([3, 2])

# ---------- 左: 地図 ----------
with left_col:
    circle_layer = pdk.Layer(
        "ScatterplotLayer",
        data=layer_data,
        get_position=["lng", "lat"],
        get_fill_color=["color_r", "color_g", "color_b", 230],
        get_line_color=[255, 255, 255],
        line_width_min_pixels="stroke_w",
        radius_min_pixels="radius",
        radius_max_pixels="radius",
        stroked=True,
        filled=True,
        pickable=True,
        opacity=1.0,
    )
    icon_layer = pdk.Layer(
        "TextLayer",
        data=layer_data,
        get_position=["lng", "lat"],
        get_text="pin",
        get_size=11,
        get_color=[255, 255, 255],
        get_text_anchor="middle",
        get_alignment_baseline="center",
        billboard=True,
        pickable=False,
    )
    layers = [circle_layer, icon_layer]

    if st.session_state.user_location:
        ul = st.session_state.user_location
        user_layer = pdk.Layer(
            "ScatterplotLayer",
            data=[{"lat": ul["lat"], "lng": ul["lng"]}],
            get_position=["lng", "lat"],
            get_fill_color=[0, 120, 255, 220],
            get_line_color=[255, 255, 255],
            line_width_min_pixels=2,
            radius_min_pixels=12,
            radius_max_pixels=12,
            stroked=True,
            filled=True,
            pickable=False,
        )
        layers.append(user_layer)

    tooltip = {
        "html": """
        <div style="font-family: -apple-system, sans-serif; padding: 10px; min-width: 200px;">
            <div style="font-size: 1.15em; font-weight: bold; color: #222; margin-bottom: 6px;">
                {pin} {name}
            </div>
            <div style="font-size: 0.8em; color: #666; margin-bottom: 8px;">
                🏷️ {category_label} · 📅 {date_range}
            </div>
            <div style="font-size: 0.9em; color: #444; line-height: 1.5; margin-bottom: 8px;">
                {description}
            </div>
            <div style="font-size: 0.8em; color: #888; line-height: 1.6;">
                📍 {address}<br/>
                📞 {phone}
            </div>
        </div>
        """,
        "style": {
            "backgroundColor": "#fff",
            "borderRadius": "10px",
            "boxShadow": "0 4px 12px rgba(0,0,0,0.15)",
            "border": "none",
        }
    }

    st.pydeck_chart(
        pdk.Deck(
            map_style="road",
            initial_view_state=pdk.ViewState(
                latitude=center_lat,
                longitude=center_lng,
                zoom=zoom,
                pitch=0,
            ),
            layers=layers,
            tooltip=tooltip,
        ),
        use_container_width=True,
    )

# ---------- 右: リスト ----------
with right_col:
    st.markdown(f"### 📍 表示中: {len(filtered)}件")

    if not filtered:
        st.info("該当するスポットがありません。カテゴリフィルターを確認してください。")
    else:
        for s in filtered:
            loc = s.get("location", {})
            lat, lng = loc.get("lat", ""), loc.get("lng", "")
            gmap_url = f"https://www.google.com/maps/search/?api=1&query={lat},{lng}"
            cat_info = CATEGORIES.get(s.get("category", ""), CATEGORIES["all"])
            date_str = format_date_range(s.get("valid_from"), s.get("valid_until"))
            ongoing = is_ongoing(s.get("valid_from"), s.get("valid_until"))
            ongoing_badge = "<span class='date-badge ongoing'>🟢 開催中</span>" if ongoing else ""
            is_selected = st.session_state.selected_spot and st.session_state.selected_spot.get("id") == s.get("id")
            active_class = "active" if is_selected else ""

            # カードクリックで地図中心を移動
            card_key = f"card_{s.get('id', '')}"
            if st.button(
                f"{cat_info['pin']} {s.get('name', '')}",
                key=card_key,
                use_container_width=True,
                type="secondary" if not is_selected else "primary",
            ):
                st.session_state.selected_spot = s
                st.rerun()

            st.markdown(f"""
            <div class="list-card {active_class}">
                <div style="font-size: 0.85em; margin-bottom: 4px;">
                    <span class="date-badge">📅 {date_str}</span>{ongoing_badge}
                </div>
                <div style="font-size: 0.85em; color: #555; margin-bottom: 4px;">
                    🏷️ {cat_info['label']} · 📍 {s.get('address', '')}
                </div>
                <div style="font-size: 0.8em; color: #666;">
                    {s.get('description', '')[:60]}{"..." if len(s.get('description', '')) > 60 else ""}
                </div>
            </div>
            """, unsafe_allow_html=True)

            # 詳細ボタン
            b1, b2 = st.columns(2)
            with b1:
                st.link_button("🗺️ Googleマップ", gmap_url, use_container_width=True)
            with b2:
                if st.button("🔍 詳細を見る", key=f"detail_{s.get('id', '')}", use_container_width=True):
                    st.session_state.selected_spot = s
                    st.rerun()
            st.divider()

# ============================================
# 選択中スポットの詳細パネル（下部）
# ============================================
if st.session_state.selected_spot:
    s = st.session_state.selected_spot
    loc = s.get("location", {})
    lat, lng = loc.get("lat", ""), loc.get("lng", "")
    gmap_url = f"https://www.google.com/maps/search/?api=1&query={lat},{lng}"
    amap_url = f"https://maps.apple.com/?q={lat},{lng}"
    cat_info = CATEGORIES.get(s.get("category", ""), CATEGORIES["all"])
    date_str = format_date_range(s.get("valid_from"), s.get("valid_until"))
    ongoing = is_ongoing(s.get("valid_from"), s.get("valid_until"))
    ongoing_text = "🟢 現在開催中" if ongoing else ""

    st.divider()
    st.markdown(f"## {cat_info['pin']} {s.get('name', '')}")
    if ongoing_text:
        st.success(ongoing_text)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown(f"**🏷️ カテゴリ:** {cat_info['label']}")
    with c2:
        st.markdown(f"**📅 開催期間:** {date_str}")
    with c3:
        st.markdown(f"**📞 電話:** {s.get('phone') or '-'}")

    st.markdown(f"**📍 住所:** {s.get('address', '')}")
    st.markdown(f"**📝 詳細:** {s.get('description', '')}")

    b1, b2, b3 = st.columns(3)
    with b1:
        st.link_button("🗺️ Googleマップで開く", gmap_url, use_container_width=True)
    with b2:
        st.link_button("🍎 Appleマップで開く", amap_url, use_container_width=True)
    with b3:
        if st.button("❌ 閉じる", use_container_width=True):
            st.session_state.selected_spot = None
            st.rerun()

# ============================================
# フッター
# ============================================
st.divider()
st.caption("まちナビ · 高岡市モデル · Phase 1 · Streamlit Cloud無料公開中")
