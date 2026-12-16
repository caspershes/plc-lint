#!/usr/bin/env python3
"""
PLC Lint как MCP-сервер: нейросеть-ассистент (Claude, ChatGPT, Cursor, агент рядом с
MCP-сервером CODESYS) сама проверяет код ПЛК, который она написала или поменяла.

Зачем. Ассистент пишет Structured Text уверенно и с теми же ошибками, что и человек:
таймер объявлен и не вызван, деление на ноль, индекс за границей массива. Компилятор это
пропускает, а ассистент о своей ошибке не узнает, пока ему не покажут находку. Здесь он
показывает её себе сам: вызывает lint_st на только что написанном куске или lint_file на
экспорте проекта и правит код по ответу, где у каждой находки правило, место и шаги
исправления.

Что внутри. Тот же движок, что у сайта и у локальной версии (cli.py): находки совпадают.
Только стандартная библиотека Python 3.9+, ни одного сетевого вызова: код проекта не
покидает машину (проверяется тестом tests/mcp_server.py под подменённым socket).

Протокол: Model Context Protocol поверх stdio, JSON-RPC 2.0, одно сообщение на строку.
Сверено с текстом спецификации на modelcontextprotocol.io (30.11.2026):
  * редакция 2026-07-28 без рукопожатия: версия в _meta каждого запроса, обязателен
    server/discover, у каждого результата resultType, у списков ttlMs и cacheScope;
  * прежние редакции 2025-11-25 … 2024-11-05 с initialize: на них пока работает
    большинство клиентов. Сервер «двухэпоховый» (dual-era, это разрешено спецификацией):
    отвечает обоим, эпоху определяет по самому запросу.

Инструменты:
    lint_file     путь к PLCopen XML, CODESYS .export или папке проекта CODESYS 4 → находки (JSON)
    lint_st       кусок ST-кода → находки; код оборачивается во временный PLCopen XML
    list_rules    все правила: идентификатор, важность, название
    explain_rule  что проверяет правило, как исправить, ссылка на страницу правила

Подключение (Claude Desktop / Claude Code / Cursor) — в README, раздел
«Use with AI assistants (MCP)».

Язык находок: аргумент lang у инструмента, иначе переменная окружения PLC_LINT_LANG
(ru/en), иначе английский.
"""
from dataclasses import replace
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import engine  # noqa: E402
import c4_project  # noqa: E402
import export_file  # noqa: E402
import i18n  # noqa: E402

SERVER_NAME = "plc-lint"
SERVER_VERSION = "1.13.0"
MODERN_VERSIONS = ("2026-07-28",)
LEGACY_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
SUPPORTED_VERSIONS = MODERN_VERSIONS + LEGACY_VERSIONS
META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_SERVER = "io.modelcontextprotocol/serverInfo"
ERR_UNSUPPORTED_VERSION = -32022       # UnsupportedProtocolVersionError, редакция 2026-07-28
ERR_PARSE, ERR_REQUEST, ERR_METHOD, ERR_PARAMS, ERR_INTERNAL = -32700, -32600, -32601, -32602, -32603

SITES = {"ru": "https://plc-linter.ru", "en": "https://plc-linter.com"}
PROFILES = ("plcopen-naming", "heating")
MAX_FILE = 64 * 1024 * 1024

# Правила уровня проекта: на вырезанном куске кода они говорят о куске, а не о проекте
# («нет функций неявного контроля» сработает на любом фрагменте). Для lint_st их не
# показываем и честно перечисляем в ответе как пропущенные.
SNIPPET_SKIP = ("missing-implicit-checks", "implicit-check-disabled", "watchdog-disabled",
                "modbus-address-duplicate", "dead-pou")

INSTRUCTIONS = (
    "PLC Lint is a static analyzer for IEC 61131-3 PLC code (CODESYS and compatible tools). "
    "After writing or changing Structured Text, call lint_st with the code and fix every "
    "high-severity finding before showing the code to the user. For a whole project, call "
    "lint_file with the path to a PLCopen XML export, a CODESYS .export file or a CODESYS 4 "
    "project folder (.fbsdev or .fbslib). Use "
    "explain_rule when a finding is unclear. The server works offline: code never leaves "
    "the machine. Rules are line-by-line for Structured Text; for LD/FBD/SFC/CFC only "
    "name-usage checks apply, see 'coverage' in the result.")


