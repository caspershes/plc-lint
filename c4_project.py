#!/usr/bin/env python3
"""Чтение проекта CODESYS 4 прямо из папки: `Имя.fbsdev/`, `Имя.fbslib/`, рабочая область `Имя.fbsws`
или каталог, где они лежат. Без выгрузки PLCopen XML и без самого CODESYS.

Зачем. В CODESYS 4 проект — это папка обычных файлов под git: POU на ST лежит текстом,
LD — JSON-моделью после объявления. Значит, проверять его можно прямо в CI рядом с
`c4-cli bootapp compile`, ничего не выгружая руками.

Путь реализации тот же, что у CODESYS .export (export_file.py): из файлов собирается
дерево В ФОРМЕ PLCopenXML и отдаётся обычному engine.analyze(). Второго движка нет —
правила, тексты и фикстуры одни на все форматы.

Номера строк. Находка должна указывать в исходный файл (`Application.iecapp^/PLC_PRG.prg.st:12`),
а правила считают строки тела POU. Поэтому тело кладётся в дерево, предварённое пустыми
строками ровно на высоту объявления: строка тела N — это строка N файла. Пустые строки
правилам не мешают (ни одно не считает их кодом), зато номера в подробностях находок
(«ветвь на строке 14 перекрыта строкой 9») тоже оказываются номерами файла.

LD. Модель LadderDataModel переводится в эквивалентный ST (см. LadderToST): контакты,
нормально замкнутые, фронты, последовательно/параллельно, блоки с EN/ENO, катушки,
set/reset, переходы, метки и возврат. Каждая строка ST ставится на строку JSON того
элемента, из которого она получена, — находка на LD-программе ведёт к катушке или блоку.

Формат разобран на живых проектах и пакете CODESYS 4 1.1.0.0 (метаданные модели LD — из
CODESYS.C4.Ladder.Ap.Core.Api.dll, синтаксис проверен компилятором c4-cli). Чего нет в
образцах, то не угадываем: неизвестный файл попадает в отчёт как «не поддержано: …», а не
теряется молча и не роняет разбор.

Только стандартная библиотека: движок обещает работу офлайн и без зависимостей.
"""
import bisect
import json
import os
import re
import xml.etree.ElementTree as ET
from json.decoder import scanstring
from json.scanner import NUMBER_RE

import export_file

PROJECT_SUFFIX = ".fbsdev"
LIBRARY_SUFFIX = ".fbslib"
PROJECT_SUFFIXES = (PROJECT_SUFFIX, LIBRARY_SUFFIX)
WORKSPACE_SUFFIX = ".fbsws"
APP_SUFFIX = ".iecapp^"

# POU верхнего уровня: имя.тип.язык
_POU_FILE = re.compile(r"^(?P<name>.+)\.(?P<kind>prg|fb|fn)\.(?P<lang>st|ld)$", re.I)
# вложенные объекты POU: метод, действие, свойство, переход
_SUB_FILE = re.compile(r"^(?P<name>.+)\.(?P<kind>meth|act|prop|trans)\.(?P<lang>st|ld)$", re.I)
_TYPE_FILE = re.compile(r"^(?P<name>.+)\.(?P<kind>struct|enum|union|alias)$", re.I)
_KIND = {"prg": "program", "fb": "functionBlock", "fn": "function"}
_KW = {"program": "PROGRAM", "functionBlock": "FUNCTION_BLOCK", "function": "FUNCTION"}
# служебное CODESYS 4: не анализируется и в отчёт не попадает
_SERVICE_DIRS = {".intermediate", ".bootapp", ".library-cache", ".devdesc-cache", ".git"}

# Ключи «не поддержано»: тексты для отчёта (ru/en) — в UNSUPPORTED_TEXT ниже.
UNSUPPORTED_TEXT = {
    "gvl": ("список глобальных переменных: формат файла CODESYS 4 не подтверждён образцом",
            "global variable list: the CODESYS 4 file format is not confirmed by a sample"),
    "sub": ("переход, свойство на LD или метод/действие/свойство вне папки своего POU "
            "`Имя.fb.st^/`: не анализируется",
            "transition, Ladder property, or a method/action/property outside its POU folder "
            "`Name.fb.st^/`: not analyzed"),
    "type": ("тип данных: прочитано только имя типа, поля не анализируются",
             "data type: only the type name is read, members are not analyzed"),
    "other": ("объект этого вида не поддержан: образца содержимого пока нет",
              "objects of this kind are not supported yet: no content sample"),
    "broken": ("файл не разобран: {err}", "file could not be parsed: {err}"),
    "json": ("JSON-объект этого вида не поддержан (не задачи и не библиотеки): образца пока нет",
             "JSON object of this kind is not supported (neither tasks nor libraries): no sample yet"),
    "json-broken": ("JSON не разобран: {err}", "JSON could not be parsed: {err}"),
    "ld": ("элемент LD не разобран: {what}", "LD element not translated: {what}"),
    "undeclared-skipped": ("проверка необъявленных переменных пропущена: в проекте есть объекты, "
                           "которые могут объявлять имена ({what})",
                           "the undeclared-variable check was skipped: the project has objects "
                           "that may declare names ({what})"),
}


def unsupported_text(item, lang="ru"):
    """Строка отчёта для записи из Project.unsupported."""
    ru, en = UNSUPPORTED_TEXT[item["key"]]
    text = (en if lang == "en" else ru).format(**item.get("args", {}))
    return f"{item['path']}: {text}" if item.get("path") else text


