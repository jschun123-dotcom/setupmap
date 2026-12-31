"""첫 작업 예제가 받은 곳에서 돌지 않을 때 고치는 고리(이슈 #429, 결정 092). fogmap/toolbox.py 의 fix 가 부른다.

    돌림(쓰던 AI, 허락받고) → 나온 글을 넣음 → 기대와 다르면 원인과 바꿀 것을 넣음 → 다시 돌림. 세 번까지

- 이 도구는 아무것도 돌리거나 깔지 않는다. 명령은 쓰던 AI 의 허락을 거친다. 여기서는 결과를 가리고, 고칠 코드를 검사해 쓰고, 센다
- 셋업을 다시 만드는 것도 고치는 것 한 번으로 센다. 앞의 셋업은 옮긴 것으로 적어 따로 세지 않는다
- 기대 결과는 셋업을 만들 때 조사 폴더에 떼어 둔 것(봉인)으로만 가린다. 셋업의 bundle.json 이 봉인과 다르면 가리지 않는다
- 쓰는 파일은 둘뿐: 셋업의 예제 파일 하나와 FIXES.md. 예제가 도구를 거치지 않고 바뀌었으면 받지 않는다
- 쓰는 곳마다(봉인, FIXES.md, 예제 파일, 거치는 임시 파일) 위의 폴더까지 실제 자리가 작업 폴더 안인지 본다(place). 링크로 이어져 있으면 아무것도 쓰지 않고 멈춘다
- 임시 파일(.new)은 없을 때만 새로 만든다. 이미 있으면 링크일 수 있어 멈춘다
- Node 예제의 코드는 고치지 않는다. 기대한 값을 그대로 적었는지 볼 수 없어서다(파이썬만 문법 나무로 봄). 다시 깔기와 멈추기는 된다
- 적어 넣은 글(나온 글, 원인, 바꾼 것, 멈춘 까닭)에 비밀값처럼 보이는 것이 있으면 그 글을 옮기지 않는다
- 기대한 값을 코드에 적어 넣는 흔한 꼴은 거절하고, 숨긴 것은 못 막는다. 그래서 고쳐서 돈 것은 '맞음'이 아니라 '고쳐서 돎(확인하세요)'으로 끝낸다(결정 104)
- 그 밖에 막지 못하는 것: 돌리지 않고 지어낸 글, 봉인 파일까지 일부러 고치는 것. 고친 앞뒤를 FIXES.md 에 남겨 사람이 보게 한다
"""

import ast
import difflib
import hashlib
import json
import os
import re

from . import bundle, bundle_example

LIMIT = 3
LOG = "FIXES.md"
TAIL = 1500          # 기록에 남기는 오류 글의 끝
RIGHT, FIXED, STOPPED = "맞음", "고쳐서 돎", "멈춤"      # 처음부터 돎, 고친 뒤 돎, 돌지 않은 채 그만둠
LOOK = "값을 그대로 적어 넣는 흔한 꼴은 도구가 거절하지만 숨긴 것은 못 막음. 고친 앞뒤를 보고 셈이 맞는지 확인할 것"
HIDDEN = "(비밀값처럼 보이는 글이 있어 옮기지 않음)"
NO_NODE = ("Node 예제의 코드는 고치지 않음. 기대한 값을 그대로 적었는지 이 도구가 볼 수 없음. 코드는 두고 다시 깔거나(cause, change 만), "
           "stop 에 까닭을 넣고 무엇을 고치면 될지 사람에게 알릴 것")


class FixError(Exception):
    pass


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def place(root, *paths):
    """쓸 자리가 작업 폴더(root) 안의 그 자리 그대로인지, 임시 파일의 자리가 비었는지. 받은 폴더에 바깥으로 이어진 링크가 놓여 있을 수 있다.
    쓰기 전에 한꺼번에 봐서 반만 쓰지 않게 한다. 아직 없는 파일도 위의 폴더까지 본다."""
    real = os.path.realpath(root)
    for p in paths:
        if os.path.normcase(os.path.realpath(p)) != os.path.normcase(os.path.normpath(os.path.join(real, os.path.relpath(p, root)))):
            raise FixError(f"다른 곳으로 이어진 링크가 있어 아무것도 쓰지 않음: {p}. 사람이 보고 치울 것")
        if os.path.lexists(p + ".new"):
            raise FixError(f"{p}.new 가 이미 있어 아무것도 쓰지 않음. 링크일 수 있으니 사람이 보고 치울 것")


