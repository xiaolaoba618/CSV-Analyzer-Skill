"""从 session 数据生成 Chart.js 交互式图表片段，供 Agent 在对话中内联展示。

设计来源于 CSV Analyzer app 的 dashboard_generator：
原始表数据 -> 精简 payload -> Chart.js 配置。这里只保留对话内展示所需的少量图，
输出为可直接交给 show_widget 的 HTML fragment（无 html/head/body）。
"""
from __future__ import annotations

import hashlib
import html
import json
import math
from typing import Any

_SWATCH_COLORS = ["#7F77DD", "#1D9E75", "#BA7517", "#D85A30", "#378ADD", "#639922"]
_LINE_COLORS_DARK = ["#AFA9EC", "#9FE1CB", "#FAC775", "#F09595", "#85B7EB", "#C0DD97"]
_LINE_COLORS_LIGHT = ["#534AB7", "#0F6E56", "#854F0B", "#A32D2D", "#185FA5", "#3B6D11"]
_POINT_STYLES = ["circle", "rect", "triangle", "rectRot", "star", "cross"]


def _finite_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: float, digits: int = 4) -> float:
    return round(value, digits)


def _sample(items: list[Any], max_points: int) -> list[Any]:
    if max_points <= 0 or len(items) <= max_points:
        return items
    if max_points == 1:
        return [items[0]]
    last = len(items) - 1
    return [items[int(i * last / (max_points - 1))] for i in range(max_points)]


def _histogram(values: list[float], bins: int = 16) -> tuple[list[str], list[int]]:
    finite = [v for v in values if v is not None]
    if not finite:
        return [], []
    low, high = min(finite), max(finite)
    if low == high:
        return [f"{_round(low, 2)}"], [len(finite)]
    width = (high - low) / bins
    counts = [0] * bins
    for value in finite:
        index = min(bins - 1, int((value - low) / width))
        counts[index] += 1
    labels = [f"{_round(low + i * width, 2)}–{_round(low + (i + 1) * width, 2)}" for i in range(bins)]
    return labels, counts


def _column_info(variable_types: dict[str, Any] | None, roles: dict[str, Any] | None,
                 column: str) -> tuple[str, str]:
    info = (variable_types or {}).get(column, {}) or {}
    detected = str(info.get("detected_type", ""))
    role = (roles or {}).get(column) or info.get("semantic_role") or ""
    return detected, str(role)


def _safe_dataframe(df: Any) -> Any:
    if hasattr(df, "copy"):
        return df
    raise ValueError("interactive_charts requires a pandas DataFrame session")


