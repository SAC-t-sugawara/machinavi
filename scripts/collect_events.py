#!/usr/bin/env python3
"""
高岡市イベント収集スクリプト

優先順位:
1. JSON-LD の Event 構造化データ
2. 個別ページの「開催日」「会場」などの表・定義リスト

安全方針:
- 日付を読めないイベントは登録しない
- 年のない日付を現在年で補完しない
- 不明な座標を市中心の座標で埋めない
- 取得0件の場合は spots.json を変更しない
- ページから消えたことだけを理由に既存データを削除しない
- robots.txt とアクセス間隔を尊重する
"""

import argparse
import hashlib
import json
import logging
import math
import os
import re
import tempfile
import time
import unicodedata
import uuid

from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import (
    parse_qsl,
    urlencode,
    urldefrag,
    urljoin,
    urlsplit,
    urlunsplit,
)
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from .lifecycle import interpret_datetime, is_expired, period_status
except ImportError:
    from lifecycle import interpret_datetime, is_expired, period_status


BASE_DIR = Path(__file__).resolve().parent.parent

SPOTS_FILE = BASE_DIR / "data" / "spots.json"
VENUES_FILE = BASE_DIR / "data" / "venues.json"
MUNICIPALITIES_FILE = BASE_DIR / "data" / "municipalities.json"
DEBUG_DIR = BASE_DIR / "debug" / "events"

try:
    MUNICIPALITY_CONFIG = json.loads(MUNICIPALITIES_FILE.read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError):
    MUNICIPALITY_CONFIG = {"default": "takaoka", "municipalities": []}

municipality_items = MUNICIPALITY_CONFIG.get("municipalities", [])
DEFAULT_MUNICIPALITY_KEY = MUNICIPALITY_CONFIG.get("default", "takaoka")
DEFAULT_MUNICIPALITY = next(
    (
        item for item in municipality_items
        if isinstance(item, dict) and item.get("key") == DEFAULT_MUNICIPALITY_KEY
    ),
    {},
)

DEFAULT_SOURCE = DEFAULT_MUNICIPALITY.get(
    "collectorSource",
    "https://toyama-brand.jp/area/takaoka/",
)
MUNICIPALITY_CODE = str(DEFAULT_MUNICIPALITY.get("municipalityCode", "16202"))
MANAGED_BY = "machinavi-event-collector-v2"
USER_AGENT = "MachiNaviBot/0.2"
JST = ZoneInfo("Asia/Tokyo")

LOG = logging.getLogger("collector")


# =========================================================
# 共通処理
# =========================================================
def clean(value):
    if value is None:
        return ""

    return re.sub(
        r"\s+",
        " ",
        unicodedata.normalize("NFKC", str(value)),
    ).strip()