def _lang(args):
    lg = (args or {}).get("lang") or os.environ.get("PLC_LINT_LANG", "en")
    return lg if lg in ("ru", "en") else "en"


def rule_url(rule, lang):
    return f"{SITES.get(lang, SITES['en'])}/rules/{rule}"


def _fix(lang, rule):
    v = i18n.rule_fix(lang).get(rule) or i18n.rule_help(lang).get(rule) or []
    return [v] if isinstance(v, str) else list(v)


def _profiles(args):
    p = (args or {}).get("profiles") or []
    if isinstance(p, str):
        p = [p]
    bad = [x for x in p if x not in PROFILES]
    if bad:
        raise ToolError(f"unknown profile: {', '.join(map(str, bad))}; known: {', '.join(PROFILES)}")
    return list(p)


class ToolError(Exception):
    """Ошибка, которую модель может исправить сама: сообщается в результате с isError."""


# ---------------------------------------------------------------- отчёт → JSON
def report_json(report, lang, skipped=()):
    if skipped:
        report = replace(report, findings=[f for f in report.findings if f.rule not in skipped])
    # Как в cli.py --json: строк исходника в ответе нет, только место. Модель видит свой
    # код и так, а лишний текст в ответе съедает её контекст.
    return {
        "project": report.name,
        "score": engine.quality_score(report),
        "pou_count": report.pou_count,
        "summary": report.summary,
        "coverage": report.coverage,
        "findings": [dict({"rule": f.rule, "severity": f.severity, "title": f.title,
                           "pou": f.pou, "line": f.line, "detail": f.detail,
                           "fix": _fix(lang, f.rule), "url": rule_url(f.rule, lang)},
                          # проект CODESYS 4: исходный файл в проекте, line — строка в нём
                          **({"source": f.file} if getattr(f, "file", "") else {}))
                     for f in report.findings],
    }


# ---------------------------------------------------------------- lint_file
def _file_result(report, lang, path):
    result = report_json(report, lang)
    result["file"] = path
    if report.notes:
        result["notes"] = report.notes
    # Ссылка только в метаданных проверки файла. Никаких запросов или данных проекта.
    result["optional_review"] = {
        "label": "Разовый платный разбор инженером" if lang == "ru" else "One-time paid engineering review",
        "url": SITES[lang] + "/second-opinion?utm_source=mcp",
    }
    return result


def lint_file(args):
    path = (args or {}).get("path")
    if not isinstance(path, str) or not path.strip():
        raise ToolError("argument 'path' is required: a PLCopen XML (.xml) or CODESYS .export "
                        "file, or a CODESYS 4 project folder (.fbsdev or .fbslib)")
    lang, profiles = _lang(args), _profiles(args)
    path = os.path.abspath(os.path.expanduser(path.strip())).rstrip("/\\")
    # проект CODESYS 4: папка .fbsdev, рабочая область .fbsws или каталог с одним проектом
    if c4_project.is_project(path) or c4_project.is_workspace(path) or os.path.isdir(path):
        try:
            projects = c4_project.find_projects(path)
        except c4_project.WorkspaceError as exc:
            raise ToolError(str(exc)) from exc
        if not projects:
            raise ToolError(f"{path}: no CODESYS 4 project found; pass a .fbsdev or .fbslib "
                            "folder, a .fbsws workspace, or one .xml / .export file")
        if len(projects) > 1 and not c4_project.is_workspace(path):
            raise ToolError(f"{path} holds {len(projects)} CODESYS 4 projects; pass one of them: "
                            + ", ".join(projects[:10]))
        results = []
        for project in projects:
            try:
                report = engine.analyze_c4(project, profiles=profiles, lang=lang)
            except engine.NoProgramError:
                raise ToolError(f"{project}: not a single program (POU) was read from the project. "
                                "Analysis incomplete. Do not report it as clean.")
            results.append(_file_result(report, lang, project))
        if len(results) == 1:
            return results[0]
        return {"workspace": path, "projects": results,
                "summary": {k: sum(r["summary"][k] for r in results)
                            for k in ("high", "medium", "low")}}
    if not os.path.isfile(path):
        raise ToolError(f"file not found: {path}")
    if os.path.getsize(path) > MAX_FILE:
        raise ToolError(f"file is larger than {MAX_FILE // (1024 * 1024)} MB: {path}")
    with open(path, "rb") as fh:
        data = fh.read()
    try:
        # формат по содержимому, а не по расширению: .export сохраняют и как .xml
        if export_file.looks_like_export(data[:400]):
            report = engine.analyze_export(path, profiles=profiles, lang=lang)
        else:
            report = engine.analyze(data, profiles=profiles, lang=lang)
            report.name = os.path.splitext(os.path.basename(path))[0]
    except engine.NoProgramError:
        raise ToolError("the file opened, but not a single program (POU) was read from it: there is "
                        "no score and nothing was checked. Do not report the project as clean.")
    except engine.NotPlcOpenError as e:
        raise ToolError(f"not a PLCopen XML export: {e}")
    except ET.ParseError as e:
        raise ToolError(f"broken XML: {e}")
    return _file_result(report, lang, path)