# ====================== JSON с номерами строк ======================

class _Obj(dict):
    """Объект JSON, который помнит строку своей открывающей скобки в файле."""
    line = 0


_WS = re.compile(r"[ \t\n\r]*")


def json_with_lines(text, first_line=1):
    """json.loads, но у каждого объекта есть .line — номер строки в файле.
    first_line — номер строки файла, с которой начинается text."""
    nl = [i for i, ch in enumerate(text) if ch == "\n"]

    def line_of(pos):
        return first_line + bisect.bisect_left(nl, pos)

    def ws(i):
        return _WS.match(text, i).end()

    def value(i):
        i = ws(i)
        ch = text[i:i + 1]
        if ch == "{":
            obj = _Obj()
            obj.line = line_of(i)
            i = ws(i + 1)
            # строка первого ключа ("$type": "Coil") читается лучше, чем строка скобки
            obj.line = line_of(i) if text[i:i + 1] == '"' else obj.line
            if text[i:i + 1] == "}":
                return obj, i + 1
            while True:
                i = ws(i)
                if text[i:i + 1] != '"':
                    raise ValueError(f"ожидался ключ, строка {line_of(i)}")
                key, i = scanstring(text, i + 1)
                i = ws(i)
                if text[i:i + 1] != ":":
                    raise ValueError(f"ожидалось ':', строка {line_of(i)}")
                obj[key], i = value(i + 1)
                i = ws(i)
                if text[i:i + 1] == ",":
                    i += 1
                    continue
                if text[i:i + 1] == "}":
                    return obj, i + 1
                raise ValueError(f"ожидалось ',' или '}}', строка {line_of(i)}")
        if ch == "[":
            arr = []
            i = ws(i + 1)
            if text[i:i + 1] == "]":
                return arr, i + 1
            while True:
                v, i = value(i)
                arr.append(v)
                i = ws(i)
                if text[i:i + 1] == ",":
                    i += 1
                    continue
                if text[i:i + 1] == "]":
                    return arr, i + 1
                raise ValueError(f"ожидалось ',' или ']', строка {line_of(i)}")
        if ch == '"':
            return scanstring(text, i + 1)
        for lit, val in (("true", True), ("false", False), ("null", None)):
            if text.startswith(lit, i):
                return val, i + len(lit)
        m = NUMBER_RE.match(text, i)
        if m:
            integer, frac, exp = m.groups()
            if frac or exp:
                return float(integer + (frac or "") + (exp or "")), m.end()
            return int(integer), m.end()
        raise ValueError(f"неожиданный символ {ch!r}, строка {line_of(i)}")

    v, end = value(0)
    if text[ws(end):].strip():
        raise ValueError("лишний текст после JSON")
    return v


# ====================== LD → ST ======================

def _ty(el):
    return (el or {}).get("$type", "") if isinstance(el, dict) else ""


def _expr(operand):
    return ((operand or {}).get("Expression") or "").strip() if isinstance(operand, dict) else ""


def _mod(holder):
    """Модификатор операнда или пина: (инверсия, фронт, запоминание).
    Перечисления в JSON CODESYS 4 строковые; числа принимаем на всякий случай."""
    m = (holder or {}).get("Modifier") or {}
    edge = m.get("Edge", "None")
    storage = m.get("Storage", "None")
    edge = {1: "Rising", 2: "Falling"}.get(edge, edge) if isinstance(edge, int) else edge
    storage = {1: "Set", 2: "Reset"}.get(storage, storage) if isinstance(storage, int) else storage
    return bool(m.get("Negation")), edge or "None", storage or "None"


_ATOM = re.compile(r"^(?:NOT\s+)?[\w.#%\[\]$']+$", re.I)
_CALLISH = re.compile(r"^[\w.]+\(.*\)$", re.S)


