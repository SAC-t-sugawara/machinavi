import streamlit as st
import json
import pydeck as pdk
import os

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
# カスタムCSS（スマホ対応・メニュー折り返し防止）
# ============================================
st.markdown("""
<style>
/* カテゴリボタンを1行に収める */
stButton > button {
    width: 100%;
    border-radius: 20px;
    font-size: 0.85rem;
    padding: 0.25rem 0.5rem;
    white-space: nowrap;
    min-height: 2.2rem;
}
/* カラム間の隙間を縮小 */
[data-testid="stHorizontalBlock"] {
    gap: 0.4rem !important;
}
.block-container {
    padding-top: 1rem;
    padding-bottom: 1rem;
    max-width: 100%;
}
</style>
""", unsafe_allow_html=True)

# ============================================
# カテゴリ定義（短いラベル）
# ============================================
CATEGORIES = {
    "all":       {"label": "すべて",   "icon": "📋", "pin": "📍", "color": [128, 128, 128]},
    "event":     {"label": "イベント", "icon": "🎪", "pin": "🎪", "color": [234,  88,  72]},
    "childcare": {"label": "子育て",   "icon": "🍼", "pin": "🍼", "color": [ 59, 130, 246]},
    "life":      {"label": "暮らし",   "icon": "🏠", "pin": "🏠", "color": [ 34, 197,  94]},
    "disaster":  {"label": "防災",     "icon": "🚨", "pin": "🚨", "color": [239,  68,  68]},
}

def get_color(category: str) -> list:
    return CATEGORIES.get(category, CATEGORIES["all"])["color"]

def get_pin(category: str) -> str:
    return CATEGORIES.get(category, CATEGORIES["all"])["pin"]

# ============================================
# データ読み込み（spots.json は {"spots": [...]} 形式）
# ============================================
@st.cache_data
def load_spots():
    """spots.json を読み込み、不正なデータを除外"""
    paths_to_try = [os.path.join("data", "spots.json"), "spots.json"]
    raw_data = None

    for p in paths_to_try:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    raw_data = json.load(f)
                break
            except Exception as e:
                st.error(f"JSON読み込みエラー ({p}): {e}")
                return []

    if raw_data is None:
        st.warning("spots.json が見つかりません。")
        return []

    # spots.json は {"spots": [...]} 形式
    if isinstance(raw_data, dict):
        if "spots" in raw_data and isinstance(raw_data["spots"], list):
            raw_list = raw_data["spots"]
        else:
            st.error(f"spots.json の形式が不正です。'spots' キーが見つかりません。")
            return []
    elif isinstance(raw_data, list):
        raw_list = raw_data
    else:
        st.error(f"spots.json の形式が不正です。dict または list が期待されますが {type(raw_data).__name__} が見つかりました。")
        return []

    # 有効なスポットだけを抽出
    valid_spots = []
    for i, item in enumerate(raw_list):
        if not isinstance(item, dict):
            st.warning(f"spots.json [{i}] が辞書ではありません（{type(item).__name__}）。スキップします。")
            continue
        if "name" not in item or "location" not in item:
            st.warning(f"spots.json [{i}] に必須フィールド（name, location）がありません。スキップします。")
            continue
        if not isinstance(item.get("location"), dict):
            st.warning(f"spots.json [{i}] の location が辞書ではありません。スキップします。")
            continue
        valid_spots.append(item)

    return valid_spots

spots = load_spots()

# ============================================
# ヘッダー
# ============================================
st.title("🗾 まちナビ · 高岡")
st.caption("日常の「どこ行く？」を解決する地域イベント＆生活インフラマップ")
st.caption(f"📊 読み込み済みデータ: {len(spots)}件")

# ============================================
# カテゴリフィルター（1行に収める）
# ============================================
st.subheader("カテゴリで絞り込み:")

# 5カラムで均等配置、gap縮小で1行に収める
cols = st.columns(5)
selected_category = "all"

for i, (key, info) in enumerate(CATEGORIES.items()):
    with cols[i]:
        if st.button(f"{info['icon']} {info['label']}", key=f"cat_{key}", use_container_width=True):
            selected_category = key