# ---------------------------------------------------------------- lint_st
_POU_RE = re.compile(r"\b(PROGRAM|FUNCTION_BLOCK|FUNCTION)\s+([A-Za-z_]\w*).*?\bEND_\1\b",
                     re.S | re.I)
_GVL_RE = re.compile(r"\bVAR_GLOBAL\b.*?\bEND_VAR\b", re.S | re.I)
_VAR_RE = re.compile(r"\bVAR(?:_INPUT|_OUTPUT|_IN_OUT|_TEMP|_STAT|_EXTERNAL)?\b.*?\bEND_VAR\b",
                     re.S | re.I)
_TYPE_RE = re.compile(r"\bTYPE\b.*?\bEND_TYPE\b", re.S | re.I)
_END_VAR = re.compile(r"\bEND_VAR\b", re.I)


_STMT_BETWEEN_VARS = re.compile(r"\bEND_VAR\b((?:(?!\bVAR\w*\b).)*?;(?:(?!\bVAR\w*\b).)*?)\bVAR(?:_\w+)?\b",
                                re.S | re.I)


def _var_in_body(code):
    """`VAR … END_VAR` посреди кода (оператор перед ним): так объявляют в C и Python, в ST
    все объявления идут до первого оператора — CODESYS такой POU не компилирует.
    → [(номер строки VAR в фрагменте, строка)]."""
    text = engine.blank_comments(code, strings=True)
    out = []
    for m in _STMT_BETWEEN_VARS.finditer(text):
        if re.search(r":=|\w\s*\(", m.group(1)):
            ln = text.count("\n", 0, m.end(1)) + 1
            out.append((ln, code.split("\n")[ln - 1].strip()))
    return out


def _split_pou(text, kind):
    """Текст POU от заголовка до END_<kind> → (объявления, тело)."""
    mask = engine.blank_comments(text, strings=True)
    closing = re.search(r"\bEND_" + re.escape(kind) + r"\b", mask, re.I)
    end = closing.start() if closing else len(text)
    inner = text[:end]
    last = None
    for last in _END_VAR.finditer(mask[:end]):
        pass
    if last is not None:
        return inner[:last.end()], inner[last.end():].lstrip("\n")
    head, _, body = inner.partition("\n")
    return head, body


