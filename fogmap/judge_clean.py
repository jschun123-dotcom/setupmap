"""판정 모델의 학습 자료 고치기(결정 076): 두 이름 합치기, 무엇을 고를지 알려 주지 않는 이름 빼기, 하는 일과 자료의 빈칸 줄이기.
계획은 판 기록 문서의 '자료의 품질 고치기'. 지금 판은 바꾸지 않고 새 폴더에 만듦.

    python -m fogmap.judge_clean world --work F --out C                 # F 의 world, public → 고친 것
    python -m fogmap.judge_clean fill  --work C                         # 빈칸 규칙을 넓히기 전과 뒤: 빈칸의 비율, 가리는 힘
    python -m fogmap.judge_clean count --work C                         # 도구와 방법만 정답으로 두면 문제가 몇인가

- 화면에는 건수와 후보 이름만
"""
import argparse
import math
import re
from collections import Counter
from pathlib import Path

from fogmap import judge_corr as jx
from fogmap import judge_features as jf
from fogmap import judge_hard as jh
from fogmap import judge_mix as jm
from fogmap import judge_new as jn
from fogmap import judge_select as js

SAME = {  # 글자 꼴 말고도 같은 것: 다른 이름 → 남길 이름. 뜻이 조금이라도 다르면 넣지 않음
    "language modelling": "language modeling", "gaussian processes": "gaussian process", "compressive sensing": "compressed sensing",
    "ner": "named entity recognition", "big bench machine learning": "machine learning"}
WIDE = {  # 까닭 → 이름들. 기준: 이 이름만 듣고 무엇을 할지, 무엇을 설치할지 말할 수 없음
    "분야 이름": "astronomy, geophysics, earth observation, humanitarian, philosophy, scientific discovery, disaster response",
    "배우는 일 전체": "machine learning, deep learning, decision making, benchmarking, experimental design, model selection, feature engineering, inductive bias, "
                 "interpretable machine learning, activity prediction, parameter prediction",
    "기계와 빠르기": "cpu, gpu, computational efficiency, edge computing, cloud computing, fairness",
    "모델의 부품이나 점수": "decoder, ssim, rpn, fpn, roipool, roialign, pafpn, grid sensitive, bottom up path augmentation, high resolution input, minibatch discrimination, "
                    "non maximum suppression, discriminative fine tuning",
    "글자만 맞아 붙은 이름": "vocal bursts intensity prediction, vocal bursts type prediction, golden queue managers, align, opt, ian, hint, abc, ali, repair, gic, sand, "
                    "pathfinder, pos, hype, rocket",
    "딸려 설치되는 부품": "six, cycler, pyparsing, python-dateutil, kiwisolver, urllib3, certifi, decorator, idna, packaging, parso, protobuf, pytz, termcolor, grpcio, jedi, "
                  "prompt-toolkit, traitlets, wcwidth, absl-py, attrs, backcall, cachetools, chardet, cloudpickle, fonttools, future, jinja2, markdown, markupsafe, "
                  "multidict, pexpect, pickleshare, ptyprocess, werkzeug, jupyter-client, jupyter-core, pyzmq, tornado, cffi, charset-normalizer, entrypoints, fsspec, "
                  "ipdb, ipython-genutils, matplotlib-inline, oauthlib, pyasn1, pyasn1-modules, requests-oauthlib, rsa, tabulate, toml, tomli, typing-extensions, "
                  "websocket-client, pandocfilters, dill, contourpy, jsonschema, multiprocess, pygments, sphinx-rtd-theme, mpmath, gitpython"}
WHY = {n.strip(): why for why, names in WIDE.items() for n in names.split(",")}

