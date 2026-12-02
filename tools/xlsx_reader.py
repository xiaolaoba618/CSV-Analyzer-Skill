"""零依赖 .xlsx 读取：仅用标准库 zipfile + xml.etree 解析表格。

之所以不用 openpyxl：本 skill 强调“拖入即用、不额外装包”，而 many 环境
并没有 openpyxl。若环境里恰好有 openpyxl，data_loader 会优先走 pandas 路径
（类型更准）；本模块是可靠的兜底，也用于“先列出 sheet 名”的轻量探测。

支持的 xlsx 要素：
- 多 sheet（workbook.xml + workbook.xml.rels 映射）
- 共享字符串 sharedStrings.xml（含富文本多段拼接）
- 内联字符串 t="inlineStr"
- 布尔 t="b"、错误 t="e"、数字
- 日期：从 styles.xml 的 numFmt 识别日期样式，按 Excel 序列号转成 datetime
- 稀疏列：按单元格 r="C5" 的列字母定位，空洞补 None
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}
M = "{%s}" % NS["m"]
R = "{%s}" % NS["r"]

# Excel 1900 日期系统的序列基准（已含 1900 闰年 bug 的补偿）
_EXCEL_EPOCH = datetime(1899, 12, 30)
# 常见内置日期时间格式 id
_BUILTIN_DATE_FMT_IDS = set(range(14, 23)) | set(range(45, 48)) | {27, 30, 36, 50, 57}
_DATE_FMT_RE = re.compile(r"(?<!\\)[ymdhs]", re.IGNORECASE)


def _col_index(ref: str) -> int:
    """'A1' -> 0, 'C5' -> 2。"""
    letters = re.match(r"([A-Za-z]+)", ref or "")
    if not letters:
        return 0
    idx = 0
    for ch in letters.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    out: list[str] = []
    for si in root.findall(f"{M}si"):
        # 富文本可能有多段 <t>，全部拼接
        out.append("".join(t.text or "" for t in si.iter(f"{M}t")))
    return out


def _date_styles(zf: zipfile.ZipFile) -> set[int]:
    """返回“属于日期/时间格式”的 cellXfs 样式索引集合。"""
    if "xl/styles.xml" not in zf.namelist():
        return set()
    root = ET.fromstring(zf.read("xl/styles.xml"))
    custom: dict[int, str] = {}
    numfmts = root.find(f"{M}numFmts")
    if numfmts is not None:
        for fmt in numfmts.findall(f"{M}numFmt"):
            try:
                custom[int(fmt.get("numFmtId"))] = fmt.get("formatCode") or ""
            except (TypeError, ValueError):
                pass
    result: set[int] = set()
    cell_xfs = root.find(f"{M}cellXfs")
    if cell_xfs is None:
        return result
    for idx, xf in enumerate(cell_xfs.findall(f"{M}xf")):
        try:
            fmt_id = int(xf.get("numFmtId", 0))
        except (TypeError, ValueError):
            continue
        code = custom.get(fmt_id, "")
        # 去掉被引号包裹的字面量后再判断，避免 "yyyy" 这类文本被误判
        stripped = re.sub(r'"[^"]*"', "", code)
        if fmt_id in _BUILTIN_DATE_FMT_IDS or _DATE_FMT_RE.search(stripped):
            result.add(idx)
    return result


def list_sheets(path: str | Path) -> list[dict[str, str]]:
    """返回 [{"name": sheet名, "target": 内部xml路径}, ...]，按工作簿顺序。"""
    with zipfile.ZipFile(path) as zf:
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.get("Id"): rel.get("Target") for rel in rels}
        sheets: list[dict[str, str]] = []
        container = wb.find(f"{M}sheets")
        if container is None:
            return sheets
        for sh in container.findall(f"{M}sheet"):
            name = sh.get("name") or ""
            rid = sh.get(f"{R}id")
            target = rel_map.get(rid, "") if rid else ""
            if target.startswith("/"):
                internal = target.lstrip("/")
            else:
                internal = "xl/" + target.lstrip("/")
            sheets.append({"name": name, "target": internal})
        return sheets


def _cell_value(cell: ET.Element, shared: list[str], date_styles: set[int]) -> Any:
    ctype = cell.get("t")
    if ctype == "inlineStr":
        node = cell.find(f"{M}is")
        if node is None:
            return None
        return "".join(t.text or "" for t in node.iter(f"{M}t"))

    value_node = cell.find(f"{M}v")
    raw = value_node.text if value_node is not None else None
    if raw is None:
        return None
    if ctype == "s":
        try:
            return shared[int(raw)]
        except (ValueError, IndexError):
            return raw
    if ctype == "b":
        return raw == "1"
    if ctype == "e":
        return raw  # 错误值如 #DIV/0!，原样保留为字符串
    try:
        style = int(cell.get("s", 0))
    except (TypeError, ValueError):
        style = 0
    if style in date_styles:
        try:
            return _EXCEL_EPOCH + timedelta(days=float(raw))
        except (ValueError, OverflowError):
            return raw
    # 数字：能转 float 就转，整数再收成 int
    try:
        number = float(raw)
        return int(number) if number.is_integer() and abs(number) < 1e15 else number
    except ValueError:
        return raw


def read_sheet(path: str | Path, target: str) -> list[list[Any]]:
    """读取指定 sheet 的全部行，返回二维列表（首行为表头）。"""
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        date_styles = _date_styles(zf)
        root = ET.fromstring(zf.read(target))
        sheet_data = root.find(f"{M}sheetData")
        if sheet_data is None:
            return []
        rows: list[list[Any]] = []
        for row in sheet_data.findall(f"{M}row"):
            cells: dict[int, Any] = {}
            for cell in row.findall(f"{M}c"):
                idx = _col_index(cell.get("r", ""))
                cells[idx] = _cell_value(cell, shared, date_styles)
            if not cells:
                rows.append([])
                continue
            width = max(cells) + 1
            rows.append([cells.get(i) for i in range(width)])
        # 去掉尾部完全空行
        while rows and all(v is None for v in rows[-1]):
            rows.pop()
        return rows
