#!/usr/bin/env python3
"""서울시 도시정비사업 추진현황 엑셀(★(26년 M월기준) 서울시 정비사업 추진현황.xlsx)을
data/redevelopment.json 으로 변환한다.

사용법: python3 scripts/build_redevelopment.py <엑셀경로> [기준월 예: 2026-06]

- 엑셀 원본은 저장소에 올리지 않는다.
- 헤더가 2단이라 열 위치(인덱스)로 읽는다. 시트 구조가 바뀌면 COL 상수를 확인할 것.
- 원본에는 좌표가 없다. 지번주소에서 법정동을 찾아 data/seoul_dong.geo.json(서울시 법정동 경계)
  안에 점을 배치한다. 같은 동의 구역은 동 중심에서 해바라기 배열로 퍼뜨린다.
  → 점 위치는 '법정동 단위 근사'이며 실제 구역 위치가 아니다(페이지에 명시).
"""
import json
import math
import re
import sys
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "redevelopment.json"
GU_GEO = ROOT / "data" / "seoul_gu.geo.json"
DONG_GEO = ROOT / "data" / "seoul_dong.geo.json"

COL = {
    "code": 0, "no": 1, "gu": 2, "name": 3,
    "addr_lot": 4, "addr_road": 5,
    "owner": 6, "zone_kind": 7, "biz_type": 8,
    "stage": 9, "old_households": 10,
    "zone_first": 11, "zone_final": 12,
    "supply_total": 23, "supply_sale": 24, "supply_rent": 25,
}
# 추진경과 날짜 열 (키, 열 인덱스, 표시 이름)
DATE_COLS = [
    ("zone_first", 11, "구역지정(최초)"), ("zone_final", 12, "구역지정(변경·최종)"),
    ("committee", 13, "추진위원회 승인"), ("union", 14, "조합설립인가(사업시행자 지정)"),
    ("review", 15, "건축심의"), ("permit_first", 16, "사업시행인가(최초)"), ("permit_final", 17, "사업시행인가(변경·최종)"),
    ("disposal_first", 18, "관리처분계획인가(최초)"), ("disposal_final", 19, "관리처분계획인가(변경·최종)"),
    ("move_start", 20, "이주 시작"), ("move_end", 21, "이주 종료"), ("start", 22, "착공"),
]
STAGE_ORDER = ["구역지정", "추진위", "조합설립", "건축심의", "사업시행", "관리처분", "이주", "착공", "준공"]

# 지번주소에 행정동 이름이 쓰인 경우 → 법정동. (자치구, 행정동 접두어) : 법정동
DONG_ALIAS = {
    ("중구", "청구동"): "신당동",
    ("중구", "서소문"): "서소문동",
    ("관악구", "보라매동"): "봉천동",
    ("관악구", "조원동"): "신림동",
    ("관악구", "미성동"): "신림동",
}


def to_iso(v):
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    return None


