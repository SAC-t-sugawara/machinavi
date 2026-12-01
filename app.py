"""
まちナビ · Streamlit Cloud最小版
GitHub + Streamlit Cloud で無料公開するための構成

データ新方法:
    1. GitHub上の data/spots.json を編集
    2. 自動的にStreamlit Cloudが再デプロイ
    3. 地図が更新される

ローカルでの確認:
    streamlit run app.py
"""

import json
from pathlib import Path
from datetime import datetime

import streamlit as st
import pandas as pd
import pydeck as pdk


# ============================================================
# ページ設定
# ============================================================
st.set_page_config(
    page_title="まちナビ · 高岡市",
    page_icon="🗾",
    layout="wide",
    initial_sidebar_state="collapsed"
)


# ============================================================
# カテゴリ設定（4ジャンル）
# ============================================================
CATEGORY_CONFIG = {
    "event": {
        "label": "🎪 イベント",
        "color": [255, 112, 67],
        "bg": "#fff3e0",
        "text": "#e65100"
    },
    "childcare": {
        "label": "🍼 子育て",
        "color": [124, 179, 66],
        "bg": "#f1f8e9",
        "text": "#33691e"
    },
    "life": {
        "label": "🏠 暮らし",
        "color": [92, 107, 192],
        "bg": "#e8eaf6",
        "text": "#283593"
    },
    "disaster": {
        "label": "🚨 防災",
        "color": [211, 47, 47],
        "bg": "#ffebee",
        "text": "#b71c1c"
    }
}


# ============================================================
# データ読み込み（GitHub上のJSONファイルから）
# ============================================================
@st.cache_data(ttl=60)
def load_data():
    """data/spots.json を読み込む"""
    data_path = Path(__file__).parent / "data" / "spots.json"
    if not data_path.exists():
        st.error("❌ data/spots.json が見つかりません。")
        st.stop()

    with open(data_path, "r", encoding="utf-8") as f:
        return json.load(f)


data = load_data()
spots = data.get("spots", [])

# 現在時刻（有効期間の判定用）
now = datetime.now()


# ============================================================
# ヘッダー
# ============================================================
st.markdown("""
<style>
.main-header {
    font-size: clamp(1.5rem, 4vw, 2rem);
    font-weight: 700;
    color: #e65100;
    margin-bottom: 0.2rem;
}
.sub-header {
    font-size: 0.9rem;
    color: #5a6570;
    margin-bottom: 1rem;
}
.spot-card {
    background: #fff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 1rem;
    margin-bottom: 0.75rem;
}
.spot-name {
    font-weight: 700;
    font-size: 1rem;
    color: #1a1a1a;
    margin-bottom: 0.2rem;
}
.spot-desc {
    font-size: 0.82rem;
    color: #5a6570;
    line-height: 1.5;
}
.spot-phone {
    font-size: 0.8rem;
    color: #0d7377;
    font-weight: 600;
    margin-top: 0.3rem;
}
.badge {
    display: inline-block;
    font-size: 0.7rem;
    font-weight: 700;
    padding: 0.2em 0.7em;
    border-radius: 6px;
    color: #fff;
    margin-right: 0.4em;
    margin-bottom: 0.3em;
}
</style>
""", unsafe_allow_html=True)

st.markdown('<div class="main-header">🗾 まちナビ · 高岡市</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">日常の「どこ行く？」を解決する地域イベント＆生活インフラマップ</div>', unsafe_allow_html=True)


# ============================================================
# カテゴリフィルタ
# ============================================================
st.markdown("**カテゴリで絞り込み:**")

filter_cols = st.columns(len(CATEGORY_CONFIG) + 1)

# 「すべて」ボタン
with filter_cols[0]:
    all_selected = st.button(
        f"📋 すべて ({len(spots)})",
        use_container_width=True,
        type="primary" if st.session_state.get("filter") in (None, "all") else "secondary"
    )
    if all_selected:
        st.session_state.filter = "all"

# 各カテゴリボタン
for i, (cat_key, cat_info) in enumerate(CATEGORY_CONFIG.items(), 1):
    count = len([s for s in spots if s.get("category") == cat_key])
    with filter_cols[i]:
        btn_type = "primary" if st.session_state.get("filter") == cat_key else "secondary"
        if st.button(f"{cat_info['label']} ({count})", use_container_width=True, type=btn_type):
            st.session_state.filter = cat_key

selected_filter = st.session_state.get("filter", "all")
if selected_filter == "all":
    filtered = spots
