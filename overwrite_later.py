"""Правило overwritten-later: запись флага в одной программе безусловно перезаписана другой
программой позже в том же цикле — раньше, чем её кто-то прочитал.

Боевой случай (котельная, ручная разметка независимого замера): `protection` по «ремонту»
снимает пуск котла `pers.runKotel := FALSE`, а `work`, вызванная позже в том же цикле,
безусловно пишет `pers.runKotel := pers.RunKotelRemote` — ремонт котёл не останавливает.
Каждая программа по отдельности верна; ошибка только в порядке вызова, и ни компилятор, ни
построчные правила её не видят.

Порядок — из конфигурации задач (вызовы программ в задаче по порядку) и вызовов программ
из программ; без задач (.export) корни — программы, которые никто не вызывает. Разные
задачи не сравниваются: между ними порядок не определён.

Находка — когда после записи W (в P1) программа P2 позже в цикле пишет ту же переменную
безусловно или всеми ветками IF/ELSE (CASE с ELSE), а между ними её никто не читает.
Не находка:
  A — всё, из чего P2 берёт новое значение, сброшено в той же ветке P1, что и запись
      (авария гасит и местный, и удалённый пуск: перезапись даёт то же самое);
  B — запись повторена позже под тем же условием (так исправляют: `IF remont` в `work`);
  C — новое значение в P2 зависит от условия записи P1 (`run := remote AND NOT remont`):
      P2 условие учитывает.
Только BOOL: флаг, а не расчётная величина. Уровень: условие или имя флага про аварию /
останов — high; прочее (ремонт, режимы) — medium.

Разбор тела — свой (дерево IF/CASE/циклов по маске комментариев и строк), тот же, что у
tools/mutate.py --pattern, где правило было заготовкой.
"""
import bisect
import re

import engine
from engine import q

_TOK = re.compile(r"\b(IF|THEN|ELSIF|ELSE|END_IF|CASE|OF|END_CASE|FOR|DO|END_FOR|WHILE|"
                  r"END_WHILE|REPEAT|UNTIL|END_REPEAT)\b|;", re.I)
_LABEL = re.compile(r"^\s*((?:[A-Za-z0-9_#.+\-]+(?:\s*\.\.\s*[A-Za-z0-9_#.+\-]+)?)"
                    r"(?:\s*,\s*[A-Za-z0-9_#.+\-]+(?:\s*\.\.\s*[A-Za-z0-9_#.+\-]+)?)*)\s*:(?!=)")
_PATH = r"[A-Za-z_]\w*(?:\s*\[[^\]\n]*\])?(?:\s*\.\s*[A-Za-z_]\w*(?:\s*\[[^\]\n]*\])?)*"
_ASSIGN = re.compile(r"^\s*(" + _PATH + r")\s*:=\s*(.*?)\s*;?\s*$", re.S)
_IDENT_PATH = re.compile(r"(?<![\w.#])" + _PATH)
# авария / останов: в условии записи или в имени флага
_ALARM = re.compile(r"alarm|avar|fault|error|trip|emerg|stop|ostan|авар|останов|неиспр", re.I)