def _write(root, path, text):
    place(root, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "x", encoding="utf-8", newline="\n") as f:     # x: 그 사이 생긴 파일이나 링크도 따라가지 않는다
        try:
            f.write(text)
            f.close()
            os.replace(path + ".new", path)
        except BaseException:
            f.close()
            os.remove(path + ".new")
            raise


def _clean(text):
    """기록에 남길 글. 비밀값의 끝이 어디인지 알 수 없어 그 부분이 아니라 글을 통째로 뺀다."""
    return HIDDEN if bundle._secret_hits(text) else text.strip()


def _tidy(code):
    return code.replace("\r\n", "\n").rstrip() + "\n"


def seal_path(run_dir, folder):
    return os.path.join(run_dir, "fix", hashlib.sha256(folder.replace(os.sep, "/").encode("utf-8")).hexdigest()[:12] + ".json")


def _seals(run_dir):
    root = os.path.join(run_dir, "fix")
    return [json.loads(_read(os.path.join(root, n))) for n in sorted(os.listdir(root)) if n.endswith(".json")] if os.path.isdir(root) else []


def fixes(state):
    return sum(1 for t in state["tries"] if t["kind"] == "fix")


def _before(run_dir, folder, expect):
    """새 셋업이 이어받을, 돌지 않은 채 남은 봉인. 없으면 None. 기대 결과가 다르면 막는다.

    다른 셋업으로 옮긴 것(moved)은 옮긴 곳에서 이어지므로 보지 않는다."""
    left = [s for s in _seals(run_dir) if s["tries"] and s["ended"] not in (RIGHT, FIXED) and not s.get("moved")]
    here = [s for s in left if s["folder"] == folder]     # 같은 자리에 덮어쓰면 잊게 되는 것
    same = [s for s in here or left if s["expect"] == expect]
    if left and not same:
        raise FixError("셋업을 만들지 않음. 이 조사의 첫 예제가 아직 기대 결과와 맞지 않는데 기대 결과(expect)가 바뀌었음. "
                       "처음 기대 결과를 그대로 넣거나, 기대 결과가 틀렸다고 보면 사람에게 알릴 것. 처음 것: "
                       + " 또는 ".join(json.dumps(s["expect"], ensure_ascii=False) for s in here or left))
    if len(same) > 1:
        names = ", ".join(sorted(s["folder"] for s in same))
        raise FixError(f"셋업을 만들지 않음. 첫 예제가 돌지 않은 셋업이 여럿이라 어느 것을 다시 만드는지 알 수 없음: {names}. "
                       "다시 만들 셋업의 폴더를 사람에게 물어 치운 뒤 folder 에 그 이름을 그대로 넣을 것")
    return same[0] if same else None


def check_again(root, run_dir, folder, expect, code, node=False):
    """셋업을 만들기 전. 다시 만들며 기대 결과를 바꾸거나, 값을 적어 넣거나, 세 번을 넘기는 길을 막는다."""
    place(root, seal_path(run_dir, folder))
    old = _before(run_dir, folder.replace(os.sep, "/"), expect)
    if old:
        place(root, seal_path(run_dir, old["folder"]))
    if not old:
        return
    if old["ended"] and fixes(old) >= LIMIT:
        raise FixError(f"셋업을 만들지 않음. 첫 예제를 {LIMIT}번 고쳤지만 돌지 않아 멈춘 것임. 다시 만드는 것도 고치는 것으로 셈. 해 본 것과 남은 오류를 사람에게 알릴 것")
    if node and _sha(_tidy(code)) != old["code"]:
        raise FixError("셋업을 만들지 않음. 앞의 셋업에서 첫 예제가 돌지 않았음. " + NO_NODE)
    _refuse_written(code, expect, old["written"])