else:
    filtered = [s for s in spots if s.get("category") == selected_filter]


# ============================================================
# 地図表示（PyDeck + OpenStreetMap）
# ============================================================
map_data = []
for spot in filtered:
    cat = spot.get("category", "")
    color = CATEGORY_CONFIG.get(cat, {}).get("color", [128, 128, 128])
    # イベントは大きめのピン
    radius = 400 if cat == "event" else 280

    map_data.append({
        "name": spot.get("name", ""),
        "lat": spot.get("location", {}).get("lat", 36.75),
        "lng": spot.get("location", {}).get("lng", 137.02),
        "category": CATEGORY_CONFIG.get(cat, {}).get("label", cat),
        "color_r": color[0],
        "color_g": color[1],
        "color_b": color[2],
        "radius": radius
    })

df = pd.DataFrame(map_data)

if not df.empty:
    layer = pdk.Layer(
        "ScatterplotLayer",
        df,
        get_position=["lng", "lat"],
        get_fill_color=["color_r", "color_g", "color_b"],
        get_radius="radius",
        pickable=True,
        opacity=0.85,
        stroked=True,
        get_line_color=[255, 255, 255],
        get_line_width=3,
    )

    view_state = pdk.ViewState(
        latitude=36.7510,
        longitude=137.0250,
        zoom=13,
        pitch=0,
    )

    tooltip = {
        "html": """
            <div style="font-family: 'Noto Sans JP', sans-serif; padding: 8px; min-width: 180px;">
                <div style="font-weight: 700; font-size: 14px; margin-bottom: 4px;">{name}</div>
                <div style="font-size: 12px; color: #5a6570;">{category}</div>
            </div>
        """,
        "style": {
            "backgroundColor": "#ffffff",
            "borderRadius": "10px",
            "boxShadow": "0 4px 12px rgba(0,0,0,0.12)",
            "border": "1px solid #e2e8f0"
        }
    }

    st.pydeck_chart(
        pdk.Deck(
            layers=[layer],
            initial_view_state=view_state,
            tooltip=tooltip,
            map_style="road"
        ),
        use_container_width=True,
        height=480
    )
else:
    st.info("該当するスポットがありません。")


# ============================================================
# スポット一覧
# ============================================================
st.markdown(f"### 📍 表示中: **{len(filtered)}件**")

for spot in filtered:
    cat = spot.get("category", "")
    cat_info = CATEGORY_CONFIG.get(cat, {})
    label = cat_info.get("label", cat)
    badge_color = f"background: rgb({cat_info['color'][0]}, {cat_info['color'][1]}, {cat_info['color'][2]});"

    lat = spot.get("location", {}).get("lat", 0)
    lng = spot.get("location", {}).get("lng", 0)
    phone = spot.get("phone")

    with st.container():
        st.markdown(f"""
        <div class="spot-card">
            <span class="badge" style="{badge_color}">{label}</span>
            <div class="spot-name">{spot.get('name', '')}</div>
            <div class="spot-desc">{spot.get('description', '')}</div>
            <div class="spot-desc">📍 {spot.get('address', '')}</div>
            {"<div class='spot-phone'>📞 " + phone + "</div>" if phone else ""}
        </div>
        """, unsafe_allow_html=True)

        # ナビボタン
        nav_col1, nav_col2, nav_col3 = st.columns(3)
        with nav_col1:
            if phone:
                st.link_button("📞 電話する", f"tel:{phone.replace('-', '')}")
            else:
                st.button("📞 電話する", disabled=True, use_container_width=True)
        with nav_col2:
            st.link_button(
                "🗺️ Googleマップ",
                f"https://maps.google.com/maps?q={lat},{lng}",
                use_container_width=True
            )
        with nav_col3:
            st.link_button(
                "🍎 Appleマップ",
                f"http://maps.apple.com/?ll={lat},{lng}",
                use_container_width=True
            )


# ============================================================
# フッター
# ============================================================
st.markdown("---")
with st.expander("ℹ️ このアプリについて"):
    st.markdown(f"""
    **まちナビ**は、富山県高岡市をモデルエリアとした地域生活インフラマップです。

    - 🎪 **イベント**: 地域のお祭り、マルシェ、催し
    - 🍼 **子育て**: 子育て支援センター、児童館、学校
    - 🏠 **暮らし**: ゴミステーション、公共施設、銭湯
    - 🚨 **防災**: 避難所、休日当番医、AED

    データ更新: {data.get('generated_at', '不明')[:10] if data.get('generated_at') else '不明'}
    """)