class Body:
    """Тело ST → дерево: stmt / if (ветки) / case (ветки, else) / loop."""

    def __init__(self, text):
        self.text = text
        self.mask = engine.st_mask(text)
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self.toks = [((m.group(1) or ";").upper(), m.start(), m.end())
                     for m in _TOK.finditer(self.mask)]
        self.i = 0
        self.pos = 0
        try:
            self.items, _ = self._block(set(), case=False)
        except Exception:                      # разбор не сошёлся: тело без дерева
            self.items = []

    def line(self, pos):
        return bisect.bisect_right(self.starts, pos)

    def _stmt(self, a, b, semi_end, case):
        out = []
        seg = self.mask[a:b]
        while case:
            m = _LABEL.match(seg)
            if not m:
                break
            off = len(seg) - len(seg.lstrip())
            out.append({"kind": "label", "labels": m.group(1), "line": self.line(a + off)})
            a += m.end()
            seg = self.mask[a:b]
        if not seg.strip():
            return out
        off = len(seg) - len(seg.lstrip())
        st = {"kind": "stmt", "s": a + off, "e": semi_end}
        st["line"] = self.line(st["s"])
        st["mtext"] = self.mask[st["s"]:semi_end]
        out.append(st)
        return out

    def _find(self, kinds):
        j = self.i
        while j < len(self.toks) and self.toks[j][0] not in kinds:
            j += 1
        return j if j < len(self.toks) else None

    def _block(self, stops, case):
        items = []
        seg = self.pos
        while self.i < len(self.toks):
            kw, s, e = self.toks[self.i]
            if kw in stops:
                items += self._stmt(seg, s, s, case)
                self.pos = s
                return items, kw
            if kw == ";":
                items += self._stmt(seg, s, e, case)
                self.i += 1
                self.pos = seg = e
                continue
            for pre in self._stmt(seg, s, s, case):
                if pre["kind"] == "stmt":
                    pre["kind"] = "junk"
                items.append(pre)
            if kw == "IF":
                node = self._if(s, e)
            elif kw == "CASE":
                node = self._case(s, e)
            elif kw in ("FOR", "WHILE"):
                node = self._loop(kw, s, e)
            elif kw == "REPEAT":
                node = self._repeat(s, e)
            else:
                self.i += 1
                self.pos = seg = e
                continue
            if node is None:
                raise ValueError("не сошлось")
            items.append(node)
            seg = self.pos
        items += self._stmt(seg, len(self.mask), len(self.mask), case)
        self.pos = len(self.mask)
        return items, None

    def _if(self, s, e):
        node = {"kind": "if", "line": self.line(s), "branches": []}
        kw = "IF"
        self.i += 1
        self.pos = e
        while True:
            br = {"kw": kw}
            if kw in ("IF", "ELSIF"):
                j = self._find({"THEN"})
                if j is None:
                    return None
                _t, ts, te = self.toks[j]
                br["cond"] = self.mask[self.pos:ts]
                self.i = j + 1
                self.pos = te
            else:
                br["cond"] = None
            items, stop = self._block({"ELSIF", "ELSE", "END_IF"}, case=False)
            br["items"] = items
            if stop is None:
                return None
            _t, ss, se = self.toks[self.i]
            node["branches"].append(br)
            self.i += 1
            self.pos = se
            if stop == "END_IF":
                return node
            kw = stop

    def _case(self, s, e):
        self.i += 1
        j = self._find({"OF"})
        if j is None:
            return None
        _t, os_, oe = self.toks[j]
        node = {"kind": "case", "line": self.line(s), "sel": self.mask[e:os_].strip(),
                "branches": [], "else": None}
        self.i = j + 1
        self.pos = oe
        items, stop = self._block({"ELSE", "END_CASE"}, case=True)
        cur = None
        for it in items:
            if it["kind"] == "label":
                cur = {"items": []}
                node["branches"].append(cur)
                continue
            if cur is None:
                cur = {"items": []}
                node["branches"].append(cur)
            cur["items"].append(it)
        if stop == "ELSE":
            _t, es, ee = self.toks[self.i]
            self.i += 1
            self.pos = ee
            el_items, stop = self._block({"END_CASE"}, case=False)
            node["else"] = {"items": el_items}
        if stop != "END_CASE":
            return None
        self.i += 1
        self.pos = self.toks[self.i - 1][2]
        return node

    def _loop(self, kw, s, e):
        self.i += 1
        j = self._find({"DO"})
        if j is None:
            return None
        _t, ds, de = self.toks[j]
        node = {"kind": "loop", "line": self.line(s), "head": self.mask[s:de]}
        self.i = j + 1
        self.pos = de
        items, stop = self._block({"END_" + kw}, case=False)
        if stop != "END_" + kw:
            return None
        node["items"] = items
        self.i += 1
        self.pos = self.toks[self.i - 1][2]
        return node

    def _repeat(self, s, e):
        self.i += 1
        self.pos = e
        items, stop = self._block({"UNTIL"}, case=False)
        if stop != "UNTIL":
            return None
        self.i += 1
        j = self._find({"END_REPEAT"})
        if j is None:
            return None
        node = {"kind": "loop", "line": self.line(s), "head": "", "items": items}
        self.i = j + 1
        self.pos = self.toks[j][2]
        return node

    def walk(self, items=None, ctx=()):
        """(элемент, контекст [(узел, № ветки)…]) по всем уровням; ELSE у CASE — ветка -1."""
        for it in (self.items if items is None else items):
            yield it, ctx
            if it["kind"] in ("if", "case"):
                for bi, br in enumerate(it["branches"]):
                    yield from self.walk(br["items"], ctx + ((it, bi),))
                if it["kind"] == "case" and it["else"]:
                    yield from self.walk(it["else"]["items"], ctx + ((it, -1),))
            elif it["kind"] == "loop":
                yield from self.walk(it["items"], ctx + ((it, 0),))


def _norm(p):
    return re.sub(r"\s+", "", p).lower()


