"""judge_corr stats 의 결과를 그림으로. 사람이 피처를 고를 때 보는 것이라 이름은 우리말.

    python -m fogmap.judge_corr_draw --work F --out 그림폴더
"""
import argparse
import math
from pathlib import Path

from fogmap import judge_mix as jm
from fogmap import judge_more as jr
from fogmap import judge_select as js
from fogmap.judge_corr import KIND, NAMES, NOW, label, left_of, rows_of

INK, SOFT, GRID, BLUE, RED, GRAY = "#222222", "#6b6b6b", "#e6e6e6", "#2a78d6", "#dc3c3d", "#9a9a9a"
TODAY = {"name", *NOW}


def setup():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "font.size": 12, "text.color": INK, "axes.labelcolor": INK,
                         "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": GRID})
    return plt


def shown(name):
    return NAMES[name] + (" (지금)" if name in TODAY else "")


def save(plt, fig, path, note):
    fig.text(0.01, 0.005, note, fontsize=10, color=SOFT, va="bottom", linespacing=1.5)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    print(path.name)


def heat(plt, labels, m, title, note, path, size=(11, 9.6)):
    """아래 세모꼴의 상관 표. 파랑은 함께 커짐, 빨강은 거꾸로, 회색은 관계없음"""
    from matplotlib.colors import LinearSegmentedColormap
    n = len(labels)
    fig, ax = plt.subplots(figsize=size)
    z = [[m[i][j] if j < i else math.nan for j in range(n - 1)] for i in range(1, n)]
    im = ax.imshow(z, cmap=LinearSegmentedColormap.from_list("d", [RED, "#efefef", BLUE]), vmin=-1, vmax=1)
    for i, row in enumerate(z):
        for j, v in enumerate(row):
            if not math.isnan(v):
                ax.text(j, i, f"{v:+.2f}", ha="center", va="center", color="white" if abs(v) > 0.6 else INK, fontweight="bold" if abs(v) >= 0.7 else "normal")
    ax.set_xticks(range(n - 1), labels[:-1], rotation=35, ha="right")
    ax.set_yticks(range(n - 1), labels[1:])
    ax.set_xticks([x - 0.5 for x in range(n)], minor=True)
    ax.set_yticks([x - 0.5 for x in range(n)], minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="both", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    bar = fig.colorbar(im, ax=ax, shrink=0.6, pad=0.02, ticks=(-1, -0.5, 0, 0.5, 1))
    bar.outline.set_visible(False)
    ax.set_title(title, loc="left", fontsize=17, fontweight="bold", pad=14)
    fig.tight_layout(rect=(0, 0.075, 1, 1))
    save(plt, fig, path, note)


def target(plt, d, path):
    names = sorted((n for n in d["names"] if n not in KIND and n not in d["flat"]), key=lambda n: d["one"][n]["auc"])
    fig, ax = plt.subplots(figsize=(11, 6.4))
    for i, n in enumerate(names):
        o, c = d["one"][n], BLUE if n in TODAY else GRAY
        ax.plot([100 * v for v in o["auc_ci"]], [i, i], color=c, linewidth=2)
        ax.plot(100 * o["auc"], i, "o", color=c, markersize=10)
        ax.text(100 * o["auc_ci"][1] + 0.6, i, f"{100 * o['auc']:.0f}%", va="center")
    ax.axvline(50, color=SOFT, linewidth=1, linestyle="--")
    ax.text(50.2, len(names) - 0.45, "50% = 찍기", color=SOFT, fontsize=11)
    ax.set_yticks(range(len(names)), [shown(n) for n in names])
    ax.set_ylim(-0.6, len(names) - 0.1)
    ax.set_xlim(45, 77)
    ax.xaxis.set_major_formatter("{x:.0f}%")
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.plot([], [], "o-", color=BLUE, label="지금 쓰는 것")
    ax.plot([], [], "o-", color=GRAY, label="더해 볼 것")
    ax.legend(loc="lower right", frameon=False)
    ax.set_title("피처 하나만으로 정답을 가리는 힘", loc="left", fontsize=17, fontweight="bold", pad=14)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    save(plt, fig, path, "실제로 쓴 것 하나와 안 쓴 것 하나를 견줄 때, 쓴 것의 값이 더 높은 비율. 선은 99% 구간. 값을 모르는 후보는 빼고 셈.\n"
         "'종류'는 한 문제 안에서 모두 같고 '이름이 글에 있나'는 늘 0이라 가릴 수 없어 뺌.")


def groups(plt, d, path):
    names = [n for n in d["names"] if n not in KIND and n not in d["flat"]]
    fig, axes = plt.subplots(2, 5, figsize=(18, 7.6), sharey=True)
    for ax, n in zip(axes.flat, names):
        rows = d["one"][n]["bins"]
        ax.bar(range(len(rows)), [100 * r[3] for r in rows], width=0.72, color=BLUE if n in TODAY else GRAY)
        for i, r in enumerate(rows):
            ax.text(i, 100 * r[3] + 1, f"{100 * r[3]:.0f}%", ha="center", fontsize=11)
        ax.axhline(d["right"] / d["lines"] * 100, color=SOFT, linewidth=1, linestyle="--")
        two = n.startswith("fit_") or n == "elsewhere"
        ax.set_xticks(range(len(rows)), (["없음", "있음"] if n == "elsewhere" else ["안 맞음", "맞음"]) if two else ["낮음", *[""] * (len(rows) - 2), "높음"])
        ax.set_title(shown(n), fontsize=13, loc="left")
        ax.tick_params(length=0)
        ax.yaxis.set_major_formatter("{x:.0f}%")
        ax.set_ylim(0, 62)
    for ax in list(axes.flat)[len(names):]:
        ax.set_visible(False)
    fig.suptitle("값이 높아질 때 정답의 비율", x=0.01, ha="left", fontsize=17, fontweight="bold")
    fig.tight_layout(rect=(0, 0.07, 1, 0.98))
    save(plt, fig, path, "학습 줄을 값의 차례로 다섯 구간으로 나눔(같은 값이 많으면 구간이 줄어듦). 점선 25%는 전체 평균. "
         "막대가 고르게 올라갈수록 쓸모 있는 피처. 파랑은 지금 쓰는 것, 회색은 더해 볼 것.")


def missing(plt, d, path):
    names = [n for n in d["names"] if d["one"][n]["miss"] > 0.01]
    fig, ax = plt.subplots(figsize=(11, 6.2))
    for i, n in enumerate(reversed(names)):
        o = d["one"][n]
        for dy, k, c in ((0.19, "miss_right", BLUE), (-0.19, "miss_wrong", GRAY)):
            ax.barh(i + dy, 100 * o[k], height=0.34, color=c)
            ax.text(100 * o[k] + 0.8, i + dy, f"{100 * o[k]:.0f}%", va="center", fontsize=11)
    ax.set_yticks(range(len(names)), [shown(n) for n in reversed(names)])
    ax.set_xlim(0, 85)
    ax.xaxis.set_major_formatter("{x:.0f}%")
    ax.tick_params(length=0)
    ax.barh([0], [0], color=BLUE, label="실제로 쓴 것")
    ax.barh([0], [0], color=GRAY, label="안 쓴 것")
    ax.legend(loc="upper right", frameon=False)
    ax.set_title("값을 모르는 후보의 비율", loc="left", fontsize=17, fontweight="bold", pad=14)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    save(plt, fig, path, "두 막대가 비슷해야 함. 많이 벌어지면 '모름'이라는 표시가 정답을 알려 줌.\n"
         "쓴 기록에서 온 넷(비슷한 연구, 많이, 요즘, 가장 닮은 한 곳)은 모르는 후보가 똑같음. '다른 분야에서 썼나'는 1%도 안 되어 뺌.")


def gains(plt, work, path):
    """하나씩 더한 것의 recall@3 차이(단계 2)"""
    left = [label(f) for f in left_of(work)]
    base, rows = rows_of(work, "now"), []
    for f in left:
        d = jr.diffs(rows_of(work, "+" + f), base, "3|all")
        lo, hi = js.cluster_ci(d)
        rows.append((-100 * sum(x for _, x in d) / len(d), -100 * hi, -100 * lo, {"kind": "종류"}.get(f) or NAMES[f]))
    fig, ax = plt.subplots(figsize=(11, 5.4))
    for i, (v, lo, hi, _) in enumerate(sorted(rows)):
        ax.plot([lo, hi], [i, i], color=GRAY, linewidth=2)
        ax.plot(v, i, "o", color=GRAY, markersize=10)
        ax.text(hi + 0.1, i, f"{v:+.1f}", va="center")
    ax.axvline(0, color=SOFT, linewidth=1, linestyle="--")
    ax.set_yticks(range(len(rows)), [r[3] for r in sorted(rows)])
    ax.set_ylim(-0.6, len(rows) - 0.4)
    ax.set_xlim(-3, 3)
    ax.set_xlabel("지금 셋보다 나아진 정도(%포인트)")
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.set_title("피처를 하나 더했을 때 달라진 점수", loc="left", fontsize=17, fontweight="bold", pad=14)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    save(plt, fig, path, "위 셋 안에 실제로 쓴 것을 담은 비율의 차이. 선은 99% 구간. 선이 0을 지나면 나아졌다고 말할 수 없음.\n668문제, 씨앗 다섯.")


def weights(plt, d, path):
    """방정식의 무게(단계 3)"""
    rows = sorted(zip(d["weight"], d["names"]))
    fig, ax = plt.subplots(figsize=(11, 5.6))
    for i, (v, n) in enumerate(rows):
        ax.barh(i, v, height=0.62, color=GRAY if n.endswith("모름") else BLUE)
        ax.text(v + 0.008, i, f"{v:+.2f}", va="center")
    ax.set_yticks(range(len(rows)), [n for _, n in rows])
    ax.set_xlim(0, max(d["weight"]) * 1.15)
    ax.tick_params(length=0)
    ax.barh([0], [0], color=BLUE, label="값의 무게")
    ax.barh([0], [0], color=GRAY, label="'모름' 표시의 무게")
    ax.legend(loc="lower right", frameon=False)
    ax.set_title("방정식 모델의 무게", loc="left", fontsize=17, fontweight="bold", pad=14)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    save(plt, fig, path, "값이 보통만큼(표준편차 하나) 커질 때 점수에 더해지는 양. 서로 견줄 수 있게 크기를 맞춘 무게.\n"
         "실제로 쓰는 신경망이 아니라, 같은 피처로 따로 맞춘 단순한 모델의 것.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_corr_draw", description=__doc__.split("\n")[0])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    d, plt = jm.read(a.work / "stats.json"), setup()
    a.out.mkdir(parents=True, exist_ok=True)

    def part(which, names):
        at = [d["names"].index(n) for n in names]
        return [[d[which][i][j] for j in at] for i in at]
    alive = [n for n in d["names"] if n not in d["flat"]]
    inner = [n for n in alive if n not in KIND]
    heat(plt, [shown(n) for n in inner], part("inside", inner), "피처끼리의 상관, 한 문제 안에서",
         "순위 상관(스피어만). +1은 늘 함께 커짐, 0은 관계없음, -1은 거꾸로. 굵은 글자는 0.7 이상으로 많이 겹치는 짝. 둘 다 아는 후보로만 셈.\n"
         "모델은 한 문제 안에서 후보의 차례를 정하므로 이 그림이 피처를 고르는 데 가장 가까움.", a.out / "1_피처끼리_상관_문제안.png")
    heat(plt, [shown(n) for n in alive], part("pooled", alive), "피처끼리의 상관, 모든 줄에서",
         f"학습 줄 {d['lines']:,}개를 한데 모아 셈. 둘 다 아는 줄만. '이름이 글에 있나'는 늘 0이라 뺌.\n"
         "종류 셋은 하나가 1이면 나머지가 0이라 서로 거꾸로 나오는 것이 당연함.", a.out / "2_피처끼리_상관_모든줄.png")
    target(plt, d, a.out / "3_피처와_타깃.png")
    groups(plt, d, a.out / "4_값_구간마다_정답비율.png")
    missing(plt, d, a.out / "5_모름_비율.png")
    heat(plt, [n + " 모름" for n in d["marks"]["names"]], d["marks"]["corr"], "'모름'끼리의 상관",
         "한 피처를 모를 때 다른 피처도 모르는지. 0에 가까우면 서로 다른 후보에서 빔.", a.out / "6_모름끼리_상관.png", (8.5, 6))
    if (a.work / "linear.now.json").exists():
        gains(plt, a.work, a.out / "7_하나씩_더한_점수.png")
        weights(plt, jm.read(a.work / "linear.now.json"), a.out / "8_방정식_무게.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
