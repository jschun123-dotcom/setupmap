"""형식 6 묶음(도구 0.8.0까지)의 slides.html. 0.8.0이 만든 모양 그대로 남겨 둔다: 묶음 검사(bundle.check_folder)는 다시 지은 것과 글자까지 견준다.

여기의 글과 모양은 고치지 않는다. 새 모양은 fogmap/slides.py 에(형식 7). tests/test_old_bundles.py 가 0.8.0이 만든 것과 견준다.
"""
import json

from . import slides
from .record import slots_of
from .slides import _e, fixed, num, state

DOTS_MAX = 400                                   # 점 그림에 그리는 수. 넘으면 막대만


class Deck(slides.Deck):
    def glance(self):
        closed, tiles = self.closed(), []
        for key, name in slots_of(self.events).items():
            mine = self.of_slot(key)
            if mine:
                said = "".join(f"<li>{self.item(i)}</li>" for i in mine[:3]) + (f'<li>{state("그 밖에 더 있음", key)}</li>' if len(mine) > 3 else "")
                tiles.append(f'<div class="tile on">{fixed(name, "h3")}<ul>{said}</ul></div>')
            elif key in closed:
                word = closed[key]["closed"][key].split(":")[0]
                tiles.append(f'<div class="tile">{fixed(name, "h3")}<p>{self.rec(closed[key], "closed." + key, word)}</p></div>')
            else:
                tiles.append(f'<div class="tile">{fixed(name, "h3")}<p>{state("고른 것 없음", key)}</p></div>')
        self.add("자리마다 고른 것 한눈에", f'<div class="tiles">{"".join(tiles)}</div>', "자리는 이 일을 만드는 데 필요한 것의 종류. 칠한 칸은 고른 것이 있는 자리")

    def seen(self):
        """안개 지도. 수는 모두 세는 코드의 값이고, 여기서는 점과 막대의 크기만 정한다."""
        c = self.counts
        s, flow, picks = c["three"]["seen"], c["flow"], c["picks"]["count"]
        unseen = s["with_known_unseen"]["known_unseen"]
        bars = [("모은 후보", ["flow", "candidates"], flow["candidates"]), ("거르기를 지나 볼 것", ["three", "seen", "in_scope"], s["in_scope"]),
                ("열어서 읽은 것", ["three", "seen", "read"], s["read"]), ("쓸모 있다고 본 것", ["flow", "useful"], flow["useful"]), ("고른 것", ["picks", "count"], picks)]
        top = max(v for _, _, v in bars) or 1
        rows = "".join(f'<li>{fixed(name)}<i style="width:{62 * v / top:.1f}%"></i>{num(path, v)}</li>' for name, path, v in bars)
        groups = (("picked", picks), ("read", s["read"] - picks), ("left", s["in_scope"] - s["read"]), ("drop", flow["numbered"] - s["in_scope"]), ("fog", unseen))
        dots = "".join(f'<i class="{cls}"></i>' * max(0, n) for cls, n in groups) if sum(max(0, n) for _, n in groups) <= DOTS_MAX else ""
        names = {"picked": "고름", "read": "읽었지만 고르지 않음", "left": "읽지 못함", "drop": "읽기 전에 버림", "fog": "다른 목록에만 있어 안 봄"}
        legend = "".join(f'<span class="key"><i class="{cls}"></i>{fixed(names[cls])}</span>' for cls, n in groups if n > 0)
        fog = f'<div class="fog"><div class="dots" aria-hidden="true">{dots}</div><p>{legend}</p></div>' if dots else ""
        said = [f'{fixed("볼 것 가운데 읽은 비율")} {num(["three", "seen", "rate"], s["rate"], "pct")}{fixed(", 다른 목록에만 있던 것까지 넣으면")} '
                f'{num(["three", "seen", "with_known_unseen", "rate"], s["with_known_unseen"]["rate"], "pct")}']
        for why, n in s["not_read"].items():
            path = ["three", "seen", "not_read", why]
            said.append(f'{fixed("읽지 못한 까닭", cls="k")} <span data-key="{_e(json.dumps(path, ensure_ascii=False))}">{_e(why)}</span> {num(path, n)}')
        for name, v in c["three"]["overlap"].items():
            at, path = next(e for e in self.events if e.get("step") == "crosscheck" and e.get("list") == name), ["three", "overlap", name]
            said.append(f'{fixed("견준 목록", cls="k")} {self.rec(at, "list")} {fixed("의")} {num(path + ["entries"], v["entries"])}{fixed("개 가운데 우리 후보에도 있던 것")} {num(path + ["found"], v["found"])}')
        if not c["three"]["overlap"]:
            said.append(state("견줄 목록 없음. 얼마나 놓쳤는지 알 수 없음"))
        scope = next((e for e in reversed(self.events) if e.get("step") == "scope"), None)
        if names_only := (scope or {}).get("plan", {}).get("unexplored"):
            said.append(f'{fixed("이름만 알고 보지 않은 곳", cls="k")} ' + ", ".join(self.rec(scope, "plan.unexplored", n, mark=n == names_only[-1]) for n in names_only).replace(", <", f'{fixed(",")} <'))
        self.add("본 범위와 안개 지도", f'<div class="two"><ul class="bars">{rows}</ul>{fog}</div><ul class="said">{"".join(f"<li>{x}</li>" for x in said)}</ul>',
                 "안개 지도는 어디까지 보고 어디를 못 봤는지 보이는 그림. 다 봤다는 뜻이 아님")