def build_specs(df: Any, variable_types: dict[str, Any] | None = None,
                roles: dict[str, Any] | None = None, correlation: Any = None,
                max_points: int = 1200, chart_types: list[str] | None = None,
                prefix: str = "cw") -> list[dict[str, Any]]:
    """构造精简的图表配置。只生成能回答问题的少量图，不堆满。"""
    df = _safe_dataframe(df)
    wanted = {str(t).lower() for t in chart_types} if chart_types else None
    numeric: list[str] = []
    categorical: list[str] = []
    time_column: str | None = None

    for column in df.columns:
        name = str(column)
        detected, role = _column_info(variable_types, roles, name)
        if role in {"identifier", "attribute_date"}:
            continue
        if detected in {"numeric", "categorical_numeric"} and role != "dimension":
            numeric.append(name)
        elif detected in {"categorical", "binary", "boolean", "text", "categorical_text"}:
            categorical.append(name)
        if role == "event_time" or detected in {"datetime", "time_index"}:
            time_column = time_column or name

    specs: list[dict[str, Any]] = []

    def allowed(kind: str) -> bool:
        return wanted is None or kind in wanted

    if allowed("histogram"):
        for index, column in enumerate(numeric[:2]):
            values = [_finite_float(v) for v in _sample(df[column].tolist(), max_points)]
            labels, counts = _histogram(values)
            if labels:
                specs.append({
                    "id": f"{prefix}-hist-{index}",
                    "kind": "bar",
                    "title": f"{column} 分布",
                    "labels": labels,
                    "datasets": [{"label": "频数", "data": counts, "color": index}],
                    "xTitle": column,
                    "yTitle": "频数",
                })

    if allowed("category"):
        for index, column in enumerate(categorical[:2]):
            series = df[column].dropna().astype(str)
            counts = series.value_counts().head(12)
            if counts.empty:
                continue
            specs.append({
                "id": f"{prefix}-cat-{index}",
                "kind": "bar",
                "title": f"{column} 取值占比",
                "labels": [str(v) for v in counts.index],
                "datasets": [{"label": "数量", "data": [int(v) for v in counts.values], "color": index + 2}],
                "xTitle": column,
                "yTitle": "数量",
            })

    if allowed("time") and time_column and numeric:
        subset = df[[time_column] + numeric[:2]].copy()
        subset = subset.sort_values(by=time_column, kind="stable")
        subset = _sample(subset.to_dict(orient="records"), max_points)
        labels = [str(row.get(time_column, ""))[:16] for row in subset]
        datasets = []
        for index, column in enumerate(numeric[:2]):
            values = [_finite_float(row.get(column)) for row in subset]
            if any(v is not None for v in values):
                datasets.append({
                    "label": column,
                    "data": [_round(v, 4) if v is not None else None for v in values],
                    "color": index,
                })
        if datasets:
            specs.append({
                "id": f"{prefix}-time",
                "kind": "line",
                "title": f"{time_column} 趋势",
                "labels": labels,
                "datasets": datasets,
                "xTitle": time_column,
                "yTitle": "数值",
            })

    if allowed("scatter") and len(numeric) >= 2:
        x_col, y_col = numeric[0], numeric[1]
        rows = _sample(df[[x_col, y_col]].to_dict(orient="records"), max_points)
        points = []
        for row in rows:
            x = _finite_float(row.get(x_col))
            y = _finite_float(row.get(y_col))
            if x is not None and y is not None:
                points.append({"x": _round(x, 4), "y": _round(y, 4)})
        if points:
            specs.append({
                "id": f"{prefix}-scatter",
                "kind": "scatter",
                "title": f"{y_col} 与 {x_col}",
                "datasets": [{"label": f"{y_col} vs {x_col}", "data": points, "color": 1}],
                "xTitle": x_col,
                "yTitle": y_col,
            })

    if allowed("correlation") and correlation:
        pairs: list[tuple[str, str, float]] = []
        matrix = None
        if isinstance(correlation, dict):
            for method in ("spearman", "pearson"):
                candidate = correlation.get(method)
                if isinstance(candidate, dict):
                    matrix = candidate.get("correlation")
                if matrix is not None:
                    break
        if hasattr(matrix, "columns") and hasattr(matrix, "iloc"):
            columns = [str(c) for c in matrix.columns][:12]
            for i, left in enumerate(columns):
                for j, right in enumerate(columns[i + 1:], start=i + 1):
                    value = _finite_float(matrix.iloc[i, j])
                    if value is not None:
                        pairs.append((left, right, value))
        pairs.sort(key=lambda item: abs(item[2]), reverse=True)
        pairs = pairs[:12]
        if pairs:
            specs.append({
                "id": f"{prefix}-corr",
                "kind": "bar",
                "title": "相关性最强的变量对",
                "labels": [f"{left} × {right}" for left, right, _ in pairs],
                "datasets": [{"label": "相关系数", "data": [_round(v, 3) for _, _, v in pairs], "color": 3}],
                "xTitle": "变量对",
                "yTitle": "相关系数",
            })

    return specs


