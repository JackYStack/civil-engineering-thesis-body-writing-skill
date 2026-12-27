"""生成 53° 归档算例的 A4 选图校样。独立可选，依赖 matplotlib 和微软雅黑。"""
import argparse
import io
from pathlib import Path

import evidence
import opening
import research


def page():
    import matplotlib as mpl
    from matplotlib.figure import Figure
    from matplotlib.font_manager import findfont
    findfont("Microsoft YaHei", fallback_to_default=False)
    mpl.rcParams.update({"font.family": "Microsoft YaHei", "font.size": 8, "pdf.fonttype": 42,
                         "axes.unicode_minus": False, "axes.linewidth": .55,
                         "xtick.major.width": .5, "ytick.major.width": .5})
    navy, rust, ink, grey = "#164F75", "#BD5319", "#142C40", "#465F70"
    proof = evidence.report()
    f = {k: v["数值"] for k, v in proof["主张"].items()}
    source = opening.histories()
    seq = source[15, 0, .03]
    lo, hi = research.bracket(seq, "wallUm", "edgeUm")
    wall, edge, peak, full = opening.events(seq)
    if (wall, edge) != (f["A首达"], f["B首达"]) or not wall < edge < lo < hi < peak < full:
        raise ValueError("图中事件顺序与原件不符，需重新选图")
    x, a, b = zip(*evidence.load_record()[1])
    fig = Figure(figsize=(210/25.4, 297/25.4))

    def text(x, y, s, size=9, color=ink, bold=False, ha="left"):
        fig.text(x/210, 1-y/297, s, fontsize=size, color=color, ha=ha, va="top",
                 fontweight="bold" if bold else "normal")

    def panel(left, top, width, height):
        ax = fig.add_axes([left/210, 1-(top+height)/297, width/210, height/297])
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color(grey)
        ax.grid(axis="y", color="#D9E1E5", lw=.4)
        ax.set_axisbelow(True)
        ax.tick_params(colors=ink, pad=2, length=2)
        return ax

    text(25, 16, "夹心墙板    /    53° BFRP 斜杆受拉", 9, navy, True)
    text(185, 16, "预设裂面有限元计算     /     选图校样", 8, grey, ha="right")
    text(25, 25, "两处开口的初始软化次序与后续变化", 16, ink, True)
    text(25, 37, "直径 10 mm，短端锚深 40 mm，保护层 10 mm，另三侧边距 15 mm，无横向弹簧。", 9)
    text(25, 43, f"加载步长 0.03 mm。初始软化阈值为 {opening.START:g} μm，按首次达限的记录帧比较。", 9)
    text(25, 55, "A    两处开口历程", 11, ink, True)
    text(185, 56, "推荐用于比较首达与终点    ·    整图试排 150 mm", 8, grey, ha="right")
    for i, (left, n) in enumerate([(41, 15), (121, len(x))]):
        ax = panel(left, 68, 58, 32)
        for data, color, mark, line, name in [(a, navy, "o", "-", "孔壁"), (b, rust, "s", "--", "外缘")]:
            ax.plot(x[:n], data[:n], line, label=name, color=color, lw=1.2, marker=mark,
                    ms=2.4, markevery=1 if not i else 5)
        ax.set_ylabel("开口 / μm", labelpad=3)
        ax.set_xlabel("板间滑移 / mm", labelpad=2)
        ax.legend(frameon=False, loc="upper left", handlelength=2, borderpad=.15)
        if i == 0:
            ax.set(xlim=(0, .46), ylim=(0, 2.5), xticks=[0, .09, .18, .27, .36, .45])
            ax.axhline(opening.START, color=grey, lw=.7, ls=":")
            for d, series, color in [(wall, a, navy), (edge, b, rust)]:
                y = series[x.index(d)]
                ax.scatter(d, y, facecolors="white", edgecolors=color, s=18, zorder=3)
                ax.annotate(f"{d:.2f}", (d, y), xytext=(-20, 7), textcoords="offset points", color=color)
        else:
            ax.set(xlim=(0, 1.91), ylim=(0, 130), xticks=[0, .5, 1, 1.5, 1.86])
            for series, color in [(a, navy), (b, rust)]:
                ax.annotate(f"{series[-1]:.2f}", (x[-1], series[-1]), xytext=((-18, -23) if series is a else (-30, 3)),
                            textcoords="offset points", color=color)
    text(70, 113, "（a）加载初期，虚点线为阈值", 8.5, ha="center")
    text(150, 113, "（b）全程与终点读数", 8.5, ha="center")

    text(25, 129, "B    外缘与孔壁的开口差", 10, ink, True)
    text(123, 129, "C    首次达限的记录滑移", 10, ink, True)
    ax = panel(40, 142, 67, 32)
    subset = [(d, v-u) for d, u, v in zip(x, a, b) if .9 <= d <= 1.2]
    ax.plot(*zip(*subset), "-o", color=navy, lw=1.1, ms=3)
    ax.axhline(0, color=grey, lw=.7)
    ax.axvspan(lo, hi, color=rust, alpha=.14)
    ax.set(xticks=[.9, .96, 1.02, 1.08, 1.14, 1.20], xlabel="板间滑移 / mm", ylabel="外缘减孔壁 / μm")
    ax.text(.04, .88, f"换序区间 {lo:g}–{hi:g} mm", transform=ax.transAxes, fontsize=8, color=ink)
    ax = panel(137, 142, 43, 32)
    for j, (d, c, marker) in enumerate([(edge, rust, "s"), (wall, navy, "o")]):
        ax.plot([0, d], [j, j], color=c, lw=1.1)
        ax.plot(d, j, marker, color=c, ms=4)
        ax.text(d, j+.16, f"{d:.2f}", color=c, ha="center")
    ax.set(xlim=(0, .47), ylim=(-.42, 1.6), xlabel="板间滑移 / mm",
           xticks=[0, .1, .2, .3, .4], yticks=[0, 1], yticklabels=["外缘", "孔壁"])
    text(25, 192, "89 mm    便于定位换序，省略两处绝对值。", 8, grey)
    text(123, 192, "62 mm    突出首达差，省略后期历程。", 8, grey)

    text(25, 207, "D    同一加载轴上的四类事件", 10, ink, True)
    text(185, 208, "150 mm    区分事件次序，省略开口幅值。", 8, grey, ha="right")
    ax = panel(33, 219, 144, 21)
    ax.set(xlim=(0, 1.86), ylim=(0, 1), xticks=[0, .3, .6, .9, 1.2, 1.5, 1.86],
           yticks=[], xlabel="板间滑移 / mm")
    ax.spines.left.set_visible(False)
    for d, s, h, c in [(wall, "孔壁首达", .74, navy), (edge, "外缘首达", .32, rust),
                       (hi, "外缘首次超过孔壁", .74, rust), (peak, "全预设面峰值移至外缘", .32, ink)]:
        ax.plot([d, d], [0, h], color=c, lw=.85, ls=":" if d == hi else "-")
        ax.plot(d, h, "o", color=c, ms=3)
        ax.text(d+.04, h, f"{s}  {d:.2f}", va="center", color=c)
    text(25, 260, f"两点开口次序在 {lo:g}–{hi:g} mm 之间改变。全预设面的峰值在 {peak:g} mm 时首次移至外缘。", 9)
    text(25, 267, "实物表面裂纹的先后仍需两处同步观测。", 9)
    text(25, 278, f"数据    入口开口历程.csv     /     {len(x)} 帧    ·    100% 打印，图幅含轴标与留白，均为试排值", 8, grey)
    buffer = io.BytesIO()
    fig.savefig(buffer, format="pdf", metadata={"CreationDate": None})
    return buffer.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="新 PDF 路径，已有文件不会覆盖")
    dest = parser.parse_args().output
    data = page()
    with dest.open("xb") as f:
        f.write(data)