class _Ctx:
    """Программы проекта, их тела и разрешение имён (engine.Symbols)."""

    def __init__(self, root, pous, syms):
        self.root = root
        self.pous = pous
        self.syms = syms
        self.pou_lower = syms.pou_lower
        self.progs = {n.lower(): n for n, d in pous.items()
                      if d.get("kw") == "PROGRAM" and d.get("lang", "ST") == "ST"
                      and (d.get("body") or "").strip()}
        self.bodies = {n: Body(pous[n]["body"]) for n in self.progs.values()}

    def canon(self, pou, path):
        """Общее имя для разных программ: глобал — `список.имя`, переменная программы —
        `программа.имя`; элемент массива и локальная ФБ — None."""
        p = _norm(path)
        if "[" in p:
            return None
        segs = p.split(".")
        s = self.syms
        if segs[0] in s.pvars.get(pou, {}):
            return f"{pou.lower()}.{p}" if self.pous[pou].get("kw") == "PROGRAM" else None
        if segs[0] in s.lists and segs[0] and len(segs) > 1:
            return p
        if segs[0] in s.gowner:
            return f"{s.gowner[segs[0]]}.{p}"
        if segs[0] in self.pou_lower and len(segs) > 1:
            return p
        return None

    def reads(self, pou, text):
        out = set()
        for m in _IDENT_PATH.finditer(text):
            c = self.canon(pou, m.group(0))
            if c:
                out.add(c)
        return out

    def calls(self, text):
        return [self.progs[m.group(1).lower()]
                for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\s*\(", text)
                if m.group(1).lower() in self.progs]

    def is_bool(self, pou, path):
        return self.syms.elem(path, pou) == "BOOL"


def _assign(it):
    return _ASSIGN.match(it["mtext"]) if it.get("kind") == "stmt" else None


def _covers(C, items, pou):
    """Переменные, которые эти элементы пишут при ЛЮБОМ исходе (не из себя самих)."""
    out = set()
    for it in items:
        if it["kind"] == "stmt":
            m = _assign(it)
            if m:
                c = C.canon(pou, m.group(1))
                if c and c not in C.reads(pou, m.group(2)):
                    out.add(c)
        elif it["kind"] == "if" and it["branches"][-1]["kw"] == "ELSE":
            sets = [_covers(C, br["items"], pou) for br in it["branches"]]
            out |= set.intersection(*sets) if sets else set()
        elif it["kind"] == "case" and it["else"]:
            sets = [_covers(C, br["items"], pou) for br in it["branches"]] + \
                   [_covers(C, it["else"]["items"], pou)]
            out |= set.intersection(*sets) if sets else set()
    return out


def _events(C, pou):
    """Записи и чтения по верхнеуровневым элементам тела программы."""
    B = C.bodies[pou]
    entries = []
    for top in B.items:
        e = {"prog": pou, "line": top.get("line"), "writes": [], "reads": set(), "calls": []}
        for it, ctx in B.walk([top]):
            if it["kind"] == "stmt":
                m = _assign(it)
                if m:
                    c = C.canon(pou, m.group(1))
                    if c:
                        conds = [" ".join((n["branches"][bi]["cond"] or "").split())
                                 for n, bi in ctx if n["kind"] == "if" and bi >= 0]
                        e["writes"].append({"var": c, "path": m.group(1).strip(),
                                            "line": it["line"], "rhs": m.group(2).strip(),
                                            "conds": conds, "ctx": [(id(n), bi) for n, bi in ctx]})
                    e["reads"] |= C.reads(pou, m.group(2))
                    for x in re.findall(r"\[([^\]]*)\]", m.group(1)):
                        e["reads"] |= C.reads(pou, x)
                else:
                    e["reads"] |= C.reads(pou, it["mtext"])
                e["calls"] += C.calls(it["mtext"])
            elif it["kind"] == "if":
                for br in it["branches"]:
                    if br["cond"]:
                        e["reads"] |= C.reads(pou, br["cond"])
            elif it["kind"] in ("case", "loop"):
                e["reads"] |= C.reads(pou, it.get("sel") or it.get("head") or "")
        e["covers"] = _covers(C, [top], pou)
        entries.append(e)
    return entries


def _sequences(C):
    """Последовательности программ в цикле: [[имена по порядку]] — по задаче."""
    roots = []
    for t in C.root.iter(q("task")):
        names = [pi.get("name").rsplit(".", 1)[-1] for pi in t.iter(q("pouInstance"))
                 if pi.get("name")]
        roots.append([C.progs[n.lower()] for n in names if n.lower() in C.progs])
    if not any(roots):
        called = set()
        for n in C.progs.values():
            called |= {c for c in C.calls(C.bodies[n].mask) if c != n}
        roots = [[n] for n in sorted(set(C.progs.values()) - called)]
    return [r for r in roots if r]


def _timeline(bodies, root, depth=0, seen=()):
    out = []
    if root not in bodies or depth > 6 or root in seen:
        return out
    for e in bodies[root]:
        out.append(e)
        for c in e["calls"]:
            out += _timeline(bodies, c, depth + 1, seen + (root,))
    return out


def _base(v):
    """`pers.wordwritebit.0` → `pers.wordwritebit`: бит слова пишут целиком."""
    return re.sub(r"(\.\d+)+$", "", v)


def find(root, pous, syms):
    """→ [{var, p1, line1, rhs1, cond1, p2, line2, rhs2, safe_sources, fixed_later, high}]
    — все места; находка — те, где safe_sources и fixed_later ложны."""
    C = _Ctx(root, pous, syms)
    if len(C.progs) < 2:
        return []
    bodies = {n: _events(C, n) for n in C.bodies}
    written = {_base(x["var"]) for evs in bodies.values() for e in evs for x in e["writes"]}
    hits = []
    for seq in _sequences(C):
        tl = []
        for r in seq:
            tl += _timeline(bodies, r)
        for i, e in enumerate(tl):
            for w in e["writes"]:
                v = w["var"]
                for j in range(i + 1, len(tl)):
                    f = tl[j]
                    if v in f["covers"]:
                        if f["prog"] == e["prog"]:
                            break
                        cw = [x for x in f["writes"] if x["var"] == v]
                        srcs = set()
                        for x in cw:
                            srcs |= C.reads(f["prog"], x["rhs"])
                        same_branch = [x for x in e["writes"] if x["ctx"] == w["ctx"]]
                        cleared = {x["var"] for x in same_branch
                                   if x["rhs"].upper() in ("FALSE", "0")}
                        safe_a = bool(srcs) and srcs <= cleared
                        fixed_b = False
                        for k in range(j, len(tl)):
                            for x in tl[k]["writes"]:
                                if x["var"] == v and x["rhs"].upper() == w["rhs"].upper() and \
                                        x["conds"] and w["conds"] and \
                                        x["conds"][-1] == w["conds"][-1] and \
                                        (k > j or x["line"] > max(y["line"] for y in cw)):
                                    fixed_b = True
                        cond = w["conds"][-1] if w["conds"] else ""
                        # C: P2 сама учитывает условие P1 (`run := remote AND NOT remont`)
                        cvars = set()
                        for c in w["conds"]:
                            cvars |= C.reads(e["prog"], c)
                        accounted = bool(srcs & cvars)
                        # D: поздняя запись — зеркало внешней команды. Всё, из чего она
                        # берёт значение, программа сама нигде не пишет: это слово с панели,
                        # регистр Modbus, вход. Снять флаг должна сама панель — так и
                        # делают (владелец 05.12.2026: бит «в каскаде» панель сбрасывает при
                        # переключении на работу по мощности); переписанная запись в коде
                        # тогда не теряет ничего, что не вернёт сам источник.
                        external = bool(srcs) and not any(
                            _base(x) in written for x in srcs)
                        hits.append({"var": v, "path": w["path"], "p1": e["prog"],
                                     "line1": w["line"], "rhs1": w["rhs"], "cond1": cond,
                                     "p2": f["prog"],
                                     "line2": cw[0]["line"] if cw else f["line"],
                                     "rhs2": cw[0]["rhs"] if cw else "",
                                     "safe_sources": safe_a, "fixed_later": fixed_b,
                                     "accounted": accounted, "external": external,
                                     "bool": C.is_bool(e["prog"], w["path"]),
                                     "high": bool(_ALARM.search(cond)
                                                  or _ALARM.search(v.split(".")[-1]))})
                        break
                    if v in f["reads"]:
                        break
    uniq = {}
    for h in hits:
        uniq.setdefault((h["var"], h["p1"], h["line1"]), h)
    return list(uniq.values())


def heur_overwritten_later(root, pous, syms):
    """→ [(pou, строка, var как в коде, rhs1, cond1, p2, line2, rhs2, high, код строки)]."""
    out = []
    for h in find(root, pous, syms):
        # D глушит только режимные флаги: перезапись аварии/останова внешней командой —
        # находка всегда, даже если панель «должна» её снять
        if h["safe_sources"] or h["fixed_later"] or h["accounted"] or not h["bool"] \
                or (h["external"] and not h["high"]):
            continue
        lines = pous[h["p1"]]["body"].splitlines()
        code = lines[h["line1"] - 1].strip() if 0 < h["line1"] <= len(lines) else ""
        out.append((h["p1"], h["line1"], h["path"], h["rhs1"], h["cond1"], h["p2"],
                    h["line2"], h["rhs2"], h["high"], code))
    return sorted(out, key=lambda x: (x[0], x[1]))