# 넓힌 낱말: 지금 것(jf.FIELDS)에 더함. 값 → (목적 글, 후보 글). '정하기'와 '표'는 새 값
MORE = {
    "task": {
        "나누기": ("가려 보|가리고|알아맞", r"damage assessment|interpretation|logistic regression|\bsvm\b|random forest"),
        "찾기": ("찾으|알아채|발견|골라", r"anomal|outlier|tracking|counting|matching|yolo|r-?cnn|retinanet|\bssd\b|\bdetr\b"),
        "표시": ("윤곽|지도로 그", r"u-?net|land cover|crop type mapping|deeplab|segnet|pspnet"),
        "예측": ("예상|짐작|미리 알|계산하|맞히|재서|구하고|알아내", r"inversion|emulat|fitting|mcmc|monte carlo|gaussian process|normalizing flow|uncertainty|kalman|quantile|xgboost"
               r"|odometry|depth|\bpose\b"),
        "만들기": ("그려 주|만들어 보|만들어서|흉내", r"augmentation|translation|\bnerf\b|neural rendering|dataset generation|\bmodel ?ling\b|autoencoder"),
        "되살리기": ("바로잡|떼어 내|걷어|깨끗", r"deblur|imaging|compress(ed|ive) sensing|calibrat|interpolat|cloud removal|enhancement|registration|aliasing|missing values|fusion"),
        "묶기": ("정리하고|묶는|압축|줄여", r"feature (selection|extraction)|self-supervised|contrastive|autoencoder|manifold|topological|disentangle|knowledge distillation|pruning|quantization"),
        "보기": ("보여 주|살펴|그림으로", r"figure|corner|jupyter|notebook|image captioning"),
        "정하기": ("정하고|정해|계획|조종|움직이게|차례로|순서|나눠 맡|길을", r"reinforcement|scheduling|planning|control|navigation|q-learning|\bdqn\b|\bddpg\b|autonomous|collision avoidance|optimi[sz]ation"),
    },
    "data": {
        "사진": ("찍은|찍는|화면|위성으로 본", r"u-?net|yolo|r-?cnn|resnet|convnext|efficientnet|mobilenet|vision transformer|swin|object detection|super-resolution|earth observation|satellite"
               r"|remote sensing|land cover|cloud (removal|detection)|morpholog|opencv|pillow|scikit-image|imageio|tifffile|\bnerf\b|optical flow|building|facies|\bgan\b"),
        "시간 기록": ("흔들림|진동|지진|중력파|탄성파|시간에|흐름|날마다", r"lstm|\bgru\b|gravitational wave|seismic|earthquake|obspy|flare|forecast|transient|event detection|segyio|wavelet"),
        "스펙트럼": ("파장|빛의 성분|성분을", r"wavelength|redshift"),
        "글": ("문장|논문|이야기|질문", r"\bbert\b|\bgpt|transformers|named entity|part-of-speech|retrieval"),
        "입체": ("땅 모양|위치와 방향", r"slam|terrain|elevation|odometry|point set"),
        "이어진 자료": ("이웃|이어 나르", r"routing"),
        "확률": ("오차|확신|믿을 수 있는 범위", r"gaussian process|variational|normalizing flow|emcee|corner|parameter estimation|conformal|prediction interval|stochastic"),
        "하늘 자료": ("행성|우주의|태양|달의|초신성|블랙홀|암흑물질", r"photometr|redshift|lens|supernova|exoplanet|asteroid|solar|pulsar|spacecraft|cosmic"),
        "표": ("표로|목록|여러 값|자료표", r"tabular|pandas|csv|sql|database|xgboost|random forest|feature selection|tabnet|table"),
    },
}
WIDER = {f: {v: tuple(re.compile("|".join(x for x in (jf.FIELDS[f].get(v, ("", ""))[s], MORE[f].get(v, ("", ""))[s]) if x), re.I) for s in (0, 1))
             for v in {**jf.FIELDS[f], **MORE[f]}} for f in MORE}


def one_name(kind, name):
    """같은 것이면 같은 열쇠. 도구는 이음표로(꾸러미 이름의 규칙), 과제와 방법은 띄어쓰기로, 끝의 (줄임말)은 뗌"""
    if kind == "package":
        return re.sub(r"[-_.]+", "-", name.lower()).strip("-")
    n = " ".join(re.sub(r"[-_]+", " ", re.sub(r"\s*\([^()]*\)\s*$", "", name.lower())).split()) or name.lower()
    return SAME.get(n, n)


def words_of(ask, history=None):
    """후보에서 볼 글: 이름(이음표를 띄어쓰기로 바꾼 것도)과 공개 설명"""
    return f"{ask.candidate} {re.sub('[-_]+', ' ', ask.candidate)} {jf.PUBLIC.get((ask.kind, jf.jc.cand_name(ask.candidate)), '')}"


def wider(field):
    def fit(ask, history):
        about = words_of(ask)
        mine = {v for v, (a, _) in WIDER[field].items() if a.search(ask.purpose)}
        its = {v for v, (_, b) in WIDER[field].items() if b.search(about)}
        return float(bool(mine & its)) if mine and its else None
    return fit


for _f in MORE:
    if f"wide_{_f}" not in jf.FEATURES:
        jf.feature(f"wide_{_f}")(wider(_f))


# ---------- 고치기 ----------

