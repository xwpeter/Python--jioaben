# -*- coding: utf-8 -*-
"""Activation data plotting template.

这个脚本用于读取激活过程的 DATA/TXT 数据文件，并按统一模板画出：
1. 横轴：时间，自动从秒换算为分钟；
2. 左 y 轴：光电流；
3. 右 y 轴：Cs 和 O 的源电流。

默认列号按用户需求设置为：第 1 列时间、第 2 列光电流、第 5 列 Cs、第 6 列 O。
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import AutoMinorLocator, MaxNLocator


# 默认输入文件。想固定换成另一个文件时，只需要改这里。
DEFAULT_DATA_FILE = (
    Path(__file__).resolve().parent
    / "1st-1000-1h-CsO"
    / "GaAs-1543-shimoxi-jihuo-405-1st_20260328102909.DATA"
)

# 曲线颜色，按参考图设置：光电流红色、Cs 橙色、O 绿色。
PHOTO_COLOR = "#ff1f1f"
CS_COLOR = "#ee8700"
O_COLOR = "#4b7f2a"


def read_numeric_table(path: Path) -> list[list[float]]:
    """读取数据文件，并只保留能解析成数字的行。

    数据文件第一行通常是中文表头，不能直接转成 float，所以这里会自动跳过。
    不同设备导出的文件编码可能不同，因此按顺序尝试几种常见编码。
    返回值是二维列表：每个子列表代表一行数值数据。
    """
    text = None
    last_error = None
    for encoding in ("utf-8-sig", "gbk", "gb18030", "latin1"):
        try:
            text = path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError as exc:
            last_error = exc

    if text is None:
        raise UnicodeDecodeError(
            last_error.encoding,
            last_error.object,
            last_error.start,
            last_error.end,
            f"无法读取文件编码: {path}",
        )

    rows: list[list[float]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # 同时兼容空格、Tab 和逗号分隔的数据。
        parts = re.split(r"[\s,]+", line)
        try:
            rows.append([float(part) for part in parts])
        except ValueError:
            # 表头或其它非数字行会进入这里，直接跳过。
            continue

    if not rows:
        raise ValueError(f"没有从文件中解析到数值数据: {path}")
    return rows


def column(rows: list[list[float]], one_based_index: int) -> list[float]:
    """按“从 1 开始”的列号提取一整列数据。

    用户习惯说第 1 列、第 2 列；Python 列表索引从 0 开始。
    所以这里统一做 one_based_index - 1 的转换。
    """
    index = one_based_index - 1
    if index < 0:
        raise ValueError("列号必须从 1 开始")
    try:
        return [row[index] for row in rows]
    except IndexError as exc:
        raise ValueError(f"文件列数不足，无法读取第 {one_based_index} 列") from exc


def flatten_initial_ramp_to_peak(values: list[float]) -> list[float]:
    """把 Cs 初始递增阶段直接改成最高值。

    处理逻辑：
    1. 找到这列数据的最高值 peak；
    2. 找到第一次大于 0 的位置，认为是源电流开始打开；
    3. 找到第一次达到 peak 的位置；
    4. 把这两个位置之间的数据全部改成 peak。

    这样原来 500 -> 1000 -> ... -> 4700 的爬升段，
    会被画成一开始就到 4700。
    """
    adjusted = values.copy()
    if not adjusted:
        return adjusted

    peak = max(adjusted)
    if peak <= 0:
        return adjusted

    first_on = next((i for i, value in enumerate(adjusted) if value > 0), None)
    if first_on is None:
        return adjusted

    first_peak = next(
        (i for i in range(first_on, len(adjusted)) if adjusted[i] >= peak),
        None,
    )
    if first_peak is None or first_peak <= first_on:
        return adjusted

    for i in range(first_on, first_peak + 1):
        adjusted[i] = peak
    return adjusted


def source_scale_factor(values: list[float], requested: str) -> float:
    """确定 Cs/O 源电流的换算比例。

    DATA 文件中源电流有时以 500、1000、4700 这类数值记录。
    参考图右轴单位是 A，所以默认 auto 规则是：
    如果最大绝对值大于 100，就自动除以 1000。

    也可以通过命令行参数 --source-scale 手动指定换算比例。
    """
    if requested.lower() != "auto":
        scale = float(requested)
        if scale == 0:
            raise ValueError("--source-scale 不能为 0")
        return scale

    max_abs = max((abs(value) for value in values), default=0)
    return 1000.0 if max_abs > 100 else 1.0


def upper_limit(values: list[float], fallback: float = 1.0) -> float:
    """给 y 轴上限留 8% 空白，避免曲线顶到边框。"""
    maximum = max(values, default=0)
    if maximum <= 0:
        return fallback
    return maximum * 1.08


def plot_file(
    data_file: Path,
    output: Path | None,  #这里可以修改一下输出文件的文件地址
    time_col: int,
    photo_col: int,
    cs_col: int,
    o_col: int,
    source_scale: str,
    keep_cs_ramp: bool,
    show: bool,
) -> Path:
    """读取一个数据文件并生成模板图。"""
    rows = read_numeric_table(data_file)

    # 按列号取数据。时间列原始单位是秒，这里换算成分钟。
    time_min = [value / 60.0 for value in column(rows, time_col)]
    photocurrent = column(rows, photo_col)
    cs_raw = column(rows, cs_col)
    o_raw = column(rows, o_col)

    # 默认削去 Cs 初始递增段；如果命令行加 --keep-cs-ramp，则保留原始爬升。
    if not keep_cs_ramp:
        cs_raw = flatten_initial_ramp_to_peak(cs_raw)

    # 把 Cs/O 原始数值换算到右轴单位。
    scale = source_scale_factor(cs_raw + o_raw, source_scale)
    cs_current = [value / scale for value in cs_raw]
    o_current = [value / scale for value in o_raw]

    # 没有指定输出路径时，图片保存在数据文件旁边。
    if output is None:
        output = data_file.with_name(f"{data_file.stem}_template.png")

    # 字体设置：优先使用 Windows 常见中文字体，避免中文标签显示成方框。
    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "Arial Unicode MS",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["ps.fonttype"] = 42

    # ax_photo 是左 y 轴；ax_source 是共享同一个 x 轴的右 y 轴。
    fig, ax_photo = plt.subplots(figsize=(7.2, 5.2), dpi=150)
    ax_source = ax_photo.twinx()

    # 光电流画在左轴，使用红色实线。
    photo_line = ax_photo.plot(
        time_min,
        photocurrent,
        color=PHOTO_COLOR,
        linewidth=1.6,
        label="光电流",
        zorder=3,
    )[0]

    # Cs 画在右轴，阶梯线更适合表示源电流开关/设定值变化。
    cs_line = ax_source.plot(
        time_min,
        cs_current,
        color=CS_COLOR,
        linewidth=2.0,
        drawstyle="steps-post",
        label="Cs",
        zorder=2,
    )[0]
    # 给 Cs 阶梯区域加非常浅的填充，视觉上接近参考图。
    ax_source.fill_between(
        time_min,
        cs_current,
        0,
        step="post",
        color=CS_COLOR,
        alpha=0.08,
        linewidth=0,
        zorder=1,
    )

    # O 同样画在右轴；如果这一列全为 0，会贴着横轴显示。
    o_line = ax_source.plot(
        time_min,
        o_current,
        color=O_COLOR,
        linewidth=2.0,
        drawstyle="steps-post",
        label="O",
        zorder=2,
    )[0]

    ax_photo.set_xlabel("时间 (min)", fontsize=16)
    ax_photo.set_ylabel("光电流 (μA)", fontsize=16)
    ax_source.set_ylabel("Cs/O源电流 (A)", fontsize=16)

    ax_photo.set_xlim(min(time_min), max(time_min))
    ax_photo.set_ylim(0, upper_limit(photocurrent))
    ax_source.set_ylim(0, upper_limit(cs_current + o_current))

    # 主刻度控制数量，副刻度用于接近论文/基金图的坐标轴样式。
    ax_photo.xaxis.set_major_locator(MaxNLocator(nbins=6))
    ax_photo.yaxis.set_major_locator(MaxNLocator(nbins=6))
    ax_source.yaxis.set_major_locator(MaxNLocator(nbins=6))
    ax_photo.xaxis.set_minor_locator(AutoMinorLocator(2))
    ax_photo.yaxis.set_minor_locator(AutoMinorLocator(2))
    ax_source.yaxis.set_minor_locator(AutoMinorLocator(2))

    # 坐标轴刻度向内，顶部也显示刻度。
    for axis in (ax_photo, ax_source):
        axis.tick_params(
            which="major",
            direction="in",
            length=6,
            width=1.2,
            labelsize=13,
            top=True,
        )
        axis.tick_params(which="minor", direction="in", length=3, width=1.0, top=True)

    # 加粗坐标轴边框。
    for spine in ax_photo.spines.values():
        spine.set_linewidth(1.4)
    for spine in ax_source.spines.values():
        spine.set_linewidth(1.4)

    # 图例放在图框上方，避免压住曲线。
    ax_photo.legend(
        [photo_line, cs_line, o_line],
        ["光电流", "Cs", "O"],
        loc="upper center",
        bbox_to_anchor=(0.5, 1.12),
        ncol=3,
        frameon=False,
        fontsize=11,
        handlelength=2.5,
    )

    fig.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    # 以 600 dpi 保存，适合论文或基金图使用。
    fig.savefig(output, dpi=600, bbox_inches="tight")

    if show:
        plt.show()
    plt.close(fig)
    return output


def main() -> None:
    """命令行入口。

    直接运行脚本会使用 DEFAULT_DATA_FILE。
    如果在命令后面额外写一个文件路径，就会改画那个文件。
    """
    parser = argparse.ArgumentParser(
        description="Plot photocurrent, Cs current, and O current from activation data."
    )
    parser.add_argument(
        "data_file",
        nargs="?",
        type=Path,
        default=DEFAULT_DATA_FILE,
        help="输入数据文件，默认使用脚本顶部 DEFAULT_DATA_FILE",
    )
    parser.add_argument("-o", "--output", type=Path, help="输出图片路径")
    parser.add_argument("--time-col", type=int, default=1, help="时间列，默认第 1 列")
    parser.add_argument("--photo-col", type=int, default=2, help="光电流列，默认第 2 列")
    parser.add_argument("--cs-col", type=int, default=5, help="Cs 列，默认第 5 列")
    parser.add_argument("--o-col", type=int, default=6, help="O 列，默认第 6 列")
    parser.add_argument(
        "--source-scale",
        default="auto",
        help="源电流换算比例，auto 时大于 100 的数据自动除以 1000",
    )
    parser.add_argument(
        "--keep-cs-ramp",
        action="store_true",
        help="保留 Cs 初始递增段，不改成最高值",
    )
    parser.add_argument("--show", action="store_true", help="保存后显示图窗")

    args = parser.parse_args()
    output = plot_file(
        data_file=args.data_file,
        output=args.output,
        time_col=args.time_col,
        photo_col=args.photo_col,
        cs_col=args.cs_col,
        o_col=args.o_col,
        source_scale=args.source_scale,
        keep_cs_ramp=args.keep_cs_ramp,
        show=args.show,
    )
    print(output)


if __name__ == "__main__":
    main()
