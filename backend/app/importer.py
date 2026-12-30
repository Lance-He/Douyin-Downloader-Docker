"""订阅导出（CSV）与导入文本解析。

CSV 列：主页链接,昵称,备注,启用（启用为 是/否），UTF-8 带 BOM、CRLF，Excel 可直接打开。
以 = + - @ 及制表符、回车开头的昵称和备注加 ' 前缀，防止被 Excel 当公式执行；导入时去掉，往返内容不变。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from .errors import validation

HEADERS = ("主页链接", "昵称", "备注", "启用")
FORMULA = ("=", "+", "-", "@", "\t", "\r")
MAX_ITEMS = 2000
MAX_BYTES = 2 * 1024 * 1024
INPUT_MAX = 200
REMARK_MAX = 200
NICKNAME_MAX = 100
_TRUE = {"是", "true", "1", "yes", "y", "启用", "开"}
_FALSE = {"否", "false", "0", "no", "n", "停用", "关", "禁用"}


def protect(value: str) -> str:
    """导出：可能被当成公式的值加 ' 前缀（连同本来就以 ' 开头的，保证往返不变）。"""
    if value and value.lstrip("'").startswith(FORMULA):
        return "'" + value
    return value


def unprotect(value: str) -> str:
    if value.startswith("'") and value.lstrip("'").startswith(FORMULA):
        return value[1:]
    return value


def export_csv(rows: list[tuple[str, str | None, str, bool]]) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(HEADERS)
    for url, nickname, remark, enabled in rows:
        w.writerow([url, protect(nickname or ""), protect(remark or ""), "是" if enabled else "否"])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


@dataclass
class Entry:
    line: int
    input: str
    link: str
    nickname: str | None
    remark: str
    enabled: bool
    error: str | None = None  # 解析阶段就能确定的 invalid 原因


def _enabled(v: str) -> bool | None:
    s = v.strip().lower()
    if not s:
        return True
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    return None


def _clip(s: str) -> str:
    return s if len(s) <= INPUT_MAX else s[:INPUT_MAX]


def _csv_header(first_line: str) -> list[str] | None:
    try:
        cells = next(csv.reader([first_line]))
    except (csv.Error, StopIteration):
        return None
    cells = [c.strip().lstrip("\ufeff") for c in cells]
    return cells if "主页链接" in cells else None


def parse_text(text: str) -> list[Entry]:
    """解析导入文本。为空、超过 2000 条或 2 MB 抛 422（fields.text）。"""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_BYTES:
        raise validation("内容超过 2 MB", {"text": "内容超过 2 MB，请分批导入"})
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    first = next((ln for ln in lines if ln.strip()), None)
    if first is None:
        raise validation("没有可导入的内容", {"text": "没有可导入的内容"})
    entries: list[Entry] = []
    header = _csv_header(first)
    if header is not None:
        reader = csv.reader(io.StringIO(text, newline=""))
        cols: dict[str, int] | None = None
        rec = 0
        for row in reader:
            if not any(c.strip() for c in row):
                if cols is not None:
                    rec += 1
                continue
            if cols is None:
                names = [c.strip().lstrip("\ufeff") for c in row]
                cols = {n: i for i, n in enumerate(names) if n in HEADERS and n not in ()}
                continue
            rec += 1

            def cell(name: str, row: list[str] = row) -> str:
                i = cols.get(name)  # type: ignore[union-attr]
                return row[i] if i is not None and i < len(row) else ""

            link = cell("主页链接").strip()
            nickname = unprotect(cell("昵称").strip()) or None
            remark = unprotect(cell("备注").strip())
            en = _enabled(cell("启用"))
            err = None
            if not link:
                err = "缺少主页链接"
            elif en is None:
                err = "“启用”应为“是”或“否”"
            elif len(remark) > REMARK_MAX:
                err = f"备注不能超过 {REMARK_MAX} 字"
            if nickname and len(nickname) > NICKNAME_MAX:
                nickname = nickname[:NICKNAME_MAX]
            entries.append(Entry(rec, _clip(",".join(row)), link, nickname, remark, True if en is None else en, err))
            if len(entries) > MAX_ITEMS:
                break
    else:
        for no, ln in enumerate(lines, start=1):
            s = ln.strip()
            if not s:
                continue
            entries.append(Entry(no, _clip(s), s, None, "", True))
            if len(entries) > MAX_ITEMS:
                break
    if not entries:
        raise validation("没有可导入的内容", {"text": "没有可导入的内容"})
    if len(entries) > MAX_ITEMS:
        raise validation(f"一次最多导入 {MAX_ITEMS} 条", {"text": f"超过 {MAX_ITEMS} 条，请分批导入"})
    return entries