def st_to_plcopen(code):
    """Кусок ST → PLCopen XML (bytes). Понимает:
      * целые POU: PROGRAM / FUNCTION_BLOCK / FUNCTION … END_*, сколько угодно подряд;
      * списки глобалов VAR_GLOBAL … END_VAR;
      * голое тело с VAR-блоками или без: оно становится PROGRAM PLC_PRG.
    Сборка идёт через export_file.to_plcopen — тот же путь, что у CODESYS .export, чтобы
    не заводить второй разбор объявлений."""
    # Ищем границы в маске, а в XML передаём исходный текст с литералами.
    def extract_blocks(pattern, source):
        mask = engine.blank_comments(source, strings=True)
        blocks, parts = [], []
        pos = 0
        for match in pattern.finditer(mask):
            parts.append(source[pos:match.start()])
            blocks.append((match, source[match.start():match.end()]))
            pos = match.end()
        parts.append(source[pos:])
        return blocks, "\n".join(parts)

    codes = []
    pous, rest = extract_blocks(_POU_RE, code)
    for m, original in pous:
        decl, body = _split_pou(original, m.group(1))
        codes.append(export_file.Code(m.group(2), None, None, [decl, body]))
    _, rest = extract_blocks(_TYPE_RE, rest)
    globals_, rest = extract_blocks(_GVL_RE, rest)
    for i, (_, original) in enumerate(globals_):
        codes.append(export_file.Code(f"GVL{i or ''}", None, None, [original]))
    if engine.strip_comments(rest).strip():
        blocks, body = extract_blocks(_VAR_RE, rest)
        var_blocks = [original for _, original in blocks]
        body = body.strip("\n")
        decl = "PROGRAM PLC_PRG\n" + "\n".join(var_blocks)
        codes.append(export_file.Code("PLC_PRG", None, None, [decl, body]))
    if not any(c.kind in ("program", "functionBlock", "function") for c in codes):
        raise ToolError("no Structured Text found: pass POU code (PROGRAM / FUNCTION_BLOCK / "
                        "FUNCTION … END_*) or a program body")
    root = export_file.to_plcopen(export_file.Export([], [], codes), "snippet")
    return ET.tostring(root, encoding="utf-8")


def _snippet_undeclared(code, xml, lang):
    """Имена, не объявленные во фрагменте. Только для целых POU (есть заголовок PROGRAM /
    FUNCTION_BLOCK / FUNCTION): голое тело может опираться на объявления вне фрагмента.
    Уровень medium, а не high: имя может быть глобальной переменной проекта, которую во
    фрагмент не передали; вызовы `X(` не проверяются — это может быть библиотека."""
    text = engine.blank_comments(code, strings=True)
    if not _POU_RE.search(text):
        return []
    root = ET.fromstring(xml)
    pous, _ = engine.extract(root)
    known = {n.lower() for n in pous} | {n.lower() for n in engine.globals_of(root)}
    for t in re.finditer(r"\bTYPE\s+([A-Za-z_]\w*)(.*?)\bEND_TYPE\b", text, re.S | re.I):
        known.add(t.group(1).lower())
        em = re.search(r"\(([^()]*)\)", t.group(2))
        if em and not re.search(r"\bSTRUCT\b|\bUNION\b", t.group(2), re.I):
            known.update(v.split(":=")[0].strip().lower() for v in em.group(1).split(",") if v.strip())
    # строку с чужим синтаксисом (`# комментарий`) разбирать на имена бессмысленно
    foreign = {(nm, ln) for nm, ln, *_ in engine.heur_foreign_syntax(pous)}
    out = []
    for nm, ln, var, src in engine.heur_undeclared_var(pous, known, skip_calls=True):
        if (nm, ln) in foreign:
            continue
        out.append(engine.Finding(
            rule="undeclared-variable", severity="medium",
            title=i18n.rule_title(lang, "undeclared-variable"), pou=nm, line=ln, code=src,
            detail=i18n.detail(lang, "undeclared-variable.snippet", var=var, pou=nm)))
    return out


def lint_st(args):
    code = (args or {}).get("code")
    if not isinstance(code, str) or not code.strip():
        raise ToolError("argument 'code' is required: Structured Text source")
    lang, profiles = _lang(args), _profiles(args)
    code = code.replace("\r\n", "\n")
    xml = st_to_plcopen(code)
    report = engine.analyze(xml, profiles=profiles, lang=lang)
    report.name = "snippet"
    report.findings.extend(_snippet_undeclared(code, xml, lang))
    for ln, src in _var_in_body(code):
        report.findings.append(engine.Finding(
            rule="foreign-syntax", severity=engine.RULES["foreign-syntax"][0],
            title=i18n.rule_title(lang, "foreign-syntax"), pou="snippet", line=ln, code=src,
            detail=i18n.detail(lang, "foreign-syntax", what="VAR … END_VAR",
                               fix="VAR … END_VAR" if lang == "en" else "все VAR … END_VAR до первого оператора")))
    out = report_json(report, lang, skipped=SNIPPET_SKIP)
    out["skipped_rules"] = list(SNIPPET_SKIP)
    out["note"] = ("Line numbers count from the first line of each POU body (after the last "
                   "END_VAR). Project-level rules are skipped on a snippet; run lint_file on "
                   "the exported project for them.")
    return out