def _refuse_written(code, expect, before):
    """before: 앞 코드의 written_in. 처음부터 상수를 찍던 칸도 그 상수가 바뀌면 막는다(0 을 1 로)."""
    if fixed := sorted(k for k, values in written_in(code, expect).items() if set(values) - set(before.get(k, ()))):
        raise FixError(f"기대한 칸에 값을 그대로 적어 넣음: {', '.join(fixed)}. 셋업의 꾸러미로 셈한 값이어야 함. 셈할 수 없으면 stop 에 까닭을 넣을 것")


def seal(root, run_dir, folder, example, code, made, needs):
    """셋업을 만든 바로 뒤. 앞의 셋업이 돌지 않은 채였으면 고친 횟수를 이어서 세고, 앞의 것은 여기로 옮겼다고 적는다."""
    folder = folder.replace(os.sep, "/")
    old = _before(run_dir, folder, example["expect"])
    tries = old["tries"] if old else []
    if old and (old["waiting"] == "fix" or old["ended"]):     # 고치고 아직 돌리지 않은 것이면 그 고침에 든다
        tries = [*tries, {"kind": "fix", "again": True, "cause": "앞의 셋업에서 첫 예제가 돌지 않음", "change": f"셋업을 {folder} 에 다시 만듦", "diff": ""}]
    state = {"folder": folder, "file": example["files"][0] if example["files"][0].startswith("files/") else "files/example/" + example["files"][0],
             "expect": example["expect"], "title": example["title"], "explain": example["explain"], "uses": example.get("uses") or {}, "seconds": example["seconds"],
             "packages": [c["package"] for c in made if c.get("package")], "needs": needs, "code": _sha(code), "written": written_in(code, example["expect"]),
             "tries": tries, "waiting": "run", "ended": None}
    _write(root, seal_path(run_dir, folder), json.dumps(state, ensure_ascii=False, indent=1))
    if old and old["folder"] != folder:
        _write(root, seal_path(run_dir, old["folder"]), json.dumps({**old, "moved": folder}, ensure_ascii=False, indent=1))