def to_int(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


# ---------- 법정동 매칭 ----------
def load_dongs():
    gu = json.loads(GU_GEO.read_text(encoding="utf-8"))
    dong = json.loads(DONG_GEO.read_text(encoding="utf-8"))
    gu_cd = {f["properties"]["SIG_KOR_NM"]: f["properties"]["SIG_CD"] for f in gu["features"]}
    by_gu = {}
    for f in dong["features"]:
        p = f["properties"]
        by_gu.setdefault(p["EMD_CD"][:5], {})[p["EMD_KOR_NM"]] = f
    return gu_cd, by_gu


def match_dong(gu, text, gu_cd, by_gu):
    names = by_gu.get(gu_cd.get(gu), {})
    s = str(text or "").replace(" ", "")
    s = re.sub(r"^(서울특별시|서울시)", "", s)
    s = re.sub("^" + re.escape(gu), "", s)
    head = re.match(r"[가-힣0-9]+", s)
    if not head:
        return None
    h = head.group(0)
    for (g, prefix), legal in DONG_ALIAS.items():
        if g == gu and h.startswith(prefix):
            return legal if legal in names else None
    best = None
    for i in range(1, len(h) + 1):
        p = h[:i]
        # 면목5동→면목동, 망우본동→망우동, 가리봉→가리봉동
        for c in (p, re.sub(r"(\D)(\d+|본)동$", r"\1동", p), p + "동"):
            if c in names and (best is None or len(c) > len(best)):
                best = c
    return best


# ---------- 점 배치 ----------
def ring_area_centroid(ring):
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        k = x1 * y2 - x2 * y1
        a += k
        cx += (x1 + x2) * k
        cy += (y1 + y2) * k
    a *= 0.5
    if abs(a) < 1e-12:
        xs, ys = zip(*ring)
        return 0.0, (sum(xs) / len(xs), sum(ys) / len(ys))
    return abs(a), (cx / (6 * a), cy / (6 * a))


def main_ring(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    best = max((p[0] for p in polys), key=lambda r: ring_area_centroid(r)[0])
    return best


def inside(pt, ring):
    x, y = pt
    c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def spread_points(feature, n):
    ring = main_ring(feature["geometry"])
    area, (cx, cy) = ring_area_centroid(ring)
    if not inside((cx, cy), ring):  # 오목한 동: 꼭짓점 평균으로 대체
        xs, ys = zip(*ring)
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    lon_k = 1 / math.cos(math.radians(cy))
    rmax = 0.45 * math.sqrt(area / math.pi)
    pts = []
    golden = math.radians(137.508)
    for i in range(n):
        if n == 1:
            pts.append((cx, cy))
            continue
        r = rmax * math.sqrt((i + 0.5) / n)
        a = i * golden
        for shrink in (1, 0.7, 0.5, 0.3, 0.15):
            p = (cx + r * shrink * math.cos(a) * lon_k, cy + r * shrink * math.sin(a))
            if inside(p, ring):
                break
        else:
            p = (cx, cy)
        pts.append(p)
    return [(round(x, 5), round(y, 5)) for x, y in pts]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src = Path(sys.argv[1])
    base_month = sys.argv[2] if len(sys.argv) > 2 else None
    gu_cd, by_gu = load_dongs()

    ws = load_workbook(src, read_only=True, data_only=True).worksheets[0]
    rows = []
    for r in ws.iter_rows(min_row=5, values_only=True):
        if not r[COL["name"]] or not r[COL["gu"]]:
            continue
        gu = r[COL["gu"]]
        lot = r[COL["addr_lot"]] or ""
        dong = match_dong(gu, lot, gu_cd, by_gu) or match_dong(gu, r[COL["name"]], gu_cd, by_gu)
        rows.append({
            "code": str(r[COL["code"]] or ""),
            "gu": gu,
            "dong": dong,
            "name": r[COL["name"]],
            "addr": r[COL["addr_road"]] or lot,
            "addr_lot": lot,
            "owner": r[COL["owner"]] or "",
            "zone": r[COL["zone_kind"]] or "",
            "biz_type": r[COL["biz_type"]] or "",
            "stage": r[COL["stage"]] or "",
            "old_households": to_int(r[COL["old_households"]]),
            "zone_date": to_iso(r[COL["zone_first"]]),
            "zone_final_date": to_iso(r[COL["zone_final"]]),
            "supply_total": to_int(r[COL["supply_total"]]),
            "supply_sale": to_int(r[COL["supply_sale"]]),
            "supply_rent": to_int(r[COL["supply_rent"]]),
            "dates": {k: to_iso(r[i]) for k, i, _ in DATE_COLS if to_iso(r[i])},
        })

    # 동별로 묶어 점 배치 (같은 입력이면 항상 같은 위치)
    groups = {}
    for x in rows:
        if x["dong"]:
            groups.setdefault((x["gu"], x["dong"]), []).append(x)
    for (gu, dong), items in groups.items():
        items.sort(key=lambda x: x["code"])
        feat = by_gu[gu_cd[gu]][dong]
        for x, (lon, lat) in zip(items, spread_points(feat, len(items))):
            x["lon"], x["lat"] = lon, lat
            x["dong_cd"] = feat["properties"]["EMD_CD"]

    by_gu_count = {}
    for x in rows:
        by_gu_count[x["gu"]] = by_gu_count.get(x["gu"], 0) + 1
    unmatched = [x["name"] for x in rows if not x["dong"]]

    out = {
        "source": "서울특별시 도시정비사업 통계 (서울 열린데이터광장 OA-22856)",
        "base_month": base_month,
        "notice": "참고용 데이터이며 집계 시점·과정에 따라 실제 현황과 차이가 있을 수 있습니다.",
        "location_note": "지도의 점은 지번주소의 법정동 안에 배치한 근사 위치이며, 실제 구역 경계·위치와 다릅니다.",
        "stage_order": STAGE_ORDER,
        "date_labels": [[k, label] for k, _, label in DATE_COLS],
        "count": len(rows),
        "located": len(rows) - len(unmatched),
        "by_gu": dict(sorted(by_gu_count.items(), key=lambda kv: -kv[1])),
        "rows": rows,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT} rows={len(rows)} located={out['located']} unmatched={unmatched}")


if __name__ == "__main__":
    main()