# ---------------------------------------------------------------- справка по правилам
def list_rules(args):
    lang = _lang(args)
    return {"total": len(engine.RULES), "rules": [
        {"id": r, "severity": sev, "title": i18n.rule_title(lang, r), "url": rule_url(r, lang)}
        for r, (sev, _t) in engine.RULES.items()]}


def explain_rule(args):
    rule = (args or {}).get("rule")
    lang = _lang(args)
    if rule not in engine.RULES:
        near = [r for r in engine.RULES if rule and (rule in r or r in str(rule))]
        raise ToolError(f"unknown rule: {rule!r}. " + (f"Did you mean: {', '.join(near)}? " if near else "")
                        + "Call list_rules for all ids.")
    return {"id": rule, "severity": engine.RULES[rule][0],
            "title": i18n.rule_title(lang, rule),
            "checks": i18n.rule_help(lang).get(rule, ""),
            "fix": _fix(lang, rule),
            "url": rule_url(rule, lang)}


_LANG_PROP = {"type": "string", "enum": ["en", "ru"],
              "description": "Language of finding texts (default: en, or PLC_LINT_LANG)."}
_PROF_PROP = {"type": "array", "items": {"type": "string", "enum": list(PROFILES)},
              "description": "Optional rule profiles: heating (boiler and heating plants), "
                             "plcopen-naming (PLCopen variable prefixes)."}

