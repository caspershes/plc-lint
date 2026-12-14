#!/usr/bin/env python3
"""
MCP-сервер PLC Lint: обмен JSON-RPC по stdio на фикстурах, без сети.

Что проверяется:
  1. весь обмен идёт в отдельном процессе под запретом сети (socket подменён на
     взрывающийся до импорта сервера) — обещание «код не покидает машину»
  2. прежние редакции протокола: initialize → initialized → tools/list → tools/call
  3. редакция 2026-07-28: server/discover, _meta с версией, resultType, ttlMs/cacheScope,
     чужая версия → UnsupportedProtocolVersionError (-32022) со списком поддерживаемых
  4. lint_file: находки те же, что у движка (PLCopen XML и CODESYS .export)
  5. lint_st: голое тело, целые POU и VAR_GLOBAL; плохой код ловится, исправленный нет;
     правила уровня проекта на фрагменте не показываются
  6. list_rules / explain_rule: все правила, ссылка на страницу правила на своём домене
  7. ошибки: неизвестный инструмент и метод, битый JSON, ошибки инструмента с isError
  8. stdout — только сообщения протокола: каждая строка — один JSON
  9. в копии открытого репозитория (только файлы из tools/sync_showcase.sh) сервер
     работает: закрытых модулей ему не нужно

Запуск: .venv/bin/python tests/mcp_server.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)


def _fixture(name):
    # в открытом репозитории фикстуры лежат в examples/
    return next(p for p in (os.path.join(HERE, "fixtures", name), os.path.join(ROOT, "examples", name))
                if os.path.exists(p))


XML = _fixture("synthetic_bugs.xml")
EXPORT = _fixture("export_bugs.export")

fail = 0


def check(cond, msg):
    global fail
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        fail += 1
    return cond


# Запрет сети ставится ДО импорта сервера: импорт тоже не должен ничего открывать.
_RUNNER = r"""
import socket, sys, runpy
class _NoNet(socket.socket):
    def __init__(self, *a, **kw):
        raise AssertionError("MCP-сервер попытался открыть сокет")
def _no_conn(*a, **kw):
    raise AssertionError("MCP-сервер попытался установить соединение")
socket.socket = _NoNet
socket.create_connection = _no_conn
socket.getaddrinfo = lambda *a, **kw: _no_conn()
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def exchange(messages, server=os.path.join(ROOT, "mcp_server.py"), env=None):
    """Пишет сообщения в stdin процесса, закрывает его и читает ответы. → (ответы по id,
    сырые строки stdout, stderr, код возврата)."""
    lines = "".join((m if isinstance(m, str) else json.dumps(m, ensure_ascii=False)) + "\n"
                    for m in messages)
    res = subprocess.run([sys.executable, "-c", _RUNNER, server], input=lines.encode("utf-8"),
                         capture_output=True, timeout=180, env=env)
    raw = res.stdout.decode("utf-8").splitlines()
    by_id = {}
    for ln in raw:
        try:
            msg = json.loads(ln)
        except ValueError:
            continue
        by_id[json.dumps(msg.get("id"))] = msg
    return by_id, raw, res.stderr.decode("utf-8", "replace"), res.returncode


def R(by_id, mid):
    return by_id.get(json.dumps(mid), {})