# フィルタ適用
if selected_category == "all":
    filtered = spots
else:
    filtered = [s for s in spots if s.get("category") == selected_category]

# ============================================
# 現在地取得（JavaScript）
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

# ============================================
# 現在地ボタン
# ============================================
if st.button("📍 現在地を中心に", use_container_width=False, type="secondary"):
    st.session_state.recenter = True
    st.rerun()

# ============================================
# 地図中心・ズームの決定
# ============================================
DEFAULT_LAT = 36.7541
DEFAULT_LNG = 137.0123
center_lat, center_lng, zoom = DEFAULT_LAT, DEFAULT_LNG, 12

if st.session_state.get("recenter"):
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
# レイーデータ準備
# ============================================
layer_data = []
for s in filtered:
    loc = s.get("location", {})
    cat = s.get("category", "")
    c = get_color(cat)
    layer_data.append({
        "lat": loc.get("lat", DEFAULT_LAT),
        "lng": loc.get("lng", DEFAULT_LNG),
        "name": s.get("name", ""),
        "category": cat,
        "category_label": CATEGORIES.get(cat, {}).get("label", ""),
        "pin": get_pin(cat),
        "address": s.get("address", ""),
        "phone": s.get("phone", "") or "-",
        "description": s.get("description", "")[:100] + "..." if len(s.get("description", "")) > 100 else s.get("description", ""),
        "color_r": c[0], "color_g": c[1], "color_b": c[2],
    })

# ============================================
# 地図レイヤー（かわいいピン）
# ============================================
circle_layer = pdk.Layer(
    "ScatterplotLayer",
    data=layer_data,
    get_position=["lng", "lat"],
    get_fill_color=["color_r", "color_g", "color_b", 230],
    get_line_color=[255, 255, 255],
    line_width_min_pixels=2,
    radius_min_pixels=14,
    radius_max_pixels=14,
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

# 現在地レイヤー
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

# ============================================
# ツールチップ
# ============================================
tooltip = {
    "html": """
    <div style="font-family: -apple-system, BlinkMacSystemFont, sans-serif; padding: 10px; min-width: 200px;">
        <div style="font-size: 1.15em; font-weight: bold; color: #222; margin-bottom: 6px;">
            {pin} {name}
        </div>
        <div style="font-size: 0.8em; color: #666; margin-bottom: 8px;">
            🏷️ {category_label}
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

# ============================================
# 地図描画
# ============================================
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

# ============================================
# スポット一覧
# ============================================
st.markdown(f"### 📍 表示中: {len(filtered)}件")

for s in filtered:
    loc = s.get("location", {})
    lat, lng = loc.get("lat", ""), loc.get("lng", "")
    gmap_url = f"https://www.google.com/maps/search/?api=1&query={lat},{lng}"
    amap_url = f"https://maps.apple.com/?q={lat},{lng}"
    cat_info = CATEGORIES.get(s.get("category", ""), CATEGORIES["all"])

    with st.container():
        st.markdown(f"""
        <div style="
            border: 1px solid #e5e7eb;
            border-radius: 12px;
            padding: 16px;
            margin-bottom: 12px;
            background: #fafafa;
        ">
            <h4 style="margin: 0 0 8px 0;">{cat_info["pin"]} {s.get("name", "")}</h4>
            <p style="margin: 4px 0; color: #555; font-size: 0.9em;">
                🏷️ {cat_info["label"]}<br/>
                📍 {s.get("address", "")}<br/>
                📞 {s.get("phone") or "-"}
            </p>
            <p style="margin: 4px 0; color: #666; font-size: 0.85em;">
                {s.get("description", "")[:120]}{"..." if len(s.get("description", "")) > 120 else ""}
            </p>
        </div>
        """, unsafe_allow_html=True)

        b1, b2 = st.columns(2)
        with b1:
            st.link_button("🗺️ Googleマップで開く", gmap_url, use_container_width=True)
        with b2:
            st.link_button("🍎 Appleマップで開く", amap_url, use_container_width=True)

# ============================================
# フッター
# ============================================
st.divider()
st.caption("まちナビ · 高岡市モデル · Phase 1 · Streamlit Cloud無料公開中")
