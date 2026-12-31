"""Draw reports/method_comparison.json as reports/method_comparison.svg (static, for the report)."""
import json
from html import escape
from scripts.run_dynamic import ROOT
from scripts.compare_methods import METHODS, TITLES

COLORS = {"fixed": "#257de0", "semantic": "#f47230", "full": "#00b894"}
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
PANELS = [("recall", "合格成員找回率（越高越好）", True), ("false_join_rate", "錯誤入組率（越低越好）", True),
          ("incompatible_sent", "不相容命令派送數（越低越好）", False), ("wrong_execution", "範圍外設備誤執行數（越低越好）", False)]
WIDTH, PLOT_X, PLOT_W, PANEL_W, PANEL_H = 920, 112, 260, 440, 140


def text(x, y, value, size=13, color=INK, anchor="start", weight=400):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(value))}</text>'


def bar(x, y, w, h, color):
    r = min(4, w)
    return f'<path d="M{x},{y}h{w-r:.1f}a{r},{r} 0 0 1 {r},{r}v{h-2*r}a{r},{r} 0 0 1 -{r},{r}h-{w-r:.1f}z" fill="{color}"/>'


def draw(report):
    methods = [m for m in METHODS if report["methods"].get(m, {}).get("summary")]
    stages = len(report["methods"][methods[0]]["rows"])
    out = [text(24, 34, "三種分組方法比較：下課後關閉二樓教室照明", 18, weight=700),
           text(24, 56, f"相同設備與 {stages} 個事件階段的合計；正確成員清單為事先人工設定", 13, MUTED)]
    for i, (key, title, percent) in enumerate(PANELS):
        ox, oy = 24 + (i % 2) * PANEL_W, 84 + (i // 2) * (PANEL_H + 16)
        values = {m: report["methods"][m]["summary"][key] for m in methods}
        top = 1 if percent else max(1, *values.values())
        out.append(text(ox, oy + 12, title, 14, weight=700))
        out.append(f'<line x1="{ox+PLOT_X}" x2="{ox+PLOT_X}" y1="{oy+24}" y2="{oy+PANEL_H-16}" stroke="{GRID}"/>')
        for row, method in enumerate(methods):
            y, w = oy + 30 + row * 32, PLOT_W * values[method] / top
            out.append(text(ox + PLOT_X - 8, y + 14, TITLES[method], 13, MUTED, "end"))
            if w:
                out.append(bar(ox + PLOT_X, y, w, 20, COLORS[method]))
            label = f"{values[method]:.1%}" if percent else values[method]
            out.append(text(ox + PLOT_X + w + 8, y + 14, label, 13, weight=700))
    height = 84 + 2 * (PANEL_H + 16) + 8
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
            f'font-family="system-ui, \'Microsoft JhengHei\', \'Noto Sans TC\', \'Noto Sans CJK TC\', sans-serif">'
            f'<rect width="100%" height="100%" fill="#ffffff"/>{"".join(out)}</svg>')


def main():
    report = json.loads((ROOT/"reports/method_comparison.json").read_text(encoding="utf-8"))
    target = ROOT/"reports/method_comparison.svg"
    target.write_text(draw(report), encoding="utf-8")
    print("Written:", target.relative_to(ROOT))


if __name__ == "__main__":
    main()