def call(mid, name, args, meta=None):
    params = {"name": name, "arguments": args}
    if meta:
        params["_meta"] = meta
    return {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": params}


def data(resp):
    """structuredContent и тот же JSON в текстовом блоке — должны совпадать."""
    res = resp.get("result") or {}
    sc = res.get("structuredContent")
    txt = (res.get("content") or [{}])[0].get("text", "")
    try:
        same = json.loads(txt) == sc
    except ValueError:
        same = False
    return sc, same


import engine  # noqa: E402
import mcp_server  # noqa: E402

ref_xml = engine.analyze(open(XML, "rb").read(), lang="en")
ref_exp = engine.analyze_export(EXPORT, lang="en")

BAD_ST = """VAR
    aValues : ARRAY[0..9] OF INT;
    nTotal : INT;
    nCount : INT;
END_VAR
nTotal := nTotal / 0;
aValues[10] := nTotal;
nCount := nCount;
"""
GOOD_ST = """VAR
    aValues : ARRAY[0..9] OF INT;
    nTotal : INT;
    nCount : INT;
END_VAR
IF nCount <> 0 THEN
    nTotal := nTotal / nCount;
END_IF
aValues[9] := nTotal;
nCount := nCount + 1;
"""
POUS_ST = """VAR_GLOBAL
    gSpeed : REAL;
END_VAR

FUNCTION_BLOCK FB_Pump
VAR_INPUT
    bRun : BOOL;
END_VAR
VAR
    tDelay : TON;
    rRatio : REAL;
END_VAR
rRatio := gSpeed / 0;
END_FUNCTION_BLOCK

FUNCTION Scale : REAL
VAR_INPUT
    rIn : REAL;
END_VAR
Scale := rIn * 2.0;
END_FUNCTION

PROGRAM PLC_PRG
VAR
    fbPump : FB_Pump;
END_VAR
fbPump(bRun := TRUE);
END_PROGRAM
"""

LEGACY = "2025-11-25"
MODERN = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
          "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
          "io.modelcontextprotocol/clientCapabilities": {}}