def render_widget(specs: list[dict[str, Any]], title: str = "交互式图表") -> str:
    """把图表配置渲染为可内联到 Agent 回复的 HTML fragment。"""
    if not specs:
        return ""

    cards: list[str] = []
    for spec in specs:
        chart_id = str(spec["id"])
        label = html.escape(str(spec.get("title", "图表")))
        legend = "".join(
            '<span style="display:flex;align-items:center;gap:6px;">'
            f'<span style="width:10px;height:10px;border-radius:2px;background:{_SWATCH_COLORS[int(d.get("color", i)) % len(_SWATCH_COLORS)]};"></span>'
            f'{html.escape(str(d.get("label", "系列")))}</span>'
            for i, d in enumerate(spec.get("datasets", []))
        )
        height = 360 if spec.get("kind") == "bar" and len(spec.get("labels", [])) > 8 else 300
        cards.append(
            '<div style="background:var(--color-background-primary);border:0.5px solid var(--color-border-tertiary);'
            'border-radius:var(--border-radius-lg);padding:1rem 1.25rem;min-width:0;">'
            f'<div style="font-size:13px;font-weight:500;margin-bottom:8px;">{label}</div>'
            f'<div style="display:flex;flex-wrap:wrap;gap:16px;margin-bottom:8px;font-size:12px;color:var(--color-text-secondary);">{legend}</div>'
            f'<div style="position:relative;width:100%;height:{height}px;">'
            f'<canvas id="{html.escape(chart_id, quote=True)}" role="img" aria-label="{label}">'
            f'{label}</canvas></div></div>'
        )

    payload = json.dumps(specs, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
    safe_title = html.escape(str(title))
    return (
        '<h2 class="sr-only">交互式图表：' + safe_title + '</h2>'
        '<style>.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}</style>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px;">'
        + "".join(cards)
        + '</div>'
        '<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>'
        '<script>(function(){'
        'var specs=' + payload + ';'
        'var dark=window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches;'
        'var pal=dark?[' + ",".join(json.dumps(c) for c in _LINE_COLORS_DARK) + ']:[' + ",".join(json.dumps(c) for c in _LINE_COLORS_LIGHT) + '];'
        'var text=dark?"#D3D1C7":"#444441";'
        'var grid=dark?"rgba(255,255,255,.10)":"rgba(0,0,0,.08)";'
        'var styles=' + json.dumps(_POINT_STYLES) + ';'
        'specs.forEach(function(spec,i){'
        'var canvas=document.getElementById(spec.id);if(!canvas||!window.Chart)return;'
        'var kind=spec.kind==="line"?"line":spec.kind==="scatter"?"scatter":"bar";'
        'var datasets=(spec.datasets||[]).map(function(d,di){'
        'var color=pal[(d.color===undefined?di:d.color)%pal.length];'
        'var base={label:d.label||"系列",data:d.data,borderColor:color,backgroundColor:kind==="bar"?color+"CC":color,'
        'borderWidth:kind==="bar"?1:2,borderDash:di%3===1?[5,4]:di%3===2?[2,3]:[],'
        'pointStyle:styles[di%styles.length],pointRadius:kind==="scatter"?3:0};'
        'if(kind==="line"){base.tension=.25;base.fill=false;}'
        'return base;});'
        'var scaleX={ticks:{color:text,autoSkip:(spec.labels||[]).length>12,maxRotation:45},grid:{color:grid}};'
        'var scaleY={ticks:{color:text},grid:{color:grid}};'
        'if(spec.xTitle)scaleX.title={display:true,text:spec.xTitle,color:text};'
        'if(spec.yTitle)scaleY.title={display:true,text:spec.yTitle,color:text};'
        'new Chart(canvas,{type:kind,data:{labels:spec.labels||undefined,datasets:datasets},'
        'options:{responsive:true,maintainAspectRatio:false,'
        'plugins:{legend:{display:false}},scales:{x:scaleX,y:scaleY}}});'
        '});})();</script>'
    )


def session_prefix(session_id: str) -> str:
    digest = hashlib.md5(str(session_id).encode("utf-8")).hexdigest()[:6]
    return f"cw{digest}"