TOOLS = [
    {"name": "lint_file",
     "title": "Lint a PLC project export",
     "description": "Statically analyze a PLC project: a PLCopen XML file (.xml), a CODESYS "
                    ".export file, or a CODESYS 4 device (.fbsdev), source library (.fbslib) "
                    "or workspace (.fbsws). Multiple members return projects[] plus a total summary. For a "
                    "CODESYS 4 project each finding has 'source', the file inside the project, "
                    "and 'line' is the line in that file. Returns findings as JSON: rule id, severity, "
                    "POU, line, details, fix steps and a link to the rule page. Runs locally.",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string", "description": "Path to the .xml or .export file, or to a "
                                                   "CODESYS 4 .fbsdev or .fbslib folder / .fbsws workspace."},
         "lang": _LANG_PROP, "profiles": _PROF_PROP},
         "required": ["path"], "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "lint_st",
     "title": "Lint Structured Text code",
     "description": "Statically analyze IEC 61131-3 Structured Text: whole POUs (PROGRAM, "
                    "FUNCTION_BLOCK, FUNCTION, VAR_GLOBAL) or a bare program body. Call it on code "
                    "you just wrote or changed, and fix high-severity findings. Catches uncalled "
                    "timers, division by zero, array index out of bounds, self-assignment, dead "
                    "branches and more. Runs locally.",
     "inputSchema": {"type": "object", "properties": {
         "code": {"type": "string", "description": "Structured Text source."},
         "lang": _LANG_PROP, "profiles": _PROF_PROP},
         "required": ["code"], "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "list_rules",
     "title": "List PLC Lint rules",
     "description": "All rules of the linter: id, severity, title and a link to the rule page.",
     "inputSchema": {"type": "object", "properties": {"lang": _LANG_PROP},
                     "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "explain_rule",
     "title": "Explain a PLC Lint rule",
     "description": "What a rule checks, how to fix the code, and a link to the rule page with a "
                    "bad / fixed example.",
     "inputSchema": {"type": "object", "properties": {
         "rule": {"type": "string", "description": "Rule id, e.g. uncalled-timer."},
         "lang": _LANG_PROP},
         "required": ["rule"], "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
]
HANDLERS = {"lint_file": lint_file, "lint_st": lint_st, "list_rules": list_rules,
            "explain_rule": explain_rule}


# ---------------------------------------------------------------- протокол
class RpcError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def _server_info():
    return {"name": SERVER_NAME, "title": "PLC Lint", "version": SERVER_VERSION}


def _capabilities():
    return {"tools": {"listChanged": False}}


def handle(msg):
    """Одно входящее сообщение → ответ (dict) или None для уведомлений."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _error(msg.get("id") if isinstance(msg, dict) else None, ERR_REQUEST, "Invalid Request")
    mid, method = msg.get("id"), msg["method"]
    if "id" not in msg:
        return None                   # уведомления: initialized, cancelled — ответа не бывает
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    version = meta.get(META_VERSION)
    modern = version is not None
    try:
        if modern and version not in SUPPORTED_VERSIONS:
            raise RpcError(ERR_UNSUPPORTED_VERSION, "Unsupported protocol version",
                           {"supported": list(SUPPORTED_VERSIONS), "requested": version})
        result = _dispatch(method, params, modern)
    except RpcError as e:
        return _error(mid, e.code, e.message, e.data)
    except Exception as e:  # noqa: BLE001 — сервер не падает от одного запроса
        print(f"plc-lint mcp: {method}: {e!r}", file=sys.stderr)
        return _error(mid, ERR_INTERNAL, f"Internal error: {e}")
    if modern:
        result.setdefault("resultType", "complete")
        result.setdefault("_meta", {})[META_SERVER] = _server_info()
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _dispatch(method, params, modern):
    if method == "initialize":            # прежние редакции: рукопожатие
        asked = params.get("protocolVersion")
        return {"protocolVersion": asked if asked in LEGACY_VERSIONS else LEGACY_VERSIONS[0],
                "capabilities": _capabilities(), "serverInfo": _server_info(),
                "instructions": INSTRUCTIONS}
    if method == "server/discover":
        return {"supportedVersions": list(SUPPORTED_VERSIONS), "capabilities": _capabilities(),
                "instructions": INSTRUCTIONS, "ttlMs": 3600000, "cacheScope": "public"}
    if method == "ping":                  # есть в прежних редакциях, в 2026-07-28 убран
        return {}
    if method == "tools/list":
        res = {"tools": TOOLS}
        if modern:
            res.update(ttlMs=3600000, cacheScope="public")
        return res
    if method == "tools/call":
        name = params.get("name")
        if name not in HANDLERS:
            raise RpcError(ERR_PARAMS, f"Unknown tool: {name}")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            raise RpcError(ERR_PARAMS, "arguments must be an object")
        try:
            data = HANDLERS[name](args)
        except ToolError as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "structuredContent": data, "isError": False}
    raise RpcError(ERR_METHOD, f"Method not found: {method}")


def _error(mid, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": mid, "error": err}


def serve(stdin=None, stdout=None):
    """Цикл stdio: строка JSON на входе → строка JSON на выходе. Выход по EOF."""
    stdin = stdin or sys.stdin.buffer
    out = stdout or sys.stdout.buffer
    # В stdout разрешены только сообщения протокола. Всё, что движок или кто-то ещё
    # захочет напечатать, уходит в stderr, иначе клиент получит битую строку.
    sys.stdout = sys.stderr
    for raw in stdin:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp = _error(None, ERR_PARSE, "Parse error")
        else:
            resp = (_error(None, ERR_REQUEST, "Batches are not supported")
                    if isinstance(msg, list) else handle(msg))
        if resp is not None:
            out.write(json.dumps(resp, ensure_ascii=False).encode("utf-8") + b"\n")
            out.flush()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print("PLC Lint MCP server (stdio). Run it from an MCP client, for example:\n"
              '  claude mcp add plc-lint -- python3 /path/to/mcp_server.py\n'
              "Tools: lint_file, lint_st, list_rules, explain_rule. Works offline.")
        return 0
    if argv and argv[0] == "--version":
        print(f"PLC Lint MCP server {SERVER_VERSION}; protocol {', '.join(SUPPORTED_VERSIONS)}")
        return 0
    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