print("1–2. прежняя редакция: рукопожатие и инструменты, процесс без сети")
msgs = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": LEGACY, "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    call(3, "lint_file", {"path": XML}),
    call(4, "lint_file", {"path": EXPORT, "lang": "en"}),
    call(5, "lint_st", {"code": BAD_ST}),
    call(6, "lint_st", {"code": GOOD_ST}),
    call(7, "lint_st", {"code": POUS_ST}),
    call(8, "list_rules", {"lang": "ru"}),
    call(9, "explain_rule", {"rule": "uncalled-timer"}),
    call(10, "explain_rule", {"rule": "div-by-zero", "lang": "ru"}),
    {"jsonrpc": "2.0", "id": 11, "method": "ping"},
    {"jsonrpc": "2.0", "id": "s-12", "method": "tools/call",
     "params": {"name": "lint_st", "arguments": {"code": "x := 1;\r\ny := x / 0;\r\n"}}},
]
by_id, raw, err, code = exchange(msgs)
check(code == 0, f"сервер вышел по EOF stdin с кодом 0 (получено {code})")
check("сокет" not in err and "соединение" not in err, "сеть не тронута" + (f": {err[-200:]}" if err else ""))
init = R(by_id, 1).get("result", {})
check(init.get("protocolVersion") == LEGACY, f"initialize: версия клиента принята ({init.get('protocolVersion')})")
check(init.get("capabilities", {}).get("tools") is not None, "initialize: заявлены tools")
check(init.get("serverInfo", {}).get("name") == "plc-lint", "initialize: serverInfo")
check("lint_st" in init.get("instructions", ""), "initialize: инструкция для модели")
check(len(raw) == len(msgs) - 1, f"на уведомление ответа нет: строк {len(raw)} на {len(msgs) - 1} запросов")
tools = R(by_id, 2).get("result", {}).get("tools", [])
names = [t["name"] for t in tools]
check(names == ["lint_file", "lint_st", "list_rules", "explain_rule"], f"четыре инструмента: {names}")
for t in tools:
    sch = t.get("inputSchema", {})
    check(sch.get("type") == "object" and t.get("description"), f"{t['name']}: схема и описание")
    check(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", t["name"]) is not None, f"{t['name']}: имя по правилам спецификации")
    check(t.get("annotations", {}).get("readOnlyHint") is True, f"{t['name']}: только чтение")
check("resultType" not in R(by_id, 2).get("result", {}), "прежняя редакция: без полей новой")
check(R(by_id, 11).get("result") == {}, "ping отвечает")

print("4. lint_file — те же находки, что у движка")
d, same = data(R(by_id, 3))
check(same, "structuredContent совпадает с текстовым блоком")
check(d and d["summary"] == ref_xml.summary, f"PLCopen XML: {d and d['summary']} = {ref_xml.summary}")
check(d and [f["rule"] for f in d["findings"]] == [f.rule for f in ref_xml.findings], "порядок и состав находок")
check(d and all("code" not in f for f in d["findings"]), "строк исходника в ответе нет")
check(d and all(f["url"].startswith("https://plc-linter.com/rules/") for f in d["findings"]),
      "у каждой находки ссылка на страницу правила")
check(d and all(f["fix"] for f in d["findings"]), "у каждой находки шаги исправления")
check(d and d["coverage"]["total"] == ref_xml.coverage["total"], "покрытие по языкам передаётся")
d, _ = data(R(by_id, 4))
check(d and d["summary"] == ref_exp.summary, f"CODESYS .export: {d and d['summary']} = {ref_exp.summary}")
check(d and {"channel-sensor-off", "module-disabled"} <= {f["rule"] for f in d["findings"]},
      "у .export работают правила модулей")

def snippet(body):
    return mcp_server.lint_st({"code": "PROGRAM Main\nVAR x : INT; msg : STRING; END_VAR\n"
                                      + body + "\nEND_PROGRAM"})


for marker in ("// END_VAR", "(* END_PROGRAM *)", "msg := 'END_PROGRAM';",
               'msg := "END_VAR";', "msg := 'it$'s END_PROGRAM';"):
    result = snippet("x := 1 / 0;\n" + marker)
    check(result["pou_count"] == 1 and any(f["rule"] == "div-by-zero" and f["line"] == 1
                                          for f in result["findings"]), marker)
clean = mcp_server.lint_st({"code": "x := TRUE;"})
check(not clean["findings"] and clean["score"] == 100, "пропущенные правила не снижают балл")


print("5. lint_st")
d, same = data(R(by_id, 5))
rules_bad = {f["rule"] for f in d["findings"]} if d else set()
check(same, "structuredContent совпадает с текстовым блоком")
check({"div-by-zero", "array-bounds", "self-assignment"} <= rules_bad, f"плохой код пойман: {sorted(rules_bad)}")
lines = {f["rule"]: f["line"] for f in d["findings"]} if d else {}
check(lines.get("div-by-zero") == 1 and lines.get("array-bounds") == 2,
      f"строки считаются от начала тела: {lines}")
check(not rules_bad & set(mcp_server.SNIPPET_SKIP), "правил уровня проекта на фрагменте нет")
check(d and d.get("skipped_rules") == list(mcp_server.SNIPPET_SKIP), "пропущенные правила названы")
d, _ = data(R(by_id, 6))
rules_good = {f["rule"] for f in d["findings"]} if d else {"?"}
check(not rules_good & {"div-by-zero", "array-bounds", "self-assignment"},
      f"исправленный код чист по этим правилам: {sorted(rules_good)}")
check(d and d["summary"]["high"] == 0, "в исправленном нет высоких")
d, _ = data(R(by_id, 7))
check(d and d["pou_count"] == 3, f"три POU из одного текста: {d and d['pou_count']}")
pous = {f["pou"] for f in d["findings"] if f["rule"] == "div-by-zero"} if d else set()
check(pous == {"FB_Pump"}, f"находка в своём POU: {pous}")
check(d and not any(f["rule"] == "undeclared-global" for f in d["findings"]), "VAR_GLOBAL разобран: gSpeed объявлен")
d, _ = data(R(by_id, "s-12"))
check(d and any(f["rule"] == "div-by-zero" for f in d["findings"]), "CRLF и тело без VAR: находка есть")

print("6. list_rules / explain_rule")
d, _ = data(R(by_id, 8))
check(d and d["total"] == len(engine.RULES) == len(d["rules"]), f"все правила: {d and d['total']}")
check(d and all(r["url"].startswith("https://plc-linter.ru/rules/") for r in d["rules"]), "ru → plc-linter.ru")
check(d and not any(re.match(r"(ce|spec|prot|sis)[.-]", r["id"]) for r in d["rules"]), "закрытых проверок в списке нет")
d, _ = data(R(by_id, 9))
check(d and d["url"] == "https://plc-linter.com/rules/uncalled-timer", f"ссылка на страницу правила: {d and d['url']}")
check(d and d["severity"] == "high" and d["checks"] and d["fix"], "что проверяет, важность, как исправить")
d, _ = data(R(by_id, 10))
check(d and re.search("[а-я]", d["title"]) and d["url"].endswith("/rules/div-by-zero"), "по-русски")

print("3. редакция 2026-07-28 (без рукопожатия)")
msgs = [
    {"jsonrpc": "2.0", "id": "d", "method": "server/discover", "params": {"_meta": MODERN}},
    {"jsonrpc": "2.0", "id": "l", "method": "tools/list", "params": {"_meta": MODERN}},
    call("c", "lint_st", {"code": BAD_ST}, meta=MODERN),
    {"jsonrpc": "2.0", "id": "v", "method": "tools/list",
     "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}}},
]
by_id, raw, err, code = exchange(msgs)
disc = R(by_id, "d").get("result", {})
check("2026-07-28" in disc.get("supportedVersions", []) and LEGACY in disc.get("supportedVersions", []),
      f"server/discover: обе эпохи {disc.get('supportedVersions')}")
check(disc.get("resultType") == "complete", "server/discover: resultType")
check(disc.get("_meta", {}).get("io.modelcontextprotocol/serverInfo", {}).get("name") == "plc-lint",
      "server/discover: serverInfo в _meta")
check(isinstance(disc.get("ttlMs"), int) and disc.get("cacheScope") in ("public", "private"),
      "server/discover: ttlMs и cacheScope")
lst = R(by_id, "l").get("result", {})
check(len(lst.get("tools", [])) == 4 and lst.get("resultType") == "complete"
      and isinstance(lst.get("ttlMs"), int) and lst.get("cacheScope"), "tools/list: поля кэша и resultType")
c = R(by_id, "c").get("result", {})
check(c.get("resultType") == "complete" and c.get("isError") is False, "tools/call без рукопожатия работает")
v = R(by_id, "v").get("error", {})
check(v.get("code") == -32022 and "2026-07-28" in v.get("data", {}).get("supported", [])
      and v.get("data", {}).get("requested") == "1900-01-01", f"чужая версия → -32022: {v}")

print("7. ошибки")
junk = os.path.join(tempfile.mkdtemp(), "notes.xml")
with open(junk, "w", encoding="utf-8") as fh:
    fh.write("<?xml version='1.0'?><svg><rect/></svg>")
msgs = [
    call(1, "no_such_tool", {}),
    call(2, "lint_file", {}),
    call(3, "lint_file", {"path": "/no/such/file.xml"}),
    call(4, "lint_file", {"path": junk}),
    call(5, "explain_rule", {"rule": "timer"}),
    call(6, "lint_st", {"code": "(* только комментарий *)"}),
    call(7, "lint_st", {"code": BAD_ST, "profiles": ["no-such"]}),
    {"jsonrpc": "2.0", "id": 8, "method": "resources/list"},
    "{это не json",
    {"jsonrpc": "2.0", "id": 9, "method": "tools/list"},   # после мусора сервер жив
]
by_id, raw, err, code = exchange(msgs)
check(R(by_id, 1).get("error", {}).get("code") == -32602, "неизвестный инструмент → -32602")
for mid, word in ((2, "path"), (3, "not found"), (4, "PLCopen"), (5, "uncalled-timer"),
                  (6, "Structured Text"), (7, "profile")):
    r = R(by_id, mid).get("result", {})
    txt = (r.get("content") or [{}])[0].get("text", "")
    check(r.get("isError") is True and word in txt, f"ошибка инструмента {mid} с isError: {txt[:70]!r}")
check(R(by_id, 8).get("error", {}).get("code") == -32601, "неизвестный метод → -32601")
check(R(by_id, None).get("error", {}).get("code") == -32700, "битый JSON → -32700 с id null")
check(len(R(by_id, 9).get("result", {}).get("tools", [])) == 4, "после ошибок сервер отвечает")

print("7a. lint_file по папке проекта CODESYS 4")
C4 = _fixture("c4")
ref_c4 = engine.analyze_c4(os.path.join(C4, "ld_bugs.fbsdev"), lang="en")
by_id, _raw, _err, _code = exchange([
    call(1, "lint_file", {"path": os.path.join(C4, "ld_bugs.fbsdev")}),
    call(2, "lint_file", {"path": os.path.join(C4, "plant.fbsws")}),
    call(3, "lint_file", {"path": C4}),
])
d, same = data(R(by_id, 1))
check(same and d and d["summary"] == ref_c4.summary, f".fbsdev: {d and d['summary']} = {ref_c4.summary}")
src = [f for f in (d or {}).get("findings", []) if f.get("source")]
check(src and all(f["source"].startswith("Application.iecapp^/") for f in src),
      "у находок source — файл внутри проекта, line — строка в нём")
check(d and any("FutureElement" in n for n in d.get("notes", [])), "неразобранное — в notes")
d, _ = data(R(by_id, 2))
check(d and d.get("project") == "st_bugs", ".fbsws с одним проектом разбирается")
r = R(by_id, 3).get("result", {})
txt = (r.get("content") or [{}])[0].get("text", "")
check(r.get("isError") is True and "6 CODESYS 4 projects" in txt,
      f"каталог с несколькими проектами — понятная ошибка: {txt[:70]!r}")

print("7b. lint_st: объявления в одну строку")
_one = mcp_server.lint_st({"code": "PROGRAM P\nVAR a : ARRAY[0..4] OF INT; i : INT; END_VAR\n"
                                   "FOR i := 1 TO 5 DO a[i] := 0; END_FOR\nEND_PROGRAM"})
check(any(f["rule"] == "array-bounds" for f in _one["findings"]),
      f"VAR … END_VAR в одной строке разобран: {[f['rule'] for f in _one['findings']]}")

print("8. stdout — только протокол")
check(all(json.loads(ln).get("jsonrpc") == "2.0" for ln in raw), "каждая строка stdout — JSON-RPC")

print("9. копия открытого репозитория")
SYNC = os.path.join(ROOT, "tools", "sync_showcase.sh")
if not os.path.exists(SYNC):
    # в открытом репозитории скрипта синхронизации нет: он сам и есть эта копия
    print("  пропуск: это и есть открытая копия")
    print()
    print("MCP SERVER OK" if not fail else f"MCP SERVER: {fail} провал(ов)")
    sys.exit(1 if fail else 0)
sync = open(SYNC, encoding="utf-8").read()
listed = re.search(r"FILES=\((.*?)\)", sync, re.S).group(1).split()
check("mcp_server.py" in listed and "tests/mcp_server.py" in listed, "сервер и тест в белом списке синхронизации")
src = open(os.path.join(ROOT, "mcp_server.py"), encoding="utf-8").read()
imported = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_]\w*)", src, re.M))
check("c4_project.py" in listed, "читатель CODESYS 4 в белом списке синхронизации")
check(imported <= {"dataclasses", "json", "os", "re", "sys", "xml", "engine", "export_file", "i18n", "c4_project"},
      f"только стандартная библиотека и открытый движок: {sorted(imported)}")
with tempfile.TemporaryDirectory() as tmp:
    for f in listed:
        if f.endswith(".py") and os.path.exists(os.path.join(ROOT, f)) and "/" not in f:
            shutil.copy(os.path.join(ROOT, f), tmp)
    by_id, raw, err, code = exchange([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": LEGACY}},
        call(2, "lint_file", {"path": XML}),
        call(3, "lint_st", {"code": BAD_ST}),
    ], server=os.path.join(tmp, "mcp_server.py"))
    d, _ = data(R(by_id, 2))
    check(d and d["summary"] == ref_xml.summary, f"в открытой копии те же находки: {d and d['summary']}")
    d, _ = data(R(by_id, 3))
    check(d and any(f["rule"] == "div-by-zero" for f in d["findings"]), "lint_st в открытой копии")
    check(not err.strip(), f"stderr пуст: {err[-200:]!r}")

print()
print("MCP SERVER OK" if not fail else f"MCP SERVER: {fail} провал(ов)")
sys.exit(1 if fail else 0)
