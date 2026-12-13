#!/usr/bin/env python3
"""서울시 도시정비사업 추진현황 엑셀(★(26년 M월기준) 서울시 정비사업 추진현황.xlsx)을
data/redevelopment.json 으로 변환한다.

사용법: python3 scripts/build_redevelopment.py <엑셀경로> [기준월 예: 2026-06]
- 엑셀 원본은 저장소에 올리지 않는다(공공데이터 원본은 출처 표기 후 재가공).
- 헤더는 2단으로 되어 있어 열 위치(인덱스)로 읽는다. 시트 구조가 바뀌면 COL 상수를 확인할 것.
"""
import json
import sys
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "redevelopment.json"

# 열 인덱스 (0부터). 헤더: CODE, 순번, 자치구, 구역명, 위치, 사업방법, 사업추진단계, 추진단계 ... 공급
COL = {
    "code": 0, "no": 1, "gu": 2, "name": 3,
    "addr_lot": 4, "addr_road": 5,
    "owner": 6, "zone_kind": 7, "biz_type": 8,
    "stage": 9, "old_households": 10,
    "zone_first": 11, "zone_final": 12,
    "supply_total": 23, "supply_sale": 24, "supply_rent": 25,
}
STAGE_ORDER = ["구역지정", "추진위", "조합설립", "건축심의", "사업시행", "관리처분", "이주", "착공", "준공"]


def to_iso(v):
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    return None


def to_int(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src = Path(sys.argv[1])
    base_month = sys.argv[2] if len(sys.argv) > 2 else None

    wb = load_workbook(src, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for r in ws.iter_rows(min_row=5, values_only=True):
        if not r[COL["name"]] or not r[COL["gu"]]:
            continue
        rows.append({
            "code": str(r[COL["code"]] or ""),
            "gu": r[COL["gu"]],
            "name": r[COL["name"]],
            "addr": r[COL["addr_road"]] or r[COL["addr_lot"]] or "",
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
        })

    by_gu = {}
    for x in rows:
        by_gu[x["gu"]] = by_gu.get(x["gu"], 0) + 1

    out = {
        "source": "서울특별시 도시정비사업 통계 (공공데이터포털/서울 열린데이터광장, OA-22856)",
        "base_month": base_month,
        "notice": "참고용 데이터이며 집계 시점·과정에 따라 실제 현황과 차이가 있을 수 있습니다.",
        "stage_order": STAGE_ORDER,
        "count": len(rows),
        "by_gu": dict(sorted(by_gu.items(), key=lambda kv: -kv[1])),
        "rows": rows,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT} rows={len(rows)} gu={len(by_gu)}")


if __name__ == "__main__":
    main()