class Loop:
    """셋업 하나의 고리. check_code(code, uses, state) 는 새 코드를 셋업을 만들 때와 같은 규칙으로 보고 새 uses 를 돌려준다."""

    def __init__(self, root, run_dir, folder, check_code):
        self.root, self.out, self.path, self.check_code = root, os.path.join(root, folder), seal_path(run_dir, folder), check_code
        place(root, self.path, os.path.join(self.out, LOG))
        if not os.path.isfile(self.path):
            raise FixError("이 셋업에는 가릴 첫 예제가 없음. 예제를 넣어 fogmap_setup 으로 만든 셋업만 고칠 수 있음")
        self.state = json.loads(_read(self.path))
        if self.state.get("moved"):
            raise FixError(f"이 셋업은 {self.state['moved']} 에 다시 만들었음. folder 에 그 이름을 넣어 이어서 할 것")
        self.file = os.path.join(self.out, *self.state["file"].split("/"))
        place(root, self.file)
        try:
            now = json.loads(_read(os.path.join(self.out, "bundle.json")))["example"]["expect"]
            self.code = _read(self.file)
        except (OSError, ValueError, KeyError, TypeError):
            raise FixError("셋업의 bundle.json 이나 예제 파일을 읽지 못함. 지웠거나 바꿨으면 되돌릴 것") from None
        if now != self.state["expect"]:
            raise FixError("셋업의 기대 결과가 처음과 다름. 기대 결과는 바꿀 수 없음. bundle.json 의 expect 를 되돌릴 것: "
                           + json.dumps(self.state["expect"], ensure_ascii=False))

    def _direct(self):
        if _sha(self.code) != self.state["code"]:
            raise FixError(f"{self.state['file']} 이 이 도구를 거치지 않고 바뀜. 되돌린 뒤, 고칠 코드는 code 에 넣을 것")

    def _save(self, entry):
        self.state["tries"].append(entry)
        _write(self.root, self.path, json.dumps(self.state, ensure_ascii=False, indent=1))
        _write(self.root, os.path.join(self.out, LOG), log_text(self.state))

    def _open(self):
        if self.state["ended"]:
            raise FixError(f"이미 끝남({self.state['ended']}). 고친 기록: {os.path.join(self.out, LOG)}")

    def ran(self, output, exit_code):
        self._open()
        self._direct()
        if not isinstance(exit_code, int) or isinstance(exit_code, bool):
            raise FixError("exit_code 에 명령의 끝 코드를 수로 넣을 것(시간이 넘어 멈췄으면 124)")
        if self.state["waiting"] != "run":
            raise FixError("고친 것 없이 다시 돌린 결과는 받지 않음. 먼저 원인(cause)과 바꾼 것(change)을 넣거나, 고칠 수 없으면 stop 에 까닭을 넣을 것")
        rows = bundle_example.judge(self.state["expect"], bundle_example.read_result(output))
        wrong = ([f"끝 코드 {exit_code}"] if exit_code else []) + [f"{r['key']}: {r['why']}" + (f"({r['value']:g}, 기대 {r['min']:g}~{r['max']:g})" if r["why"] == "기대 범위 밖" else "")
                                                                for r in rows if not r["ok"]]
        used = fixes(self.state)
        if not wrong:
            self.state["ended"] = FIXED if used else RIGHT
        elif used >= LIMIT:
            self.state["ended"] = STOPPED
        else:
            self.state["waiting"] = "fix"
        self._save({"kind": "run", "ok": not wrong, "wrong": wrong, "said": HIDDEN if bundle._secret_hits(output) else output.strip()[-TAIL:]})
        log = os.path.join(self.out, LOG)
        if not wrong:
            return f"{fixed_text(self.state)}. 무엇을 왜 고쳤는지 이 말과 함께 사람에게 알린다. {LOOK}: {log}" if used else "기대 결과와 맞음. 고친 것 없음."
        told = "기대 결과와 다름: " + "; ".join(wrong)
        if self.state["ended"]:
            return f"{told}\n{LIMIT}번 고쳤지만 돌지 않아 멈춤. 더 고치지 말고, 해 본 것과 남은 오류를 사람에게 알린다: {log}"
        node = self.state["file"].endswith(".mjs")
        return (f"{told}\n고칠 수 있는 횟수 {LIMIT - used}번. 오류를 끝까지 읽고 원인을 하나로 짚은 뒤 cause, change 와 고친 code 를 넣는다. 꾸러미를 다시 까는 것이면 code 없이 넣고 사람에게 먼저 묻는다.\n"
                + (NO_NODE + "\n" if node else "") + "기대 결과는 바꿀 수 없고, 기대한 값을 그대로 적어 넣지 않는다.\n"
                "고칠 수 없는 것이면 고치지 말고 stop 에 까닭을 넣는다: 자료 주소가 죽음, 돈이 드는 열쇠나 가입이 필요함, 옳게 셈해도 기대 결과가 나올 수 없음.")

    def change(self, cause, change, code, uses):
        self._open()
        self._direct()
        if not all(isinstance(x, str) and x.strip() for x in (cause, change)):
            raise FixError("cause(오류를 읽고 짚은 원인)와 change(무엇을 바꾸나)를 둘 다 적을 것")
        if self.state["waiting"] != "fix":
            raise FixError("먼저 돌려 보고 나온 글(output)과 끝 코드(exit_code)를 넣을 것. 돌리지 않고 고치지 않는다")
        diff = ""
        if code is not None:
            if self.state["file"].endswith(".mjs"):
                raise FixError(NO_NODE)
            code = _tidy(code)
            if code == self.code:
                raise FixError("code 가 지금 예제와 같음. 바꿀 것이 없으면 code 를 빼거나 stop 을 쓸 것")
            if bundle._secret_hits(code):
                raise FixError("code 에 비밀값처럼 보이는 글이 있음. 값은 적지 않는다")
            if isinstance(uses, dict) and any(bundle._secret_hits(str(x)) for pair in uses.items() for x in pair):
                raise FixError("uses 에 비밀값처럼 보이는 글이 있음. 이름만 적는다")
            new = self.check_code(code, uses, self.state)
            _refuse_written(code, self.state["expect"], self.state["written"])
            diff = "\n".join(difflib.unified_diff(self.code.splitlines(), code.splitlines(), "앞", "뒤", lineterm=""))
            _write(self.root, self.file, code)
            self.state |= {"code": _sha(code), "uses": new, "written": written_in(code, self.state["expect"])}
        self.state["waiting"] = "run"
        self._save({"kind": "fix", "cause": _clean(cause), "change": _clean(change), "diff": diff})
        return (f"고침 {fixes(self.state)}/{LIMIT}. " + (f"{self.state['file']} 을 바꿈. " if code is not None else "파일은 그대로 둠. ")
                + "GUIDE.md 의 줄로 다시 돌려 나온 글(output)과 끝 코드(exit_code)를 넣는다.")

    def stop(self, why):
        self._open()
        if self.state["waiting"] != "fix":
            raise FixError("돌지 않은 결과(output, exit_code)를 먼저 넣을 것")
        self.state["ended"] = STOPPED
        self._save({"kind": "stop", "why": _clean(why)})
        return f"멈춤. 사람에게 알릴 것: {_clean(why)}\n고친 기록: {os.path.join(self.out, LOG)}"