def _balanced_parens(s):
    """Вся строка — одна скобочная группа `( … )`?"""
    if not (s.startswith("(") and s.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(s):
        depth += ch == "("
        depth -= ch == ")"
        if depth == 0 and i < len(s) - 1:
            return False
    return True


def _atom(s):
    s = s.strip()
    if _ATOM.match(s) or _balanced_parens(s) or (_CALLISH.match(s) and _balanced_parens(s[s.index("("):])):
        return s
    return f"({s})"


def _not(s):
    s = s.strip()
    if s.upper().startswith("NOT ") and _ATOM.match(s):
        return s[4:].strip()
    return f"NOT {_atom(s)}"


def _and(a, b):
    if not a or a == "TRUE":
        return b
    if not b or b == "TRUE":
        return a
    return f"{_atom(a)} AND {_atom(b)}"


_INFIX = {"AND": "AND", "OR": "OR", "XOR": "XOR", "ADD": "+", "SUB": "-", "MUL": "*",
          "DIV": "/", "MOD": "MOD", "GT": ">", "GE": ">=", "EQ": "=", "NE": "<>",
          "LE": "<=", "LT": "<"}
# вспомогательные «функции» фронта: в CODESYS это неявные экземпляры R_TRIG/F_TRIG
EDGE_FUNCS = {"Rising": "LD_RISING", "Falling": "LD_FALLING"}


class LadderToST:
    """LadderDataModel → строки ST, каждая со строкой файла, из которой она получена.

    Поток мощности — логическое выражение слева направо: контакт добавляет «И»,
    закрытая параллель — «ИЛИ» ветвей, открытая параллель раздаёт поток нескольким
    катушкам. Катушка пишет поток в переменную, set/reset — по условию. Блок вызывается
    с потоком на входе EN (или на первом входе без своей цепочки), выход ENO или главный
    выход несёт поток дальше."""

    def __init__(self):
        self.out = []            # [(строка файла, текст)]
        self.unparsed = []       # [(строка файла, что не разобрано)]
        self.labels = set()
        self.edges = 0

    def emit(self, line, text):
        self.out.append((line or 0, text))

    def unknown(self, el, why=None):
        what = why or (_ty(el) or "?")
        self.unparsed.append((getattr(el, "line", 0), what))
        self.emit(getattr(el, "line", 0), f"(* LD: не разобрано: {what} *)")

    def model(self, data):
        if _ty(data) != "LadderDataModel":
            self.unknown(data, f"корень модели {_ty(data) or '?'}")
            return
        for i, net in enumerate(data.get("Networks") or [], 1):
            self.network(net, i)

    def network(self, net, num):
        if _ty(net) != "Network":
            self.unknown(net)
            return
        line = getattr(net, "line", 0)
        title = (net.get("Title") or "").strip()
        comment = (net.get("Comment") or "").strip()
        if title or comment:
            text = " ".join(x for x in (title, comment) if x).replace("*)", "* )")
            self.emit(line, f"(* {text} *)")
        if net.get("OutCommented"):
            self.emit(line, f"(* сеть {num} закомментирована *)")
            return
        label = (net.get("Label") or "").strip()
        if label:
            self.labels.add(label.lower())
            self.emit(line, f"{label}:")
        seq = net.get("Sequence") or {}
        self.sequence(seq.get("Elements") or [], "TRUE")

    def sequence(self, elements, flow):
        """Цепочка элементов; возвращает поток (выражение) на её правом конце."""
        for el in elements:
            t = _ty(el)
            line = getattr(el, "line", 0)
            if t == "Contact":
                neg, edge, _st = _mod(el.get("Operand"))
                term = _expr(el.get("Operand"))
                if not term:
                    self.unknown(el, "контакт без переменной")
                    continue
                if edge in EDGE_FUNCS:
                    self.edges += 1
                    term = f"{EDGE_FUNCS[edge]}({term})"
                flow = _and(flow, _not(term) if neg else term)
            elif t == "Coil":
                self.coil(el, flow, line)
            elif t == "InVariable":
                term = _expr(el.get("Operand"))
                neg, _e, _s = _mod(el.get("Operand"))
                flow = (_not(term) if neg else term) or flow
            elif t == "OutVariable":
                target = _expr(el.get("Operand"))
                if target:
                    self.emit(line, f"{target} := {flow};")
            elif t == "ParallelClosed":
                branches = [self.sequence((b or {}).get("Elements") or [], "TRUE")
                            for b in el.get("Branches") or []]
                branches = [b for b in branches if b]
                if branches:
                    flow = _and(flow, " OR ".join(_atom(b) for b in branches)
                                if len(branches) > 1 else branches[0])
            elif t == "ParallelOpen":
                for b in el.get("Branches") or []:
                    self.sequence((b or {}).get("Elements") or [], flow)
            elif t == "Jump":
                target = (el.get("Target") or "").strip()
                cond = _not(flow) if el.get("Negation") else flow
                stmt = f"JMP {target};"
                self.emit(line, stmt if cond == "TRUE" else f"IF {cond} THEN {stmt} END_IF;")
            elif t == "Return":
                cond = _not(flow) if el.get("Negation") else flow
                self.emit(line, "RETURN;" if cond == "TRUE" else f"IF {cond} THEN RETURN; END_IF;")
            elif t == "Block":
                flow = self.block(el, flow, line)
            elif t == "StructuredTextBlock":
                self.st_block(el, line)
            else:
                self.unknown(el)
        return flow

    def st_block(self, el, line):
        """ST-блок в цепи LD: `{"$type": "StructuredTextBlock", "Code": "…"}` (формат — модель
        пакета Ladder 0.2.0, код внутри компилятор c4-cli разбирает и ошибки в нём находит).
        Выполняется ли код только при потоке питания, без ПЛК не проверить, поэтому он
        проверяется как есть, без условия: так не появятся находки про условное выполнение,
        которого может не быть. Поток через блок проходит без изменений. Многострочный код
        встаёт одной строкой на строку элемента: `//` → `(* *)`, чтобы склейка не съела код."""
        code = el.get("Code")
        if not isinstance(code, str):
            self.unknown(el, "ST-блок без кода")
            return
        parts = []
        for ln in code.replace("\r\n", "\n").split("\n"):
            m = re.match(r"(.*?)//(.*)$", ln)
            if m and m.group(1).count("'") % 2 == 0:
                ln = f"{m.group(1)}(* {m.group(2).replace('*)', '* )').strip()} *)"
            if ln.strip():
                parts.append(ln.strip())
        if parts:
            self.emit(line, " ".join(parts))

    def coil(self, el, flow, line):
        target = _expr(el.get("Operand"))
        if not target:
            self.unknown(el, "катушка без переменной")
            return
        neg, _edge, storage = _mod(el.get("Operand"))
        if storage in ("Set", "Reset"):
            val = "TRUE" if storage == "Set" else "FALSE"
            cond = _not(flow) if neg else flow
            self.emit(line, f"{target} := {val};" if cond == "TRUE"
                      else f"IF {cond} THEN {target} := {val}; END_IF;")
        else:
            self.emit(line, f"{target} := {_not(flow) if neg else flow};")

    def block(self, el, flow, line):
        btype = (el.get("BlockType") or "").strip()
        inst = _expr(el.get("Instance"))
        en, eno = bool(el.get("En")), bool(el.get("Eno"))
        inputs = list(el.get("Inputs") or [])
        outputs = list(el.get("Outputs") or [])
        if not btype:
            self.unknown(el, "блок без типа")
            return flow

        flow_used = False
        en_cond = "TRUE"
        args = []                      # [(имя пина или '', значение)]
        for k, inp in enumerate(inputs):
            pin = inp.get("Pin") or {}
            pname = (pin.get("Name") or "").strip()
            elems = (inp.get("Sequence") or {}).get("Elements") or []
            if elems:
                val = self.sequence(elems, "TRUE")
            elif not flow_used:
                val, flow_used = flow, True
            else:
                val = ""
            neg, edge, _s = _mod(pin)
            if val and edge in EDGE_FUNCS:
                self.edges += 1
                val = f"{EDGE_FUNCS[edge]}({val})"
            if val and neg:
                val = _not(val)
            if en and k == 0 and (pname.upper() in ("EN", "")):
                en_cond = val or "TRUE"
                continue
            args.append((pname, val))

        outs = []                      # [(имя пина или '', приёмник или '', инверсия)]
        for k, o in enumerate(outputs):
            pin = o.get("Pin") or {}
            pname = (pin.get("Name") or "").strip()
            if eno and k == 0 and pname.upper() in ("ENO", ""):
                continue
            neg, _e, _s = _mod(pin)
            outs.append((pname, _expr((o.get("OutVariable") or {}).get("Operand")), neg))

        stmts = []
        if inst:
            call_args = ", ".join(f"{n} := {v}" if n else v for n, v in args if v)
            stmts.append(f"{inst}({call_args});")
            main = None
            for k, (pname, target, neg) in enumerate(outs):
                src = f"{inst}.{pname}" if pname else f"{inst}.Q"
                src = _not(src) if neg else src
                if k == 0:
                    main = src
                if target:
                    stmts.append(f"{target} := {src};")
            value = main
        else:
            vals = [v for _n, v in args if v]
            up = btype.upper()
            if up in _INFIX and len(vals) >= 2:
                op = _INFIX[up]
                value = f" {op} ".join(_atom(v) for v in vals)
            elif up == "NOT" and len(vals) == 1:
                value = _not(vals[0])
            elif up == "MOVE" and len(vals) == 1:
                value = vals[0]
            else:
                named = all(n for n, v in args if v) and any(n for n, v in args if v)
                value = f"{btype}(" + ", ".join(
                    (f"{n} := {v}" if named else v) for n, v in args if v) + ")"
            main_target = outs[0][1] if outs else ""
            if outs and outs[0][2]:
                value = _not(value)
            if main_target:
                stmts.append(f"{main_target} := {value};")
                value = main_target
            elif eno or not outs:
                # результат никуда не идёт: оставляем вызов, чтобы имена были видны
                stmts.append(f"{value};" if _CALLISH.match(value)
                             else f"{btype}(" + ", ".join(v for _n, v in args if v) + ");")
        if en_cond != "TRUE":
            self.emit(line, f"IF {en_cond} THEN")
            for s in stmts:
                self.emit(line, "    " + s)
            self.emit(line, "END_IF;")
        else:
            for s in stmts:
                self.emit(line, s)
        if eno:
            return en_cond
        return value or flow


def place(lines, first=1):
    """[(строка файла, текст)] → текст, где каждая строка стоит на своей строке файла.
    Порядок операторов сохраняется: если желаемая строка уже занята или раньше
    предыдущей, оператор встаёт на следующую свободную."""
    rows, last = {}, first - 1
    for ln, text in lines:
        ln = max(ln, last + 1)
        rows[ln] = text
        last = ln
    if not rows:
        return ""
    top = max(rows)
    return "\n".join(rows.get(i, "") for i in range(1, top + 1))


# ====================== разбор файлов POU ======================

_HEAD = re.compile(r"^\s*(PROGRAM|FUNCTION_BLOCK|FUNCTION|METHOD|ACTION|PROPERTY|INTERFACE)\b", re.I)
_VAR_OPEN = re.compile(r"^\s*VAR(?:_INPUT|_OUTPUT|_IN_OUT|_TEMP|_STAT|_EXTERNAL|_INST|_CONFIG)?\b", re.I)
_END_VAR = re.compile(r"\bEND_VAR\b", re.I)
_PRAGMA = re.compile(r"^\s*\{.*\}\s*$")
_END_POU = re.compile(r"^\s*END_(PROGRAM|FUNCTION_BLOCK|FUNCTION|METHOD|ACTION|PROPERTY)\b", re.I)
_LD_BEGIN = re.compile(r"^\s*__BEGIN_IMPLEMENTATION\s*\(\s*'(\w+)'\s*\)\s*$", re.M)
_LD_END = re.compile(r"^\s*__END_IMPLEMENTATION\s*$", re.M)


def _blank_comments(text):
    def repl(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    text = re.sub(r"\(\*.*?\*\)", repl, text, flags=re.S)
    return re.sub(r"//[^\n]*", repl, text)


def split_st(text):
    """Текст POU на ST → (объявление, номер первой строки тела (0-based), тело).

    Тело — от строки после последнего END_VAR блока объявлений до END_<POU>. Комментарии
    между объявлением и кодом относятся к телу: правило «нет комментариев» смотрит тело."""
    lines = text.split("\n")
    masked = _blank_comments(text).split("\n")
    head = next((i for i, ln in enumerate(masked) if _HEAD.match(ln)), 0)
    decl_end, in_var, i = head + 1, False, head + 1
    while i < len(masked):
        ln = masked[i]
        if in_var:
            if _END_VAR.search(ln):
                in_var, decl_end = False, i + 1
        elif _VAR_OPEN.match(ln):
            if _END_VAR.search(ln[_VAR_OPEN.match(ln).end():]):
                decl_end = i + 1
            else:
                in_var = True
        elif ln.strip() and not _PRAGMA.match(ln):
            break
        i += 1
    if in_var:                                    # объявление не закрыто: тела нет
        decl_end = len(lines)
    end = len(lines)
    for j in range(len(masked) - 1, decl_end - 1, -1):
        if _END_POU.match(masked[j]):
            end = j
            break
    return "\n".join(lines[:decl_end]), decl_end, "\n".join(lines[decl_end:end])


_PROP_HEAD = re.compile(r"^\s*PROPERTY_(GET|SET)\b(.*)$", re.I)
_PROP_END = re.compile(r"^\s*END_PROPERTY\b", re.I)
_PROP_SIG = re.compile(r"([A-Za-z_]\w*)\s*:\s*([^;]+?)\s*;?\s*$")


def property_parts(text):
    """Какие аксессоры есть в файле свойства: {"GET", "SET"} (тела может не быть у
    абстрактного свойства — тогда аксессор не анализируется)."""
    return {m.group(1).upper() for ln in _blank_comments(text).split("\n")
            for m in [_PROP_HEAD.match(ln)] if m and "ABSTRACT" not in m.group(2).upper()}


def property_part(text, part):
    """Свойство CODESYS 4 (`Имя.prop.st` в папке ФБ):

        PROPERTY_GET Gain : INT        PROPERTY_SET Gain : INT
          Gain := iOut;                  iOut := Gain;
        END_PROPERTY                   END_PROPERTY

    Формат взят из шаблона «Add Property» среды и проверен компилятором c4-cli. Аксессор
    становится методом `METHOD Gain : INT … END_METHOD` на тех же строках файла (прочие
    строки — пустые), так что номера строк находок остаются строками исходного файла, а
    имя свойства внутри аксессора — объявленным, как результат метода."""
    lines = text.split("\n")
    masked = _blank_comments(text).split("\n")
    out = [""] * len(lines)
    for i, ln in enumerate(masked):
        m = _PROP_HEAD.match(ln)
        if not m or m.group(1).upper() != part:
            continue
        sig = _PROP_SIG.search(m.group(2))
        if not sig:
            raise ValueError(f"не разобран заголовок PROPERTY_{part}")
        out[i] = f"METHOD {sig.group(1)} : {sig.group(2)}"
        for j in range(i + 1, len(lines)):
            if _PROP_END.match(masked[j]):
                out[j] = "END_METHOD"
                break
            out[j] = lines[j]
        return "\n".join(out)
    raise ValueError(f"нет PROPERTY_{part}")


class Pou:
    """POU из файла: имя, вид, язык, объявление и тело с номерами строк файла."""

    def __init__(self, path, rel, kind, lang, parent=None, prop_part=None):
        self.path, self.rel, self.kind, self.lang, self.parent = path, rel, kind, lang, parent
        self.prop_part = prop_part     # "GET" / "SET" — аксессор свойства `Имя.prop.st`
        self.name = ""
        self.decl = ""
        self.body = ""             # тело, строка N которого — строка N файла
        self.unparsed = []         # для LD: [(строка, что)]
        self.edges = 0

    def load(self):
        with open(self.path, encoding="utf-8-sig") as fh:
            text = fh.read().replace("\r\n", "\n")
        if self.prop_part:
            text = property_part(text, self.prop_part)
        if self.lang == "ld":
            self._load_ld(text)
        else:
            decl, first, body = split_st(text)
            self.decl = decl
            self.body = "\n" * first + body
        kind, name, _rt, _sec = export_file.parse_declarations(self.decl)
        stem = os.path.basename(self.path).split(".")[0]
        self.name = name or stem
        if self.prop_part:
            # так аксессоры зовёт и сам CODESYS 4: `Gain__get`, `Gain__set`
            self.name = f"{self.name}__{self.prop_part.lower()}"
        if self.kind is None:
            self.kind = kind
        return self

    def _load_ld(self, text):
        m = _LD_BEGIN.search(text)
        if not m:
            raise ValueError("нет __BEGIN_IMPLEMENTATION")
        if m.group(1).upper() != "LD":
            raise ValueError(f"реализация на {m.group(1)}, ожидался LD")
        self.decl = text[:m.start()].rstrip()
        e = _LD_END.search(text, m.end())
        js = text[m.end():e.start() if e else len(text)]
        first_line = text.count("\n", 0, m.end()) + 1
        data = json_with_lines(js.lstrip("\n"), first_line + (len(js) - len(js.lstrip("\n"))))
        tr = LadderToST()
        tr.model(data)
        self.unparsed, self.edges = tr.unparsed, tr.edges
        self.body = place(tr.out, first=first_line)


# ====================== проект ======================

class Project:
    def __init__(self, path):
        self.path = path.rstrip("/\\")
        self.is_library = self.path.endswith(LIBRARY_SUFFIX)
        name = os.path.basename(self.path)
        self.name = os.path.splitext(name)[0] if name.endswith(PROJECT_SUFFIXES) else name
        self.info = {}
        self.device = {}              # {name, type, id, version, children: [...]}
        self.tasks = []               # [{name, calls, priority, type, interval_us, watchdog}]
        self.pous = []                # [Pou] верхнего уровня
        self.subs = []                # [Pou] методы и действия, привязанные к своим POU
        self.types = {}               # имя типа → [имена значений перечисления]
        self.structs = {}             # имя структуры → [(поле, тип)]
        self.gvls = []                # [{name, namespace, qualified, vars: [(имя, адрес, тип, init, комм, const)]}]
        self.interfaces = {}          # имя интерфейса → [имена методов]
        self.libraries = []
        self.unsupported = []         # [{path, key, args}]

    def note(self, path, key, **args):
        self.unsupported.append({"path": path, "key": key, "args": args})

    def rel(self, path):
        return os.path.relpath(path, self.path).replace(os.sep, "/")

    @property
    def file_of(self):
        return {p.name: p.rel for p in self.pous}


def _load_json(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _device_node(node):
    ident = node.get("identification") or {}
    return {"name": node.get("deviceName") or "", "type": ident.get("type"),
            "id": ident.get("id") or "", "version": ident.get("version") or "",
            "children": [_device_node(c) for c in node.get("children") or []
                         if isinstance(c, dict)]}


def _tasks(cfg):
    out = []
    for grp in cfg.get("taskGroups") or []:
        for name, t in (grp.get("tasks") or {}).items():
            if not isinstance(t, dict):
                continue
            out.append({"name": name, "calls": [str(c) for c in t.get("calls") or []],
                        "priority": t.get("priority"), "type": t.get("type"),
                        "interval_us": t.get("interval"),
                        "watchdog": bool(t.get("watchdogEnable"))})
    return out


_ENUM_BODY = re.compile(r"\(\s*(.*?)\)\s*(?:[A-Za-z_]\w*\s*)?(?::=[^;]*)?;", re.S)


def _read_type(path):
    """`.struct` / `.union` / `.enum` / `.alias`: имя типа, значения перечисления, поля.
    Alias (`TYPE T_Percent : REAL; END_TYPE`) даёт только имя типа."""
    with open(path, encoding="utf-8-sig") as fh:
        text = _blank_comments(fh.read())
    m = re.search(r"\bTYPE\s+([A-Za-z_]\w*)", text, re.I)
    name = m.group(1) if m else os.path.basename(path).split(".")[0]
    values, fields = [], None
    em = _ENUM_BODY.search(text[m.end():] if m else text)
    if path.lower().endswith(".enum") and em:
        values = [v.split(":=")[0].strip() for v in em.group(1).split(",") if v.strip()]
    # UNION … END_UNION объявляет поля так же, как STRUCT (формат — шаблон «Add DUT» среды,
    # проверен c4-cli); для правил разница между ними не важна
    sm = re.search(r"\b(?:STRUCT|UNION)\b(.*?)\bEND_(?:STRUCT|UNION)\b", text, re.I | re.S)
    if sm:
        fields = [(d.group(1).strip(), d.group(3).strip())
                  for d in export_file._DECL_LINE.finditer(sm.group(1))]
        fields = [(n.strip(), typ) for names, typ in fields for n in names.split(",")]
    return name, values, fields


def _read_gvl(path):
    """`.gvl`: `{attribute 'qualified_only'}` / `NAMESPACE X` / VAR_GLOBAL … / END_NAMESPACE.
    Формат — по образцу владельца, проверен компилятором c4-cli (без NAMESPACE не собирается)."""
    with open(path, encoding="utf-8-sig") as fh:
        raw = fh.read()
    text = _blank_comments(raw)
    ns = re.search(r"\bNAMESPACE\s+([A-Za-z_]\w*)", text, re.I)
    if not re.search(r"\bVAR_GLOBAL\b", text, re.I):
        raise ValueError("нет VAR_GLOBAL")
    _k, _n, _rt, sections = export_file.parse_declarations(raw)
    rows = [r for rows in sections.values() for r in rows]
    return {"name": ns.group(1) if ns else os.path.basename(path).split(".")[0],
            "namespace": ns.group(1) if ns else None,
            "qualified": bool(re.search(r"\{\s*attribute\s+'qualified_only'\s*\}", raw, re.I)),
            "retained": bool(re.search(r"\bVAR_GLOBAL[^\n;]*\b(?:RETAIN|PERSISTENT)\b", text, re.I)),
            "vars": rows}


def read(path):
    """Папка .fbsdev или .fbslib → Project. Неизвестные файлы — в project.unsupported, не исключение."""
    proj = Project(os.path.abspath(path))
    root = proj.path
    try:
        proj.info = _load_json(os.path.join(root, "ProjectInfo.json"))
    except (OSError, ValueError):
        proj.info = {}
    if not isinstance(proj.info, dict):
        proj.info = {}
    dt = os.path.join(root, "Devices", "DeviceTree.json")
    if not proj.is_library and os.path.isfile(dt):
        try:
            proj.device = _device_node(_load_json(dt))
        except ValueError as e:
            proj.note(proj.rel(dt), "broken", err=str(e))

    if proj.is_library:
        # Source libraries store ST directly at the root and in ordinary subfolders.
        _walk_app(proj, root, parent=None)
    else:
        for entry in sorted(os.listdir(root)):
            folder = os.path.join(root, entry)
            if entry.endswith(APP_SUFFIX) and os.path.isdir(folder):
                _walk_app(proj, folder, parent=None)

    for p in proj.pous + proj.subs:
        try:
            p.load()
        except (OSError, ValueError, UnicodeDecodeError) as e:
            proj.note(p.rel, "broken", err=str(e))
            p.name = ""
            continue
        for ln, what in p.unparsed:
            proj.note(f"{p.rel}:{ln}", "ld", what=what)
    proj.pous = [p for p in proj.pous if p.name]
    proj.subs = [p for p in proj.subs if p.name]
    return proj


def _json_object(proj, full, rel):
    """JSON-объект приложения распознаётся по содержимому, а не по имени файла: в живом
    проекте конфигурация задач лежала в `main.json`, а не в TaskConfiguration.json.
    Конфигурация задач — по `taskGroups`, ссылки на библиотеки — по `references`,
    их lock-файл — по `resolutions`. Остальное — «не поддержано», но имён POU такой файл
    не объявляет, поэтому проверку необъявленных переменных он не выключает."""
    try:
        data = _load_json(full)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        proj.note(rel, "json-broken", err=str(e))
        return
    if not isinstance(data, dict):
        proj.note(rel, "json")
    elif "taskGroups" in data and not proj.is_library:
        proj.tasks += _tasks(data)
    elif isinstance(data.get("references"), dict):
        proj.libraries += list(data["references"].keys())
    elif "resolutions" in data:
        pass                                      # lock библиотек: служебное
    else:
        proj.note(rel, "json")


def _walk_app(proj, folder, parent, itf=None):
    for entry in sorted(os.listdir(folder)):
        full = os.path.join(folder, entry)
        low = entry.lower()
        if low in _SERVICE_DIRS or (entry.startswith(".") and os.path.isdir(full)):
            continue
        if proj.is_library and folder == proj.path and low == "projectinfo.json":
            continue
        if os.path.isdir(full):
            if entry.endswith(PROJECT_SUFFIXES) or os.path.islink(full):
                proj.note(proj.rel(full), "other")
                continue
            # папка объекта: `Имя.fb.st^/` — его дочерние объекты
            owner, sub_itf = None, None
            if entry.endswith("^"):
                owner = next((p for p in proj.pous if p.path == full[:-1]), None)
                if entry[:-1].lower().endswith(".itf"):
                    sub_itf = next((n for n in proj.interfaces
                                    if n.lower() == entry.split(".")[0].lower()), entry.split(".")[0])
            _walk_app(proj, full, owner or parent, sub_itf)
            continue
        if entry.startswith("."):
            continue
        rel = proj.rel(full)
        if low.endswith(".json"):
            _json_object(proj, full, rel)
            continue
        m = _POU_FILE.match(entry)
        if m:
            proj.pous.append(Pou(full, rel, _KIND[m.group("kind").lower()], m.group("lang").lower()))
            continue
        m = _SUB_FILE.match(entry)
        if m:
            sk = m.group("kind").lower()
            if itf is not None:
                # прототип метода интерфейса: тела нет, нужно только имя
                proj.interfaces.setdefault(itf, []).append(m.group("name"))
                continue
            if sk in ("meth", "act") and parent is not None:
                # метод/действие лежит в папке своего POU `Имя.fb.st^/` (подтверждено образцом
                # владельца и компилятором c4-cli)
                proj.subs.append(Pou(full, rel, "method" if sk == "meth" else "action",
                                     m.group("lang").lower(), parent=parent))
            elif sk == "prop" and parent is not None and m.group("lang").lower() == "st":
                try:
                    with open(full, encoding="utf-8-sig") as fh:
                        parts = property_parts(fh.read())
                except (OSError, UnicodeDecodeError) as e:
                    proj.note(rel, "broken", err=str(e))
                    continue
                if not parts and "ABSTRACT" not in open(full, encoding="utf-8-sig").read().upper():
                    proj.note(rel, "broken", err="нет PROPERTY_GET / PROPERTY_SET")
                for part in sorted(parts):
                    proj.subs.append(Pou(full, rel, "method", "st", parent=parent, prop_part=part))
            else:
                proj.note(rel, "sub")
            continue
        if low.endswith(".prop"):
            # свойство без реализации: прототип в интерфейсе или ABSTRACT в ФБ — тела нет
            if itf is not None:
                proj.interfaces.setdefault(itf, []).append(entry.split(".")[0])
            continue
        if low.endswith(".gvl"):
            try:
                proj.gvls.append(_read_gvl(full))
            except (OSError, UnicodeDecodeError, ValueError) as e:
                proj.note(rel, "broken", err=str(e))
            continue
        if low.endswith(".itf"):
            try:
                with open(full, encoding="utf-8-sig") as fh:
                    im = re.search(r"\bINTERFACE\s+([A-Za-z_]\w*)", _blank_comments(fh.read()), re.I)
            except (OSError, UnicodeDecodeError) as e:
                proj.note(rel, "broken", err=str(e))
                continue
            proj.interfaces.setdefault(im.group(1) if im else entry.split(".")[0], [])
            continue
        m = _TYPE_FILE.match(entry)
        if m:
            try:
                name, values, fields = _read_type(full)
                proj.types[name] = values
                if fields is not None:
                    proj.structs[name] = fields
            except (OSError, UnicodeDecodeError) as e:
                proj.note(rel, "broken", err=str(e))
            continue
        proj.note(rel, "other")


# ====================== поиск проектов ======================

def is_project(path):
    p = path.rstrip("/\\")
    return p.endswith(PROJECT_SUFFIXES) and os.path.isdir(p)


def is_workspace(path):
    return path.endswith(WORKSPACE_SUFFIX) and os.path.isfile(path)


class WorkspaceError(ValueError):
    """The named workspace cannot be checked in full."""


def workspace_projects(path):
    """Validate all explicit workspace members before reporting any as checked."""
    base = os.path.dirname(os.path.abspath(path))
    try:
        data = _load_json(path)
    except (OSError, ValueError) as exc:
        raise WorkspaceError(f"{path}: cannot read workspace: {exc}") from exc
    entries = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise WorkspaceError(f"{path}: expected a nonempty projects list")
    projects, missing = {}, []
    for entry in entries:
        if not isinstance(entry, str) or not entry.strip():
            missing.append(repr(entry))
            continue
        full = os.path.normpath(os.path.join(base, entry.replace("\\", "/")))
        if is_project(full):
            projects.setdefault(os.path.realpath(full), full)
        else:
            missing.append(entry)
    if missing:
        raise WorkspaceError(f"{path}: workspace not analyzed, missing or unsupported projects: "
                             + ", ".join(missing))
    return list(projects.values())


def find_projects(path):
    """Папка .fbsdev или .fbslib, файл .fbsws или каталог (поиск проектов рекурсивно) → [папки проектов]."""
    if is_project(path):
        return [path.rstrip("/\\")]
    if is_workspace(path):
        return workspace_projects(path)
    out = []
    if os.path.isdir(path):
        for dirpath, dirnames, _files in os.walk(path):
            keep = []
            for d in sorted(dirnames):
                if d.startswith(".") or d.endswith(".fbsws.user") or d == "node_modules":
                    continue
                if d.endswith(PROJECT_SUFFIXES):
                    out.append(os.path.join(dirpath, d))
                else:
                    keep.append(d)
            dirnames[:] = keep                    # внутрь проектов не спускаемся
    return out


def inside_project(path):
    """Файл лежит внутри папки проекта CODESYS 4 (XML кэша устройств и т. п.)?"""
    parts = os.path.abspath(path).replace("\\", "/").split("/")
    return any(p.endswith(PROJECT_SUFFIXES) for p in parts[:-1])


# ====================== проект → форма PLCopenXML ======================

def _interval_iso(us):
    try:
        return f"PT{float(us) / 1e6:g}S"
    except (TypeError, ValueError):
        return ""


def to_plcopen(proj):
    """Дерево в форме PLCopenXML: POU, задачи (с watchdog) и идентификация контроллера."""
    codes, by_rel = [], {}
    for p in proj.pous:
        c = export_file.Code(p.name, p.rel, None, [p.decl or f"{_KW[p.kind]} {p.name}"])
        c.kind = p.kind
        c.decl_name = p.name
        c.body = p.body
        codes.append(c)
        by_rel[p.path] = c
    for s in proj.subs:
        owner = next((p for p in proj.pous if s.parent is p), None)
        if owner is None:
            continue
        c = export_file.Code(s.name, s.rel, owner.rel, [s.decl or s.name])
        c.kind = s.kind
        c.decl_name = s.name
        c.body = s.body
        codes.append(c)
    for g in proj.gvls:
        c = export_file.Code(g["name"], None, None, ["VAR_GLOBAL\nEND_VAR"])
        c.kind = "globals"
        c.sections = {"globalVars": g["vars"]}
        codes.append(c)
    root = export_file.to_plcopen(export_file.Export([], [], codes), proj.name)
    dts = root.find(f"{{{export_file.NS}}}types/{{{export_file.NS}}}dataTypes")
    for sname, fields in proj.structs.items():
        dt = export_file._el(dts, "dataType", name=sname)
        bt = export_file._el(dt, "baseType")
        st = export_file._el(bt, "struct")
        for fname, ftype in fields:
            v = export_file._el(st, "variable", name=fname)
            export_file._type_el(v, ftype)
    fh = root.find(f"{{{export_file.NS}}}fileHeader")
    fh.set("productName", "CODESYS 4")
    fh.set("productVersion", str(proj.info.get("version") or ""))

    confs = root.find(f"{{{export_file.NS}}}instances/{{{export_file.NS}}}configurations")
    conf = export_file._el(confs, "configuration", name="Device")
    if proj.device:
        ad = export_file._el(conf, "addData")
        data = export_file._el(ad, "data", name="device")
        data.set("handleUnknown", "implementation")
        di = ET.SubElement(data, "DeviceIdentification")
        ET.SubElement(di, "Type").text = str(proj.device.get("type") or "")
        ET.SubElement(di, "Id").text = proj.device.get("id") or ""
        ET.SubElement(di, "Version").text = proj.device.get("version") or ""
    res = export_file._el(conf, "resource", name="Application")
    for t in proj.tasks:
        te = export_file._el(res, "task", name=t["name"], interval=_interval_iso(t["interval_us"]),
                             priority=t["priority"] if t["priority"] is not None else "")
        for call in t["calls"]:
            export_file._el(te, "pouInstance", name=call, typeName="")
        ad = export_file._el(te, "addData")
        data = export_file._el(ad, "data", name="tasksettings")
        data.set("handleUnknown", "implementation")
        ts = ET.SubElement(data, "TaskSettings", KindOfTask=str(t["type"] or ""))
        ET.SubElement(ts, "Watchdog", Enabled="true" if t["watchdog"] else "false")
    return root
