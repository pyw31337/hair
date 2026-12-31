#!/usr/bin/env python3
"""렛츠헤어 원장(ledger) 생성기 — 서비스 간 원장 연결 규격 v2.

입력
  data/salons_live.json                  미용실 540곳 (카카오 로컬 수집)
  렛츠메트로 ledger/geo/metro_station.json  671역 (st- ID, 좌표). 빌드 때 내려받고
  data/reference/metro_geo_stations.json 에 마지막 성공본을 보관(내려받기 실패 시 사용)

출력
  ledger/index.json                              lets.ledger_index.v1
  ledger/name-shards/salon/{00..ff}.json         이름(·도로명/지번 주소)→ID 256버킷 샤드
  ledger/salons/{00..ff}.json                    ID→상세(주소·좌표·가까운 역) 상세 샤드
  data/missing-queue.json                        lets.missing_queue.v1 (렛츠메트로로 연결되지 않은 역)

사용: python3 scripts/build_hair_ledger.py [--offline] [--metro-geo PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import unicodedata
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KST = timezone(timedelta(hours=9))
BASE = "https://pyw31337.github.io/"
BUCKETS = 256
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
HASH_RULE = "NFKC -> lowercase -> collapse whitespace; h = (h * 31 + codePoint) % 256; 2-digit lowercase hex"
METRO_INDEX_URL = BASE + "metro/ledger/index.json"
METRO_GEO_URL = BASE + "metro/ledger/geo/metro_station.json"
METRO_SHARD_URL = BASE + "metro/ledger/name-shards/station/{shard}.json"
METRO_GEO_SNAPSHOT = ROOT / "data" / "reference" / "metro_geo_stations.json"
METRO_ID_RE = re.compile(r"^st-[0-9a-f]{16}$")
NEAR_RADIUS_M = 1500   # 이 거리 안의 역을 가까운 순으로
MAX_NEAR = 3


def search_text(value) -> str:
    s = "" if value is None else str(value)
    s = unicodedata.normalize("NFKC", s).lower().strip()
    return " ".join(s.split())


def shard_of(value) -> str:
    h = 0
    for ch in search_text(value):
        h = (h * 31 + ord(ch)) % BUCKETS
    return f"{h:02x}"


def id_shard(sid: str) -> str:
    """상세 샤드는 ID 끝 2자리 16진수(숫자 ID)로 나눈다. 숫자가 아니면 이름 해시 규칙."""
    s = str(sid)
    if s.isdigit():
        return f"{int(s) % BUCKETS:02x}"
    return shard_of(s)


def haversine_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def dump(path: Path, obj, compact=True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    else:
        text = json.dumps(obj, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def metro_station_name(name) -> str:
    """역 이름 정규화: NFKC · 앞뒤 공백 제거 · 끝에 붙은 '역' 제거.
    단 '서울역'처럼 이름 자체가 '역'으로 끝나고 그것이 정식 이름인 경우는 호출 쪽에서 원문을 먼저 맞춰 본다."""
    n = unicodedata.normalize("NFKC", "" if name is None else str(name)).strip()
    if len(n) > 1 and n.endswith("역"):
        n = n[:-1].strip()
    return n


def metro_formula_id(label: str) -> str:
    """렛츠메트로 역 ID: 'st-' + sha256('metro_station\0' + NFKC(label)) 앞 16자리."""
    raw = unicodedata.normalize("NFKC", str(label)).strip()
    return "st-" + hashlib.sha256(("metro_station\0" + raw).encode("utf-8")).hexdigest()[:16]


def fetch_json(url: str, timeout: int = 10):
    req = urllib.request.Request(url, headers={"User-Agent": "LetsHair-Ledger/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise urllib.error.HTTPError(url, r.status, "not ok", r.headers, None)
        return json.loads(r.read().decode("utf-8-sig"))


def load_metro_geo(offline: bool, path: str | None):
    """메트로 geo 원장을 읽는다. 우선순위: --metro-geo 파일 > 라이브 > 보관본."""
    if path:
        doc = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return doc, "file"
    if not offline:
        try:
            doc = fetch_json(METRO_GEO_URL)
            if isinstance(doc, dict) and doc.get("items"):
                METRO_GEO_SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
                METRO_GEO_SNAPSHOT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                return doc, "live"
        except Exception as e:  # 네트워크 실패 → 보관본
            print(f"metro geo live fetch failed: {e}")
    if METRO_GEO_SNAPSHOT.exists():
        return json.loads(METRO_GEO_SNAPSHOT.read_text(encoding="utf-8")), "snapshot"
    return None, "unavailable"


class MetroResolver:
    """geo 원장의 역을 기준으로 st- ID를 확인하고, 이름 샤드로 한 번 더 확인한다."""

    def __init__(self, geo_doc, metro_live: bool, offline: bool):
        self.items = list((geo_doc or {}).get("items") or [])
        self.metro_live = metro_live
        self.offline = offline
        self.by_label = {}
        self.formula_mismatch = []
        for it in self.items:
            label = str(it.get("label") or "").strip()
            sid = str(it.get("id") or "")
            if not label:
                continue
            if not METRO_ID_RE.match(sid) or metro_formula_id(label) != sid:
                self.formula_mismatch.append((sid, label))
                continue
            self.by_label[unicodedata.normalize("NFKC", label).strip()] = it
        self.shard_cache = {}

    def stations_for_distance(self):
        return [it for it in self.by_label.values() if it.get("lat") is not None and it.get("lng") is not None]

    def _shard(self, key: str):
        h = shard_of(key)
        if h not in self.shard_cache:
            try:
                self.shard_cache[h] = fetch_json(METRO_SHARD_URL.replace("{shard}", h))
            except Exception:
                self.shard_cache[h] = None
        return self.shard_cache[h]

    def resolve(self, label: str):
        """결과: (metro_id 또는 None, 사유). 사유는 연결되면 None."""
        raw = unicodedata.normalize("NFKC", str(label)).strip()
        # 정식 이름(label)과 정확히 같으면 그대로, 아니면 끝의 '역'을 떼고 맞춘다.
        key = raw if raw in self.by_label else metro_station_name(raw)
        it = self.by_label.get(key)
        if not self.items:
            return None, "owner_shard_unavailable"
        if not it:
            return None, "not_in_metro_geo"
        sid = it["id"]
        if self.offline or not self.metro_live:
            return sid, None  # 원격 확인을 생략하면 geo 원장 기준으로만 판단
        table = self._shard(key)
        if table is None:
            return None, "owner_shard_unavailable"
        rows = table.get(search_text(key)) or []
        ids = {str(r.get("id")) for r in rows if isinstance(r, dict)}
        if sid in ids:
            return sid, None
        if not rows:
            return None, "not_found"
        return None, "shard_mismatch"


def metro_ledger_live(check: bool) -> bool:
    if not check:
        return False
    try:
        req = urllib.request.Request(METRO_INDEX_URL, headers={"User-Agent": "LetsHair-Ledger/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def nearest_stations(salon, stations):
    lat, lng = salon.get("lat"), salon.get("lng")
    if lat is None or lng is None:
        return []
    dist = []
    for st in stations:
        if st.get("lat") is None or st.get("lng") is None:
            continue
        d = haversine_m(float(lat), float(lng), float(st["lat"]), float(st["lng"]))
        dist.append((d, st))
    dist.sort(key=lambda x: (x[0], str(x[1].get("label"))))
    near = [(d, st) for d, st in dist if d <= NEAR_RADIUS_M][:MAX_NEAR]
    if not near and dist:
        near = dist[:1]  # 반경 밖이면 가장 가까운 역 1곳(거리 표시)
    return [
        {
            "id": str(st.get("id")),
            "name": str(st.get("label")),
            "lines": list(st.get("lines") or []),
            "distance_m": int(round(d)),
        }
        for d, st in near
    ]


# 미해결 큐 표준 (lets.missing_queue.v1)
#  - reason 은 not_found / ambiguous / stale / invalid 중 하나. 세부 원인은 ext.cause 에 둔다.
#  - id = sha1("<service>|<entity_kind>|<NFKC 정규화 이름>") 의 앞 12자리 16진수.
#  - 표준에 없는 필드는 ext 안에만 둔다.
QUEUE_SERVICE = "hair"
ALLOWED_REASONS = {"not_found", "ambiguous", "stale", "invalid"}
ALLOWED_STATUS = {"open", "resolved", "ignored"}
STANDARD_ITEM_FIELDS = {
    "id", "name", "entity_kind", "owner", "source_service", "context_url", "context_snippet",
    "count", "reason", "status", "first_seen", "last_seen", "raw_id", "candidates_count", "ext",
}


OFFICIAL_LABELS_KEEP_YEOK = {"서울역"}


def queue_name(kind: str, name: str) -> str:
    n = unicodedata.normalize("NFKC", str(name)).strip()
    if kind == "metro_station" and n not in OFFICIAL_LABELS_KEEP_YEOK:
        n = metro_station_name(n)
    return n


def queue_item_id(service: str, kind: str, name: str) -> str:
    key = f"{service}|{kind}|{queue_name(kind, name)}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def queue_item(name, kind, owner, context_url, snippet, count, reason, cause, first_seen, last_seen, extra_ext=None):
    if reason not in ALLOWED_REASONS:
        raise ValueError(f"허용되지 않은 reason: {reason}")
    ext = {"cause": cause}
    if extra_ext:
        ext.update(extra_ext)
    return {
        "id": queue_item_id(QUEUE_SERVICE, kind, name),
        "name": name,
        "entity_kind": kind,
        "owner": owner,
        "source_service": QUEUE_SERVICE,
        "context_url": context_url,
        "context_snippet": snippet,
        "count": count,
        "reason": reason,
        "status": "open",
        "first_seen": first_seen,
        "last_seen": last_seen,
        "ext": ext,
    }


def load_previous_queue(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for it in doc.get("items") or []:
        if isinstance(it, dict) and it.get("name"):
            out[(it.get("entity_kind"), search_text(it["name"]))] = it
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="원격 확인 생략(보관본 geo 원장 사용)")
    ap.add_argument("--metro-geo", default=None, help="렛츠메트로 geo 원장 파일 경로(지정하면 내려받지 않음)")
    args = ap.parse_args()

    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    src = json.loads((ROOT / "data" / "salons_live.json").read_text(encoding="utf-8"))
    salons = src.get("salons") or []
    if not salons:
        raise SystemExit("salons_live.json 이 비어 있어 원장을 만들지 않습니다")
    metro_live = metro_ledger_live(not args.offline)
    geo_doc, geo_source = load_metro_geo(args.offline, args.metro_geo)
    metro = MetroResolver(geo_doc, metro_live, args.offline)
    stations = metro.stations_for_distance()
    if not stations:
        raise SystemExit("렛츠메트로 geo 원장을 읽을 수 없어 원장을 다시 만들지 않습니다")

    name_buckets = {f"{i:02x}": defaultdict(list) for i in range(BUCKETS)}
    detail_buckets = {f"{i:02x}": {} for i in range(BUCKETS)}
    seen = set()

    def add_key(key: str, entry: dict) -> None:
        k = search_text(key)
        if not k:
            return
        rows = name_buckets[shard_of(k)][k]
        if any(r["id"] == entry["id"] for r in rows):
            return
        rows.append(dict(entry))

    metro_refs = defaultdict(lambda: {"count": 0, "salons": []})
    unresolved_refs = defaultdict(lambda: {"count": 0, "salons": [], "cause": ""})
    resolve_cache = {}
    link_stats = {"stations_linked": 0, "stations_unresolved": 0, "salons_nearest_linked": 0, "salons_nearest_unresolved": 0}
    ids = []
    for s in salons:
        sid = str(s.get("source_id") or "").strip()
        name = str(s.get("name") or "").strip()
        if not sid or not name or not ID_RE.match(sid) or sid in seen:
            continue
        seen.add(sid)
        ids.append(sid)
        region = str(s.get("region") or "").strip()
        entry = {"id": sid, "label": name, "hint": region}
        add_key(name, entry)
        for addr_key in ("road_address", "jibun_address"):
            addr = str(s.get(addr_key) or "").strip()
            if addr:
                add_key(addr, {"id": sid, "label": name, "hint": addr})
        near = nearest_stations(s, stations)
        for idx_n, n in enumerate(near):
            if n["name"] not in resolve_cache:
                resolve_cache[n["name"]] = metro.resolve(n["name"])
            mid, why = resolve_cache[n["name"]]
            if mid:
                n["id"] = mid
                n["url"] = f"{BASE}metro/?station={mid}"
                n["resolved"] = True
                link_stats["stations_linked"] += 1
            else:
                n["resolved"] = False
                link_stats["stations_unresolved"] += 1
                u = unresolved_refs[n["name"]]
                u["count"] += 1
                u["salons"].append(sid)
                u["cause"] = why or "not_found"
            if idx_n == 0:
                link_stats["salons_nearest_linked" if mid else "salons_nearest_unresolved"] += 1
        detail_buckets[id_shard(sid)][sid] = {
            "id": sid,
            "name": name,
            "region": region,
            "category": str(s.get("category") or ""),
            "road_address": str(s.get("road_address") or ""),
            "jibun_address": str(s.get("jibun_address") or ""),
            "phone": str(s.get("phone") or ""),
            "lat": s.get("lat"),
            "lng": s.get("lng"),
            "place_url": str(s.get("place_url") or ""),
            "nearest_stations": near,
        }
        if near:
            ref = metro_refs[near[0]["name"]]
            ref["count"] += 1
            ref["salons"].append(sid)

    ledger = ROOT / "ledger"
    keys_total = 0
    for hex_id, mapping in name_buckets.items():
        clean = {k: v for k, v in sorted(mapping.items())}
        keys_total += len(clean)
        dump(ledger / "name-shards" / "salon" / f"{hex_id}.json", clean)
    for hex_id, mapping in detail_buckets.items():
        dump(ledger / "salons" / f"{hex_id}.json", dict(sorted(mapping.items())))

    index_doc = {
        "schema": "lets.ledger_index.v1",
        "owner": "hair",
        "updated_at": now.isoformat(timespec="seconds"),
        "hash_rule": HASH_RULE,
        "source": {
            "path": "data/salons_live.json",
            "updated_at": src.get("updated_at"),
            "source": src.get("source"),
        },
        "kinds": {
            "hair_salon": {
                "count": len(ids),
                "indexed_keys": keys_total,
                "buckets": BUCKETS,
                "shard_template": "ledger/name-shards/salon/{shard}.json",
                "landing_template": "hair/detail.html?id={id}",
                "detail_shard_template": "ledger/salons/{id_shard}.json",
                "detail_shard_rule": "숫자 ID는 int(id) % 256 의 2자리 16진수, 그 외에는 이름 해시 규칙",
            }
        },
    }
    # 내용이 같으면 updated_at 을 유지해 불필요한 변경 커밋을 막는다.
    idx_path = ledger / "index.json"
    if idx_path.exists():
        try:
            old_idx = json.loads(idx_path.read_text(encoding="utf-8"))
            if {k: v for k, v in old_idx.items() if k != "updated_at"} == {k: v for k, v in index_doc.items() if k != "updated_at"}:
                index_doc["updated_at"] = old_idx.get("updated_at", index_doc["updated_at"])
        except Exception:
            pass
    dump(idx_path, index_doc, compact=False)

    # 미해결 큐: 표시되는 가까운 역 중 렛츠메트로 st- ID로 연결되지 않은 역만 남긴다.
    qpath = ROOT / "data" / "missing-queue.json"
    prev = load_previous_queue(qpath)
    items = []
    for st_name, ref in unresolved_refs.items():
        old = prev.get(("metro_station", search_text(st_name))) or {}
        first = ref["salons"][0]
        cause = ref["cause"]
        items.append(queue_item(
            name=st_name, kind="metro_station", owner="metro",
            context_url=f"{BASE}hair/detail.html?id={first}",
            snippet=f"미용실 {ref['count']}곳의 가까운 역",
            count=ref["count"],
            reason="not_found",
            cause="owner_shard_unavailable" if cause == "owner_shard_unavailable" else "not_found",
            first_seen=old.get("first_seen") or today, last_seen=today,
            extra_ext=None if cause in ("owner_shard_unavailable", "not_found") else {"detail": cause},
        ))
    # 좌표가 없어 가까운 역을 못 구한 미용실
    for sid, rec in ((k, v) for b in detail_buckets.values() for k, v in b.items()):
        if not rec["nearest_stations"]:
            old = prev.get(("metro_station", search_text(metro_station_name(rec["name"])))) or prev.get(("metro_station", search_text(rec["name"]))) or {}
            items.append(queue_item(
                name=rec["name"], kind="metro_station", owner="metro",
                context_url=f"{BASE}hair/detail.html?id={sid}",
                snippet="좌표 없음 — 가까운 역 계산 불가", count=1,
                reason="invalid", cause="no_coordinates",
                first_seen=old.get("first_seen") or today, last_seen=today,
                extra_ext={"salon_id": sid},
            ))
    items.sort(key=lambda x: (-x["count"], x["name"]))
    queue = {
        "schema": "lets.missing_queue.v1",
        "service": "hair",
        "updated_at": now.isoformat(timespec="seconds"),
        "items": items,
        "ext": {"metro_ledger_reachable": metro_live, "metro_geo_source": geo_source},
    }
    if qpath.exists():
        try:
            old_q = json.loads(qpath.read_text(encoding="utf-8"))
            strip = lambda d: {k: v for k, v in d.items() if k != "updated_at"}
            if strip(old_q) == strip(queue):
                queue["updated_at"] = old_q.get("updated_at", queue["updated_at"])
        except Exception:
            pass
    dump(qpath, queue, compact=False)

    print(json.dumps({
        "salons": len(ids),
        "name_shard_keys": keys_total,
        "nearest_station_found": sum(ref["count"] for ref in metro_refs.values()),
        "distinct_nearest_stations": len(metro_refs),
        "metro_ledger_reachable": metro_live,
        "missing_items": len(items),
        "metro_geo_source": geo_source,
        "metro_formula_mismatch": len(metro.formula_mismatch),
        **link_stats,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