def written_in(code, expect):
    """기대한 칸 가운데 셈하지 않고 상수로 찍는 칸과 그 상수들. {"right": ["1"]}. 파이썬만 보고, 글로 보는 것이라 일부러 숨긴 것은 못 본다."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return {}
    ranges = {e["key"].split(".")[-1]: (e["min"], e["max"]) for e in expect}
    bound, docs = {}, set()                 # 이름 → 거기에 넣은 것(줄 차례). 셈으로 바꾸는 줄은 None
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                both = isinstance(t, (ast.Tuple, ast.List)) and isinstance(n.value, (ast.Tuple, ast.List)) and len(t.elts) == len(n.value.elts)
                for one, v in zip(t.elts, n.value.elts) if both else [(t, n.value)]:
                    if isinstance(one, ast.Name):
                        bound.setdefault(one.id, []).append((n.lineno, v))
        elif isinstance(n, (ast.AugAssign, ast.For, ast.AnnAssign, ast.NamedExpr)) and isinstance(n.target, ast.Name):
            bound.setdefault(n.target.id, []).append((n.lineno, n.value if isinstance(n, (ast.AnnAssign, ast.NamedExpr)) else None))
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            docs.add(id(n.value))           # 설명 글

    def number(v, low, high):
        """맨 숫자이고 기대 범위 안인가."""
        try:
            return low <= ast.literal_eval(v) <= high
        except (ValueError, TypeError, SyntaxError):
            return False

    def constants(v, key, names=True):
        """v 가 상수로만 된 셈이면 그 글들, 아니면 빈 목록."""
        if v is None:
            return []
        while isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("int", "float", "round", "bool") and v.args:
            v = v.args[0]
        if isinstance(v, ast.Name) and names:
            put = [x for _, x in sorted(bound.get(v.id, []), key=lambda p: p[0])]
            each = [constants(x, key, False) for x in put]
            if put and all(each):
                return [c for one in each for c in one]
            return each[-1] if put and each[-1] and number(put[-1], *ranges[key]) else []      # 셈해 놓고 끝에 정답으로 덮은 것
        parts = list(ast.walk(v))
        fixed = any(isinstance(x, ast.Constant) for x in parts) and not any(isinstance(x, (ast.Name, ast.Call, ast.Attribute, ast.Subscript, ast.NamedExpr)) for x in parts)
        return [ast.unparse(v)] if fixed else []

    def label(k):
        """칸 이름으로 쓴 글. 이름에 한 번 넣어 둔 글까지."""
        if isinstance(k, ast.Name) and len(bound.get(k.id, [])) == 1:
            k = bound[k.id][0][1]
        return k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else None

    def rows(v):
        return v.elts if isinstance(v, (ast.List, ast.Tuple, ast.Set)) else []

    def filled(text, args, hole):
        """글의 빈자리에 넣는 것: '{"right": %d}' % 1"""
        holes = list(re.finditer(hole, text))
        return [(key, args[i]) for key in ranges for i, m in enumerate(holes) if i < len(args) and re.search(rf"""["']{re.escape(key)}["']\s*:\s*$""", text[:m.start()])]

    def beside(parts):
        """이어 찍는 것: print('"right":', 1), f'"right": {1}'"""
        parts = [p.value if isinstance(p, ast.FormattedValue) else p for p in parts]
        return [(key, b) for a, b in zip(parts, parts[1:]) if isinstance(a, ast.Constant) and isinstance(a.value, str)
                for key in ranges if re.search(rf"""["']{re.escape(key)}["']\s*:\s*$""", a.value)]

    def pairs_in(n):
        """그 자리에서 (칸 이름, 값)으로 짝지어지는 것."""
        if isinstance(n, ast.Dict):
            return [(label(k), v) for k, v in zip(n.keys, n.values)]
        if isinstance(n, ast.Assign):
            return [(label(t.slice), n.value) for t in n.targets if isinstance(t, ast.Subscript)]
        if isinstance(n, (ast.Tuple, ast.List)):                 # dict([("right", 1)])
            return [(label(n.elts[0]), n.elts[1])] if len(n.elts) == 2 else []
        if isinstance(n, ast.DictComp):
            return [(label(k), n.value) for g in n.generators for k in rows(g.iter)]
        if isinstance(n, ast.JoinedStr):
            return beside(n.values)
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) and label(n.left):
            return filled(label(n.left), rows(n.right) or [n.right], r"%[^%\s\w]*[\d.]*[a-zA-Z]")
        if not isinstance(n, ast.Call):
            return []
        name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else None
        if name in ("dict", "update"):
            return [(k.arg, k.value) for k in n.keywords]
        if name in ("setdefault", "__setitem__") and len(n.args) == 2:
            return [(label(n.args[0]), n.args[1])]
        if name == "fromkeys" and len(n.args) == 2:
            return [(label(k), n.args[1]) for k in rows(n.args[0])]
        if name == "zip" and len(n.args) == 2:
            return [(label(k), v) for k, v in zip(rows(n.args[0]), rows(n.args[1]))]
        if name == "format" and isinstance(n.func, ast.Attribute) and label(n.func.value):
            return filled(label(n.func.value).replace("{{", "  ").replace("}}", "  "), n.args, r"\{[^{}]*\}")
        return beside(n.args) if name == "print" else []

    found = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:   # 찍을 글에 통째로 적은 것
            for key in ranges:
                found.setdefault(key, set()).update(re.findall(rf"""["']{re.escape(key)}["']\s*:\s*(-?[\d.]+)""", n.value))
        for key, v in pairs_in(n):
            if key in ranges:
                found.setdefault(key, set()).update(constants(v, key))
    return {k: sorted(v) for k, v in found.items() if v}


