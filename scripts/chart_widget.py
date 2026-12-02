"""命令行生成可内联到 Agent 回复的 Chart.js 图表片段。

Usage:
  python scripts/chart_widget.py <session_id> [output.html] [max_points=1200] [chart_types=histogram,category]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)

    from agent import context
    from agent.chart_widget import build_specs, render_widget, session_prefix

    session_id = sys.argv[1]
    extras = sys.argv[2:]
    output_path = None
    max_points = 1200
    chart_types = None
    for extra in extras:
        if extra.startswith("max_points="):
            try:
                max_points = int(extra.split("=", 1)[1])
            except ValueError:
                pass
        elif extra.startswith("chart_types="):
            raw = extra.split("=", 1)[1]
            try:
                chart_types = json.loads(raw)
            except Exception:
                chart_types = [item.strip() for item in raw.split(",") if item.strip()]
        elif output_path is None and not extra.startswith(("max_points=", "chart_types=")):
            output_path = Path(extra)

    meta = context.get_meta(session_id)
    df = context.load_analysis_df(session_id)
    variable_types = meta.get("variable_types")
    roles = meta.get("semantic_roles") or {}
    if variable_types is None and context.has_result(session_id, "profile"):
        variable_types = context.load_result(session_id, "profile").get("variable_types")
    correlation = None
    if context.has_result(session_id, "correlation"):
        correlation = context.load_result(session_id, "correlation")

    specs = build_specs(
        df,
        variable_types=variable_types,
        roles=roles,
        correlation=correlation,
        max_points=max_points,
        chart_types=chart_types,
        prefix=session_prefix(session_id),
    )
    title = meta.get("table_label") or meta.get("source_file") or "交互式图表"
    widget = render_widget(specs, title=str(Path(str(title)).name if isinstance(title, str) else title))
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(widget, encoding="utf-8")
        print(f"WROTE {output_path} ({len(widget)} chars, {len(specs)} charts)")
    else:
        sys.stdout.write(widget)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