CSS = """
:root{--fog:#edf0f2;--paper:#fff;--ink:#18212b;--ink-2:#3c4651;--haze:#5f6a75;--mist:#c9d0d6;--mist-2:#dde2e6;--pine:#0e5a4a;--pine-2:#e3efeb;--rust:#a2441c}
*{box-sizing:border-box}
html{scroll-snap-type:y proximity;print-color-adjust:exact;-webkit-print-color-adjust:exact}
body{margin:0;background:var(--fog);color:var(--ink);font:19px/1.5 "Malgun Gothic","맑은 고딕","Apple SD Gothic Neo","Noto Sans KR","Segoe UI",sans-serif;word-break:keep-all;overflow-wrap:anywhere;counter-reset:page}
.slide{position:relative;display:flex;flex-direction:column;width:1280px;max-width:100%;min-height:720px;margin:24px auto;padding:44px 64px 52px;background:var(--paper);scroll-snap-align:center;counter-increment:page}
.slide::after{content:counter(page);position:absolute;right:64px;bottom:18px;color:var(--haze);font-size:14px}
header{display:flex;align-items:baseline;gap:14px;border-bottom:2px solid var(--ink);padding-bottom:10px}
h2{margin:0;font-size:34px;line-height:1.25;letter-spacing:-.02em}
h3{margin:18px 0 4px;font-size:18px;color:var(--ink-2)}
p{margin:0 0 8px}
.more,.lead,.note{color:var(--haze);font-size:17px}
.lead{margin:10px 0 0}
.body{flex:1;padding-top:18px}
.big{font-size:29px;line-height:1.45;font-weight:700;letter-spacing:-.01em}
blockquote{margin:0;padding:12px 18px;background:var(--fog);font-size:20px}
.name{font-weight:700}
a{color:inherit;text-underline-offset:3px;text-decoration-color:var(--mist)}
.src{margin-left:3px;color:var(--haze);font-size:12px;font-weight:400;vertical-align:super;line-height:0;text-decoration:none}
.cut{margin-left:4px;color:var(--haze);font-size:14px}
.tag{display:inline-block;margin-right:7px;padding:0 7px;border:1px solid var(--mist);border-radius:3px;color:var(--ink-2);font-size:14px}
.tag.on{border-color:var(--pine);background:var(--pine-2);color:var(--pine)}
table{width:100%;border-collapse:collapse;font-size:18px}
th,td{padding:9px 14px 9px 0;border-bottom:1px solid var(--mist-2);text-align:left;vertical-align:top}
thead th{color:var(--haze);font-size:15px;font-weight:400}
tbody th{width:24%;font-weight:400}
td:nth-child(2){width:33%}
.note{margin-top:14px}
.note .no{margin-left:8px}
.note .name{font-weight:400}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.tile{min-height:104px;padding:9px 13px;border:1px dashed var(--mist);color:var(--haze);font-size:16px}
.tile.on{border:1px solid var(--pine);background:var(--pine-2);color:var(--ink)}
.tile h3{margin:0 0 3px;font-size:14px;font-weight:400;color:inherit}
.tile ul{margin:0;padding:0;list-style:none;line-height:1.35}
.picks{margin:0;padding:0;list-style:none}
.picks li{display:grid;grid-template-columns:200px 1fr;gap:20px;padding:12px 0;border-bottom:1px solid var(--mist-2)}
.picks h3{margin:0 0 2px;font-size:22px;color:var(--ink)}
.picks p{margin:0}
.picks.tight li{padding:8px 0;font-size:18px}
.slot{color:var(--pine);font-size:16px;padding-top:4px}
.quote{color:var(--ink-2);font-size:16px}
.two{display:grid;grid-template-columns:1.1fr 1fr;gap:44px;align-items:center}
.bars{margin:0;padding:0;list-style:none}
.bars li{display:flex;align-items:center;padding:7px 0}
.bars span{flex:0 0 172px;color:var(--ink-2)}
.bars i{height:24px;margin-right:10px;background:var(--pine);min-width:2px}
.bars .n{font-size:24px}
.dots{display:flex;flex-wrap:wrap;gap:7px;padding:16px;background:var(--fog)}
.dots i,.key i{display:inline-block;width:22px;height:22px;border-radius:50%;border:2px solid var(--pine)}
.key{display:inline-flex;align-items:center;gap:6px;margin:8px 14px 0 0;font-size:15px;color:var(--ink-2)}
.key i{width:14px;height:14px}
i.picked{background:var(--pine)}
i.read{background:#a9cbc1}
i.left{background:var(--paper);border-color:var(--rust)}
i.drop{background:var(--mist);border-color:var(--mist)}
i.fog{background:none;border:2px dashed var(--haze)}
.said{margin:20px 0 0;padding-left:22px;font-size:18px}
.said li{margin:5px 0}
.k{margin-right:6px;color:var(--haze)}
.no{color:var(--haze);font-size:.8em;font-weight:400}
.steps{margin:0;padding-left:28px;font-size:20px}
.steps li{margin:0 0 14px}
pre{margin:6px 0 0;padding:12px 16px;background:var(--ink);color:#fff;font:17px/1.55 ui-monospace,Consolas,Menlo,monospace;white-space:pre-wrap}
.code{font-family:ui-monospace,Consolas,Menlo,monospace}
.terms{margin-top:16px;padding-top:10px;border-top:1px solid var(--mist);font-size:15px;color:var(--ink-2)}
.terms p{margin:0 0 4px;color:var(--haze);font-size:13px}
.terms dl{display:grid;grid-template-columns:1fr 1fr;gap:3px 32px;margin:0;padding-right:40px}
.terms dl div{display:flex;gap:10px}
.terms dt{flex:0 0 auto;font-weight:700}
.terms dd{margin:0}
.basis{width:1280px;max-width:100%;margin:24px auto;padding:32px 64px;font-size:15px;color:var(--ink-2)}
.basis h2{font-size:22px;color:var(--ink)}
.basis ul{padding:0;list-style:none}
.basis li{padding:6px 0;border-bottom:1px solid var(--mist)}
.basis li:target{background:#fbf0d3}
@media screen and (max-width:900px){.slide,.basis{padding:28px 20px 48px;min-height:0}.two,.terms dl,.picks li{grid-template-columns:1fr}.tiles{grid-template-columns:1fr 1fr}}
@page{size:1280px 720px;margin:0}
@media print{body{background:none}.slide{width:1280px;margin:0;break-after:page;break-inside:avoid}.basis{page:basis;margin:0;padding:0}.basis li{break-inside:avoid}}
@page basis{size:1280px 720px;margin:44px 64px}
"""


def build(events, counts=None, level=None, setup=None, private=False):
    return slides.build(events, counts, level, setup, private, Deck, CSS)
