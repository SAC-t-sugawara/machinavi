name: Collect Events & Update Map

on:
  schedule:
    # 毎週火曜・金曜 正午（JST = UTC+9 → 3:00 UTC）
    - cron: '0 3 * * 2,5'
  workflow_dispatch:  # 手動実行も可能

jobs:
  collect-and-update:
    runs-on: ubuntu-latest
    permissions:
      contents: write

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4
        with:
          fetch-depth: 0  # 全履歴を取得（競合防止）

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Install dependencies
        run: |
          pip install requests beautifulsoup4

      - name: Run event collector
        run: python scripts/collect_events.py

      - name: Commit and push changes
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "github-actions[bot]@users.noreply.github.com"
          git add data/spots.json
          if git diff --cached --quiet; then
            echo "No changes to commit"
            exit 0
          fi
          git commit -m "Auto-collect events [$(date +%Y-%m-%d)]"
          # リモートの変更を先に取り込んでからpush（競合防止）
          git pull --rebase origin main
          git push origin main