def fixed_text(state):
    return f"고쳐서 돎(고친 곳 {fixes(state)}군데, 확인하세요)"


def log_text(state):
    """사람이 보는 고친 기록."""
    fence = "~~~~"
    end = {RIGHT: "기대 결과와 맞음", FIXED: f"{fixed_text(state)}. {LOOK}", STOPPED: "돌지 않은 채 멈춤", None: "고치는 중"}[state["ended"]]
    out = ["# 첫 작업 예제를 고친 기록", "", f"예제: {bundle._md(state['title'])} (`{state['file']}`)", f"지금: {end}. 고친 횟수 {fixes(state)}/{LIMIT}", "",
           "기대 결과(바꾸지 않음): " + ", ".join(f"`{e['key']}` {e['min']:g}~{e['max']:g}" for e in state["expect"]), ""]
    n = 0
    for t in state["tries"]:
        if t["kind"] == "run":
            out += ["## 돌려 봄: " + ("다름" if not t["ok"] else "기대 범위 안" if n else "맞음"), ""] + [f"- {bundle._md(w)}" for w in t["wrong"]]
            out += ["", fence, t["said"].replace(fence, "~~~"), fence, ""] if t["said"] else [""]
        elif t["kind"] == "fix":
            n += 1
            out += [f"## 고침 {n}", "", f"- 원인: {bundle._md(t['cause'])}", f"- 바꾼 것: {bundle._md(t['change'])}", ""]
            out += [fence + "diff", t["diff"].replace(fence, "~~~"), fence, ""] if t["diff"] else ["" if t.get("again") else "파일은 바꾸지 않음", ""]
        else:
            out += ["## 고치지 않고 멈춤", "", f"- 까닭: {bundle._md(t['why'])}", ""]
    return "\n".join(out)
