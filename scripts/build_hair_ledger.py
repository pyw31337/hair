#!/usr/bin/env python3
"""렛츠헤어 원장(ledger) 생성기 — 서비스 간 원장 연결 규격 v2.

입력
  data/salons_live.json                  미용실 540곳 (카카오 로컬 수집)
  data/reference/metro_stations.json     렛츠메트로 public/data/master-subway.json 스냅샷 (671역, 좌표)

출력
  ledger/index.json                              lets.ledger_index.v1
  ledger/name-shards/salon/{00..ff}.json         이름(·도로명/지번 주소)→ID 256버킷 샤드
  ledger/salons/{00..ff}.json                    ID→상세(주소·좌표·가까운 역) 상세 샤드
  data/missing-queue.json                        lets.missing_queue.v1 (렛츠메트로로 연결되지 않은 역)

사용: python3 scripts/build_hair_ledger.py [--offline] [--metro-stations PATH]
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
    dist.sort(key=lambda x: (x[0], str(x[1].get("name"))))
    near = [(d, st) for d, st in dist if d <= NEAR_RADIUS_M][:MAX_NEAR]
    if not near and dist:
        near = dist[:1]  # 반경 밖이면 가장 가까운 역 1곳(거리 표시)
    return [
        {
            "id": str(st.get("id") or st.get("name")),
            "name": str(st.get("name")),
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


def queue_item_id(service: str, kind: str, name: str) -> str:
    key = f"{service}|{kind}|{unicodedata.normalize('NFKC', str(name)).strip()}"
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
    ap.add_argument("--offline", action="store_true", help="렛츠메트로 원장 발행 여부 원격 확인 생략(미발행으로 간주)")
    ap.add_argument("--metro-stations", default=str(ROOT / "data" / "reference" / "metro_stations.json"))
    args = ap.parse_args()

    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    src = json.loads((ROOT / "data" / "salons_live.json").read_text(encoding="utf-8"))
    salons = src.get("salons") or []
    if not salons:
        raise SystemExit("salons_live.json 이 비어 있어 원장을 만들지 않습니다")
    stations = json.loads(Path(args.metro_stations).read_text(encoding="utf-8-sig"))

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

    # 미해결 큐: 가장 가까운 역이 렛츠메트로 원장으로 연결되지 않은 경우
    metro_live = metro_ledger_live(not args.offline)
    qpath = ROOT / "data" / "missing-queue.json"
    prev = load_previous_queue(qpath)
    items = []
    if not metro_live:
        for st_name, ref in metro_refs.items():
            old = prev.get(("metro_station", search_text(st_name))) or {}
            first = ref["salons"][0]
            items.append(queue_item(
                name=st_name, kind="metro_station", owner="metro",
                context_url=f"{BASE}hair/detail.html?id={first}",
                snippet=f"미용실 {ref['count']}곳의 가장 가까운 역",
                count=ref["count"],
                reason="not_found", cause="owner_shard_unavailable",
                first_seen=old.get("first_seen") or today, last_seen=today,
            ))
    # 좌표가 없어 가까운 역을 못 구한 미용실
    for sid, rec in ((k, v) for b in detail_buckets.values() for k, v in b.items()):
        if not rec["nearest_stations"]:
            old = prev.get(("metro_station", search_text(rec["name"]))) or {}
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
        "ext": {"metro_ledger_reachable": metro_live},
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
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