def canonical_url(url):
    """追跡用パラメータを除く。記事IDなどのクエリは残す。"""
    p = urlsplit(url)

    query = [
        (key, value)
        for key, value in parse_qsl(p.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
        and key.lower() not in {"fbclid", "gclid"}
    ]

    return urlunsplit(
        (
            p.scheme.lower(),
            p.netloc.lower(),
            p.path or "/",
            urlencode(query),
            "",
        )
    )


def safe_source_url(value, base_url):
    url = urljoin(base_url, value or base_url)

    if urlsplit(url).scheme not in {"https", "http"}:
        return canonical_url(base_url)

    return canonical_url(url)


def read_json(path, default):
    if not path.exists():
        return default

    # 壊れているファイルを空データとして上書きしない
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write_json(path, data):
    """書き込み途中で停止しても、元のJSONを壊しにくくする。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None

    try:
        rendered = json.dumps(data, ensure_ascii=False, indent=2) + "\n"

        if path.exists():
            try:
                if path.read_text(encoding="utf-8") == rendered:
                    return
            except OSError:
                pass

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            f.write(rendered)
            f.flush()
            os.fsync(f.fileno())
            temp_path = Path(f.name)

        os.replace(temp_path, path)

    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()


def valid_location(value):
    if not isinstance(value, dict):
        return None

    try:
        raw_lat = value.get("lat", value.get("latitude"))
        raw_lng = value.get("lng", value.get("longitude"))

        if isinstance(raw_lat, bool) or isinstance(raw_lng, bool):
            return None

        lat = float(raw_lat)
        lng = float(raw_lng)

        if (
            math.isfinite(lat)
            and math.isfinite(lng)
            and -90 <= lat <= 90
            and -180 <= lng <= 180
        ):
            return {"lat": lat, "lng": lng}

    except (TypeError, ValueError):
        pass

    return None


# =========================================================
# 日付
# =========================================================
def parse_iso_date(value, end_of_day=False):
    """ISO形式以外を曖昧に解釈しない。"""
    dt, status = interpret_datetime(value, end_of_day=end_of_day)
    if status != "valid" or dt is None:
        return None
    return dt.isoformat(timespec="milliseconds")


FULL_DATE = re.compile(
    r"(?P<year>\d{4})\s*[年/.\-]\s*"
    r"(?P<month>\d{1,2})\s*[月/.\-]\s*"
    r"(?P<day>\d{1,2})\s*日?"
)


def parse_labeled_date_range(value):
    """
    開催日欄向け。

    対応例:
      2026年12月5日
      2026/12/5～12/6
      2026年12月5日(土)～6日(日)
      2026/12/28～2027/1/4

    年がない場合は登録しない。
    複数日を列挙したものは、連続開催と決めつけない。
    """
    raw = clean(value)

    # 「5日、12日」などを一つの連続期間にしない
    if re.search(r"[、,，]", raw):
        return None, None

    first = FULL_DATE.search(raw)

    if not first:
        return None, None

    try:
        year, month, day = map(
            int,
            (
                first["year"],
                first["month"],
                first["day"],
            ),
        )

        start = datetime(year, month, day, tzinfo=JST)
        end = start

        tail = raw[first.end():]

        separator = re.match(
            r"^\s*(?:\([^)]*\))?\s*(?:~|〜|～|－|—|–|-|から)\s*",
            tail,
        )

        if separator:
            rest = tail[separator.end():]

            full_end = FULL_DATE.match(rest)
            short_end = re.match(
                r"(\d{1,2})\s*[月/.\-]\s*(\d{1,2})\s*日?",
                rest,
            )
            day_end = re.match(r"(\d{1,2})\s*日", rest)

            if full_end:
                end_year = int(full_end["year"])
                end_month = int(full_end["month"])
                end_day = int(full_end["day"])

            elif short_end:
                end_month, end_day = map(int, short_end.groups())
                end_year = year + (end_month < month)

            elif day_end:
                end_year = year
                end_month = month
                end_day = int(day_end.group(1))

            else:
                return None, None

            end = datetime(
                end_year,
                end_month,
                end_day,
                tzinfo=JST,
            )

        # 日付が複数あるのに範囲として読めない場合は保留
        elif FULL_DATE.search(tail):
            return None, None

        if end < start:
            return None, None

        end = end.replace(
            hour=23,
            minute=59,
            second=59,
            microsecond=999000,
        )

        return (
            start.isoformat(timespec="seconds"),
            end.isoformat(timespec="milliseconds"),
        )

    except ValueError:
        return None, None


# =========================================================
# HTTP：robots.txt、間隔、同一ホスト制限
# =========================================================
class SiteReader:
    def __init__(self, source_url, delay):
        self.origin = urlsplit(source_url)
        self.delay = max(delay, 1.0)

        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept-Language": "ja,en;q=0.5",
            }
        )

        retries = Retry(
            total=2,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
            respect_retry_after_header=True,
        )

        self.session.mount(
            "https://",
            HTTPAdapter(max_retries=retries),
        )
        self.session.mount(
            "http://",
            HTTPAdapter(max_retries=retries),
        )

        self.robot = RobotFileParser()

        robots_url = urlunsplit(
            (
                self.origin.scheme,
                self.origin.netloc,
                "/robots.txt",
                "",
                "",
            )
        )

        response = self._request(robots_url)

        if response.status_code == 404:
            self.robot.parse(["User-agent: *", "Allow: /"])

        elif response.status_code in {401, 403}:
            self.robot.parse(["User-agent: *", "Disallow: /"])

        else:
            response.raise_for_status()
            self.robot.parse(response.text.splitlines())

        crawl_delay = self.robot.crawl_delay(USER_AGENT)

        if crawl_delay:
            self.delay = max(self.delay, crawl_delay)

    def allowed_host(self, url):
        p = urlsplit(url)

        return (
            p.scheme in {"http", "https"}
            and p.netloc.lower() == self.origin.netloc.lower()
        )

    def _request(self, url):
        # 別ホストへのリダイレクトも無条件には追わない
        for _ in range(6):
            if not self.allowed_host(url):
                raise RuntimeError(
                    f"別ホストへのアクセスを停止しました: {url}"
                )

            time.sleep(self.delay)

            response = self.session.get(
                url,
                timeout=(5, 25),
                allow_redirects=False,
            )

            if response.status_code not in {301, 302, 303, 307, 308}:
                return response

            location = response.headers.get("Location")

            if not location:
                raise RuntimeError("リダイレクト先がありません。")

            url = urljoin(url, location)

        raise RuntimeError("リダイレクト回数が多すぎます。")

    def get_html(self, url):
        if not self.robot.can_fetch(USER_AGENT, url):
            raise RuntimeError(
                f"robots.txt により取得対象外です: {url}"
            )

        response = self._request(url)
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").lower()

        if content_type and "html" not in content_type:
            raise RuntimeError(
                f"HTMLではないためスキップ: {content_type}"
            )

        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(
            response.url.encode("utf-8")
        ).hexdigest()[:16]

        (DEBUG_DIR / f"{digest}.html").write_bytes(response.content)

        return (
            BeautifulSoup(response.content, "html.parser"),
            canonical_url(response.url),
        )


# =========================================================
# イベントレコード
# =========================================================
def classify(name, description):
    text = f"{name} {description}"

    # 文化・音楽・マルシェも原則「イベント」のまま
    if any(word in text for word in ["防災", "避難訓練", "災害対策"]):
        return "disaster"

    if any(
        word in text
        for word in ["子育て", "親子", "乳幼児", "赤ちゃん", "未就学"]
    ):
        return "childcare"

    return "event"


def make_event(
    *,
    name,
    source_url,
    start,
    end,
    venue="",
    address="",
    location=None,
    description="",
    identity=None,
    venues=None,
):
    name = clean(name)

    if not name or not start:
        return None

    start_dt, start_status = interpret_datetime(start)
    end_dt, end_status = interpret_datetime(end, end_of_day=True)

    if start_status == "invalid":
        LOG.warning("開始日時が不正なため記事を保留: %s / %s", name, start)
        return None

    if end_status == "invalid":
        LOG.warning("終了日時が不正なため日時不明として残す: %s / %s", name, end)
        end_dt = None

    if start_dt is not None and end_dt is not None and end_dt < start_dt:
        LOG.warning("開始・終了の順序が不正なため記事を保留: %s", name)
        return None

    venue = clean(venue)
    address = clean(address)
    description = clean(description)

    # 会場辞書は完全一致のみ。あいまいな部分一致では座標を付けない。
    verified = (venues or {}).get(venue)

    if isinstance(verified, dict):
        verified_location = valid_location(verified.get("location"))

        if verified_location:
            location = verified_location
            address = clean(verified.get("address")) or address

    location = valid_location(location)

    # 同じ掲載記事を再取得した場合は更新できるようにする
    event_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"machinavi:{identity or source_url}",
        )
    )

    if not description:
        description = f"{venue}で開催。" if venue else ""

    return {
        "id": event_id,
        "municipality_code": MUNICIPALITY_CODE,
        "category": classify(name, description),
        "name": name,
        "description": description[:240],
        "venue": venue,
        "address": address,
        "location": location,  # 不明なら null
        "phone": None,
        "valid_from": start,
        "valid_until": end,    # 終了日時が不明なら null
        "is_sponsored": False,
        "source_url": source_url,
        "managed_by": MANAGED_BY,
    }


# =========================================================
# JSON-LD
# =========================================================
def walk_json(value):
    if isinstance(value, dict):
        yield value

        for child in value.values():
            yield from walk_json(child)

    elif isinstance(value, list):
        for child in value:
            yield from walk_json(child)


def is_event_node(node):
    types = node.get("@type", [])

    if isinstance(types, str):
        types = [types]

    return any(
        re.split(r"[/#]", str(value))[-1].endswith("Event")
        for value in types
    )


def extract_jsonld(soup, page_url, venues):
    nodes = []

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            nodes.extend(
                walk_json(json.loads(script.get_text()))
            )
        except (ValueError, TypeError):
            LOG.warning("JSON-LDを解釈できません: %s", page_url)

    references = {
        node["@id"]: node
        for node in nodes
        if isinstance(node.get("@id"), str)
    }

    def resolve(value):
        if isinstance(value, list):
            value = value[0] if value else {}

        if not isinstance(value, dict):
            return {}

        if set(value) == {"@id"}:
            return references.get(value["@id"], value)

        return value

    event_nodes = [node for node in nodes if is_event_node(node)]
    records = []

    for node in event_nodes:
        start = parse_iso_date(node.get("startDate"))
        end = parse_iso_date(
            node.get("endDate"),
            end_of_day=True,
        )

        place = resolve(node.get("location"))
        address_node = place.get("address", {})

        if isinstance(address_node, dict):
            locality = clean(address_node.get("addressLocality"))

            # 明示的に別の市と書かれている場合は対象外
            if locality and not any(
                word in locality.lower()
                for word in ["高岡", "takaoka"]
            ):
                continue

            address = "".join(
                clean(address_node.get(key))
                for key in [
                    "addressRegion",
                    "addressLocality",
                    "streetAddress",
                ]
            )
        else:
            address = clean(address_node)

        source_url = safe_source_url(
            node.get("url"),
            page_url,
        )

        identity = node.get("@id") or source_url

        # 1ページに複数イベントがあり、個別URLもIDもない場合
        if (
            len(event_nodes) > 1
            and not node.get("@id")
            and source_url == page_url
        ):
            identity = (
                f"{source_url}|{node.get('startDate')}|"
                f"{clean(node.get('name'))}"
            )

        description_html = str(node.get("description") or "")
        description = BeautifulSoup(
            description_html,
            "html.parser",
        ).get_text(" ", strip=True)

        record = make_event(
            name=node.get("name"),
            source_url=source_url,
            identity=str(identity),
            start=start,
            end=end,
            venue=place.get("name"),
            address=address,
            location=resolve(place.get("geo")),
            description=description,
            venues=venues,
        )

        if record:
            records.append(record)

    return records


# =========================================================
# HTMLの「開催日」「会場」などの表
# =========================================================
def extract_labeled_html(soup, page_url, venues):
    fields = {}

    for dt in soup.select("dt"):
        dd = dt.find_next_sibling("dd")

        if dd:
            fields.setdefault(
                clean(dt.get_text(" ", strip=True)),
                clean(dd.get_text(" ", strip=True)),
            )

    for tr in soup.select("tr"):
        cells = tr.find_all(["th", "td"], recursive=False)

        if len(cells) >= 2:
            fields.setdefault(
                clean(cells[0].get_text(" ", strip=True)),
                clean(cells[1].get_text(" ", strip=True)),
            )

    def find_field(*labels):
        for label in labels:
            for key, value in fields.items():
                if label in key:
                    return value
        return ""

    date_text = find_field(
        "開催期間",
        "開催日時",
        "開催日",
        "会期",
        "開催年月日",
    )

    start, end = parse_labeled_date_range(date_text)

    heading = soup.select_one("main h1, article h1, h1")

    if not heading or not start:
        return []

    venue = find_field("開催場所", "会場", "開催会場")
    address = find_field("会場住所", "所在地", "住所")
    description = find_field("開催内容", "概要", "内容")

    if not description:
        description = " / ".join(
            value for value in [venue, date_text] if value
        )

    canonical = soup.select_one('link[rel="canonical"][href]')

    source_url = (
        safe_source_url(canonical["href"], page_url)
        if canonical
        else page_url
    )

    record = make_event(
        name=heading.get_text(" ", strip=True),
        source_url=source_url,
        start=start,
        end=end,
        venue=venue,
        address=address,
        description=description,
        venues=venues,
    )

    return [record] if record else []


# =========================================================
# 一覧から詳細ページへのリンク
# =========================================================
def discover_links(soup, page_url, reader):
    result = {}

    for anchor in soup.select("a[href]"):
        url = canonical_url(
            urljoin(page_url, anchor["href"])
        )

        if not reader.allowed_host(url) or url == page_url:
            continue

        path = urlsplit(url).path.lower()

        if re.search(
            r"\.(?:pdf|jpg|jpeg|png|gif|zip|xlsx?|docx?)$",
            path,
        ):
            continue

        text = clean(anchor.get_text(" ", strip=True))
        rel = anchor.get("rel", [])

        is_next = (
            "next" in rel
            or text in {"次へ", "次のページ", "Next", "›", "»"}
        )

        event_hint = (
            re.search(r"events?|detail", path, re.I)
            or re.search(r"\d{1,2}[月/]\d{1,2}", text)
        )

        if is_next or event_hint:
            # Trueは一覧ページ。次ページからも詳細リンクを探す。
            result[url] = result.get(url, False) or is_next

    return list(result.items())


# =========================================================
# 収集
# =========================================================
def collect(source_url, args, venues):
    reader = SiteReader(source_url, args.delay)

    queue = deque([(canonical_url(source_url), True)])
    visited = set()
    records = {}
    report = []

    while queue and len(visited) < args.max_pages:
        url, is_listing = queue.popleft()

        if url in visited:
            continue

        visited.add(url)
        LOG.info("取得: %s", url)

        try:
            soup, final_url = reader.get_html(url)

            found = extract_jsonld(soup, final_url, venues)

            # 一覧ページのh1をイベント名にしない
            if not found and not is_listing:
                found = extract_labeled_html(
                    soup,
                    final_url,
                    venues,
                )

            for record in found:
                records[record["id"]] = record
                LOG.info(
                    "  抽出: %s / %s",
                    record["name"],
                    record["valid_from"],
                )

            links = (
                discover_links(soup, final_url, reader)
                if is_listing
                else []
            )

            queue.extend(
                item for item in links
                if item[0] not in visited
            )

            report.append(
                {
                    "url": final_url,
                    "events": len(found),
                    "candidate_links": len(links),
                }
            )

        except Exception as exc:
            LOG.warning("  取得・解析失敗: %s", exc)
            report.append({"url": url, "error": str(exc)})

    DEBUG_DIR.mkdir(parents=True, exist_ok=True)

    source_hash = hashlib.sha256(
        source_url.encode("utf-8")
    ).hexdigest()[:12]

    atomic_write_json(
        DEBUG_DIR / f"report-{source_hash}.json",
        report,
    )

    return list(records.values())


# =========================================================
# 更新
# =========================================================
def prune_expired(data, now):
    spots = data["spots"]
    remaining = []
    deleted = 0
    unknown = 0

    for spot in spots:
        until_status = "missing"
        until, until_status = interpret_datetime(
            spot.get("valid_until"),
            end_of_day=True,
        )

        status = period_status(spot)
        if status.startswith("invalid"):
            LOG.warning(
                "不正な期間を検知: id=%s name=%s valid_from=%r valid_until=%r (%s)",
                spot.get("id"),
                spot.get("name"),
                spot.get("valid_from"),
                spot.get("valid_until"),
                status,
            )

        if until_status in {"missing", "invalid"}:
            unknown += 1
        elif is_expired(spot, now):
            deleted += 1
            continue

        remaining.append(spot)

    data["spots"] = remaining
    return deleted, unknown, len(remaining)


def merge_records(data, records, now):
    merged = list(data["spots"])
    positions = {
        spot["id"]: index
        for index, spot in enumerate(merged)
        if spot.get("id")
    }
    now_text = now.isoformat(timespec="seconds")
    added = 0
    updated = 0

    for record in records:
        record["last_fetched_at"] = now_text
        if record["id"] in positions:
            index = positions[record["id"]]
            existing = merged[index]
            for key in ("valid_from", "valid_until"):
                if record.get(key) in (None, "") and existing.get(key) not in (None, ""):
                    record[key] = existing[key]
            merged[index] = {
                **existing,
                **record,
            }
            updated += 1
        else:
            positions[record["id"]] = len(merged)
            merged.append(record)
            added += 1

    data["spots"] = merged
    data["last_collected_at"] = now_text
    deleted, unknown, remaining_count = prune_expired(data, now)
    return added, updated, deleted, unknown, remaining_count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        action="append",
        help="収集元の一覧URL。複数指定可。",
    )
    parser.add_argument("--max-pages", type=int, default=20)
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--prune-only",
        action="store_true",
        help="Web収集をせず、既存spots.jsonの終了情報だけを削除する",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
    )

    data = read_json(SPOTS_FILE, {"spots": []})

    if isinstance(data, list):
        data = {"spots": data}

    if not isinstance(data, dict) or not isinstance(data.get("spots"), list):
        raise ValueError("spots.json の形式が不正です。更新を中止します。")

    if not all(isinstance(spot, dict) for spot in data["spots"]):
        raise ValueError("spots.json に不正な要素があります。")

    now = datetime.now(JST)

    if args.prune_only:
        deleted, unknown, remaining_count = prune_expired(data, now)
        LOG.info(
            "整理: 削除%s件 / 残存%s件 / 終了日時不明%s件",
            deleted,
            remaining_count,
            unknown,
        )
        if args.dry_run:
            LOG.info("dry-run: spots.json は変更していません。")
            return 0
        if deleted:
            atomic_write_json(SPOTS_FILE, data)
        else:
            LOG.info("変更なし: spots.json を更新していません。")
        return 0

    venues_raw = read_json(VENUES_FILE, {})

    if not isinstance(venues_raw, dict):
        raise ValueError("venues.json はオブジェクト形式にしてください。")

    venues = {
        clean(name): info
        for name, info in venues_raw.items()
    }

    collected = {}

    for source_url in args.source or [DEFAULT_SOURCE]:
        try:
            for record in collect(source_url, args, venues):
                collected[record["id"]] = record
        except Exception as exc:
            LOG.error("収集元を処理できません: %s / %s", source_url, exc)

    if not collected:
        deleted, unknown, remaining_count = prune_expired(data, now)
        LOG.warning(
            "抽出0件。既存JSONは空にはせず整理のみ実施: "
            "削除%s件 / 残存%s件 / 終了日時不明%s件",
            deleted,
            remaining_count,
            unknown,
        )
        if deleted:
            atomic_write_json(SPOTS_FILE, data)
        return 2

    records = list(collected.values())

    if args.dry_run:
        print(json.dumps(records, ensure_ascii=False, indent=2))
        LOG.info(
            "dry-run: %s件。spots.json は変更していません。",
            len(records),
        )
        return 0

    collected_at = datetime.now(JST)
    added, updated, deleted, unknown, remaining_count = merge_records(
        data,
        records,
        collected_at,
    )

    atomic_write_json(SPOTS_FILE, data)

    LOG.info(
        "完了: 新規%s件 / 更新%s件 / 削除%s件 / 残存%s件 / 終了日時不明%s件",
        added,
        updated,
        deleted,
        remaining_count,
        unknown,
    )

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        logging.exception("更新を中止しました。")
        raise SystemExit(1)