def cleaned(world, public):
    """돌려줌: (고친 world, 고친 설명, 센 것). 같은 이름은 합치고(보이는 이름은 가장 많이 쓰인 꼴), 넓은 이름은 뺌"""
    n, shape = Counter(), {}
    for x in world["projects"].values():
        for k, v in x["used"].items():
            for key, shown in v.items():
                shape.setdefault((k, one_name(k, key)), Counter())[key, shown] += 1
    best = {u: min(c, key=lambda t: (-c[t], t)) for u, c in shape.items()}
    n["합쳐진 이름"] = sum(len({key for key, _ in c}) - 1 for c in shape.values())
    out = {}
    for i, x in world["projects"].items():
        used = {}
        for k, v in x["used"].items():
            keep = {}
            for key in v:
                one = one_name(k, key)
                if one in WHY:
                    n["뺀 정답"] += 1
                    n["뺀 정답: " + WHY[one]] += 1
                elif (at := best[k, one])[0] in keep:
                    n["한 논문에서 겹쳐 하나가 된 정답"] += 1
                else:
                    keep[at[0]] = at[1]
            if keep:
                used[k] = keep
        out[i] = {**x, "used": used}
    about = {}
    for (k, one), c in shape.items():
        texts = [public.get(f"{k}|{key}", "") for (key, _), _ in sorted(c.items(), key=lambda t: (-t[1], t[0]))]
        about[f"{k}|{best[k, one][0]}"] = max(texts, key=lambda t: bool(jf.re.sub(r"\s*\b(pypi|npm)$", "", t)))
    return {**world, "projects": out}, about, n


def cmd_world(a):
    world, public = jm.read(a.work / "world.json"), jm.read(a.work / "public.json")
    got, about, n = cleaned(world, public)
    a.out.mkdir(parents=True, exist_ok=True)
    jm.write(a.out / "world.json", got)
    jm.write(a.out / "public.json", about)

    def total(w):
        return Counter(k for x in w["projects"].values() for k, v in x["used"].items() for _ in v)
    print("정답", dict(total(world)), "→", dict(total(got)), "정답이 남지 않은 논문", sum(not x["used"] for x in got["projects"].values()))
    for k, v in n.items():
        print("  ", k, v)


# ---------- 재기 ----------

def full_auc(np, x, y, group, paper):
    """빈칸을 가운데(0.5)로 두고 모든 후보에서 센 문제 안 AUC"""
    return jx.auc_rows(np, np.where(np.isnan(x), 0.5, x), y, group, paper)


def cmd_fill(a):
    np, w, d, vecs, at = jx.load(a)
    items, names = d["lines"], ["fit_task", "wide_task", "fit_data", "wide_data"]
    v = jx.values(np, w, vecs, at, names, items, set(range(jm.FOLDS)))
    y, paper = np.array([r["y"] for r in items]), np.array([r["id"] for r in items])
    group = np.unique([f"{r['id']}|{r['kind']}" for r in items], return_inverse=True)[1]
    print("줄", len(items), "문제", int(group.max()) + 1)
    for j, n in enumerate(names):
        x, known = v[:, j], jx.auc_rows(np, v[:, j], y, group, paper)
        ok, every = ~np.isnan(x), full_auc(np, x, y, group, paper)
        print(f"{n}: 빈칸 {100 * (~ok).mean():.1f}% (정답 {100 * (~ok[y == 1]).mean():.1f}, 틀린 답 {100 * (~ok[y == 0]).mean():.1f}), 맞음의 몫 {100 * np.nanmean(x):.1f}%, "
              f"아는 것끼리 AUC {js.pct(known)} 문제 {len(known)}, 모든 후보 AUC {js.pct(every)}")
        if j % 2:
            before = full_auc(np, v[:, j - 1], y, group, paper)
            print("   넓힌 것 - 지금:", js.pct([(g, q - p) for (g, q), (_, p) in zip(every, before)], True))
            for k in jh.KINDS:
                at_k = np.array([r["kind"] == k for r in items])
                pair = [full_auc(np, v[at_k][:, i], y[at_k], group[at_k], paper[at_k]) for i in (j - 1, j)]
                print(f"   {k}: 빈칸 {100 * np.isnan(v[at_k][:, j - 1]).mean():.0f}% → {100 * np.isnan(v[at_k][:, j]).mean():.0f}%, 차이",
                      js.pct([(g, q - p) for (g, q), (_, p) in zip(pair[1], pair[0])], True))


def reach(n, sd):
    """문제 n 개로 열에 여덟 번 가려내는 차이(99% 구간)"""
    return (2.576 + 0.842) * sd / math.sqrt(n)


def cmd_count(a):
    d = jm.read(a.work / "world.json")
    for what, keep in (("모두", lambda m: True), ("2024-01 앞", lambda m: (m or "") < jm.CUTOFF)):
        p = {i: x for i, x in d["projects"].items() if keep(x["month"])}
        w, folds, n = jn.World(p, {k: v for k, v in d["keywords"].items() if k in p}), set(range(jm.FOLDS)), Counter()
        for f in folds:
            n.update(q["kind"] for q in jn.questions(w, f, folds - {f}, True, f)[0])
        print(what, "논문", len(p), "문제", dict(n), "도구와 방법", n["package"] + n["method"])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_clean", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["world", "fill", "count"])
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    {"world": cmd_world, "fill": cmd_fill, "count": cmd_count}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
