# まちナビ · 高岡市

日常の「どこ行く？」を解決する、地域イベント＆生活インフラマップ。

富山県高岡市をモデルエリアとし、イベント・子育て・暮らし・防災の4ジャンルを地図上で一元管理します。

---

## 公開URL

Streamlit Cloud で公開中:

```
https://machinavi-xxx.streamlit.app
```

※ `xxx` はデプロイ時に自動生成される識別子です。

---

## 機能一覧

| 機能 | 説明 |
|------|------|
| 🗺️ インタラクティブ地図 | Leafletによる軽量マップ表示（OpenStreetMapタイル） |
| 🎨 カテゴリ別ピン | イベント(赤)・子育て(青)・暮らし(緑)・防災(赤)の色分けピン |
| 🔍 カテゴリフィルター | 5つのボタンで即座に絞り込み |
| 📍 現在地表示 | ブラウザの位置情報を取得して現在地に青い点を表示 |
| 📅 開催期間表示 | 「12/5(土)〜12/6(日)」形式でイベント期間を表示 |
| 🟢 開催中バッジ | 現在開催中イベントに自動でバッジを付与 |
| 📋 サイドリスト | 地図右側にスポット一覧を表示（2カラムレイアウト） |
| 🔗 地図連動 | リストクリックで地図中心を移動、選択ピンを拡大表示 |
| 🗺️ 外部マップ連携 | Googleマップ・Appleマップで開くボタン |
| 🔄 自動データ収集 | GitHub Actionsで毎週火・金にイベントを自動収集 |

---

## リポジトリ構成

```
machinavi/
├── app.py                          ← Streamlitアプリ本体（UI・地図・リスト）
├── requirements.txt                ← Pythonライブラリ一覧
├── README.md                       ← このファイル
├── .gitignore                      ← Git管理対象外の設定
├── scripts/
│   └── collect_events.py           ← イベント自動収集スクリプト
├── .github/
│   └── workflows/
│       └── collect_events.yml      ← GitHub Actions（毎週自動実行）
└── data/
    ├── spots.json                  ← 地図に表示するデータ
    └── .geocache.json              ← ジオコーディングキャッシュ（自動生成）
```

---

## ローカルで動かす

```bash
# 1. リポジトリをクローン
git clone https://github.com/あなたのユーザー名/machinavi.git
cd machinavi

# 2. ライブラリをインストール
pip install -r requirements.txt

# 3. アプリを起動
streamlit run app.py
```

ブラウザが自動で開きます（http://localhost:8501）。

---

## データの更新方法

### 方法A: GitHub上で直接編集（手動）

1. GitHubリポジトリで `data/spots.json` を開く
2. 上の ✏️（鉛筆アイコン）で編集
3. JSONを編集して「Commit changes」
4. 約1〜2分後、Streamlit Cloudが自動再デプロイ

### 方法B: GitHub Actionsで自動収集

毎週火曜・金曜 正午（JST）に自動実行:

1. とやまイベント予定帳（高岡市）からイベント情報をスクレイピング
2. 新しいイベントを `data/spots.json` に追記
3. 自動コミット＆プッシュ
4. Streamlit Cloudが自動再デプロイ

手動で即時実行する場合:
- GitHubリポジトリ → Actions → Collect Events & Update Map → Run workflow

終了情報の整理だけを実行する場合:

```bash
python scripts/collect_events.py --prune-only
python scripts/collect_events.py --prune-only --dry-run
```

終了日時が不正なデータや期間の前後関係が不正なデータは、推測補正せず警告対象として残します。

---

## 技術構成

| 層 | 技術 | コスト |
|----|------|--------|
| フロントエンド | Streamlit + Leaflet / HTML・CSS・JavaScript | 無料 |
| 地図タイル | OpenStreetMap | 無料 |
| ホスティング | Streamlit Cloud | 無料 |
| データ収集 | Python + GitHub Actions | 無料（Publicリポジトリ） |
| ジオコーディング | 国土地理院API | 無料 |

**月額合計: 0円**

---

## データ仕様

`data/spots.json` の各スポットは以下のフィールドを持ちます:

| フィールド | 型 | 説明 |
|-----------|-----|------|
| `id` | string (UUID) | 決定論的ID（再収集後も同じ値） |
| `municipality_code` | string | 自治体コード（高岡市: 16202） |
| `category` | string | event / childcare / life / disaster |
| `name` | string | 施設名・イベント名 |
| `description` | string | 詳細説明 |
| `address` | string | 住所 |
| `location` | object | `{lat: 緯度, lng: 経度}` |
| `phone` | string / null | 電話番号 |
| `valid_from` | string | 有効開始日時（ISO 8601） |
| `valid_until` | string | 有効終了日時（ISO 8601） |
| `is_sponsored` | boolean | 広告ピンフラグ |
| `source_url` | string | 情報元URL |

---

## 開発ロードマップ

- [x] Phase 0: システム設計・MVPプロトタイプ
- [x] Phase 1: Streamlit Cloud公開・高岡市データ拡充・UI改善
- [ ] Phase 2: SQLiteユーザー管理・お気に入り・簡易AIアシスタント
- [ ] Phase 3: Supabase移行・LINEログイン・Stripe決済・AI報アシスタント（RAG）

---

## ライセンス

MIT License

---

*まちナビは富山県高岡市を愛する個人開発プロジェクトです。*
