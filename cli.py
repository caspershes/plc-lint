#!/usr/bin/env python3
"""
PLC Lint — локальная проверка экспорта PLCopenXML. Файл никуда не отправляется.

Зачем отдельная от сайта версия. Экспорт проекта — интеллектуальная собственность
заказчика, и решение «отправить его на чужой сервер» у инженера обычно не личное:
это политика компании или прямой пункт NDA. Никакое обещание на сайте этого не
снимает, потому что обещание нельзя проверить, а отсутствие сети — можно. Здесь
нет ни одного сетевого вызова: ни телеметрии, ни проверки обновлений, ни загрузки
шрифтов в отчёт. Отчёт получается ровно тот же, что и в вебе, — движок общий.

Зависимостей нет, только стандартная библиотека: файл работает на любом Python 3.9+
и собирается в один .exe для Windows (см. .github/workflows/windows-build.yml).

Примеры:
    plc-lint project.xml                  отчёт в консоль + HTML рядом с файлом
    plc-lint *.xml --no-html              только консоль, пакетом
    plc-lint p.xml --json > report.json   машинный вывод для CI, файлов не пишет
    plc-lint p.xml --json --html          JSON и HTML рядом с файлом
    plc-lint p.xml --fail-on high         код возврата 1, если есть высокие
    plc-lint p.xml --profile heating      отраслевой профиль (heating, plcopen-naming)
    plc-lint Machine.fbsdev               проект CODESYS 4 прямо из папки, без выгрузки
    plc-lint Machine.fbsdev --watch       перепроверять после сохранения
    plc-lint Plant.fbsws                  проекты рабочей области CODESYS 4
    plc-lint .                            каталог: *.xml, *.export и папки .fbsdev рекурсивно

В Windows файл можно просто перетащить мышью на plc-lint.exe — отчёт откроется
в браузере, окно консоли дождётся Enter.
"""
import argparse
import glob
import html
import json
import os
import string
import sys
import tempfile
import time
import webbrowser
from collections import Counter
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import c4_project  # noqa: E402
import codesys_launcher  # noqa: E402
import engine  # noqa: E402
import export_file  # noqa: E402
import i18n  # noqa: E402

VERSION = "1.13.0"
PROFILES = ("plcopen-naming", "heating")
SEV_ORDER = ("high", "medium", "low")
EXIT_OK, EXIT_FINDINGS, EXIT_ERROR = 0, 1, 2


# ---------- консоль ----------

def _enable_ansi():
    """Windows 10+ понимает ANSI-цвета только после явного включения VT-режима.
    Без этого в cmd.exe в отчёт сыплются «краказябры» вида ←[31m."""
    if sys.platform != "win32":
        return sys.stdout.isatty()
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not k.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        return bool(k.SetConsoleMode(h, mode.value | 0x0004))
    except Exception:
        return False


def _fix_console_encoding():
    """Русская Windows даёт консоли cp866/cp1251, и заголовки находок падают с
    UnicodeEncodeError ещё до того, как инженер увидит первую строку отчёта."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


COLOR = False
_C = {"high": "\033[91m", "medium": "\033[93m", "low": "\033[96m",
      "ok": "\033[92m", "dim": "\033[90m", "b": "\033[1m", "off": "\033[0m"}


def c(text, key):
    return f"{_C[key]}{text}{_C['off']}" if COLOR and key in _C else text


def _fix_steps(rule_fix, rule_help, rule):
    """RULE_FIX хранит список шагов, RULE_HELP — одну строку. Возвращаем список
    в обоих случаях, чтобы шаблон не разбирался в типах."""
    val = rule_fix.get(rule) or rule_help.get(rule) or []
    return [val] if isinstance(val, str) else list(val)


# ---------- HTML ----------

_HTML = string.Template("""<!doctype html>
<html lang="$lang"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$title</title>
<style>
 :root { --bg:#0d1117; --panel:#161b22; --panel2:#1c2333; --border:#30363d; --text:#e6edf3;
         --muted:#8b949e; --accent:#4a9eff; --high:#f85149; --medium:#d29922; --low:#58a6ff; --ok:#3fb950; }
 * { box-sizing:border-box; }
 body { margin:0; background:var(--bg); color:var(--text); font:15px/1.55 -apple-system,
        "Segoe UI", Roboto, Arial, sans-serif; }
 .wrap { max-width:960px; margin:0 auto; padding:32px 20px 80px; }
 h1 { font-size:24px; margin:0 0 6px; }
 .meta { color:var(--muted); font-size:13px; margin-bottom:22px; }
 .meta code { background:var(--panel2); padding:1px 6px; border-radius:4px; }
 .claim { display:flex; gap:16px; align-items:center; background:var(--panel);
          border:1px solid var(--border); border-radius:10px; padding:16px 18px; margin-bottom:24px; }
 .score { flex:0 0 60px; width:60px; height:60px; border-radius:50%; border:3px solid;
          display:flex; align-items:center; justify-content:center; font-size:21px; font-weight:700; }
 .score.good { color:var(--ok); border-color:var(--ok); }
 .score.mid { color:var(--medium); border-color:var(--medium); }
 .score.bad { color:var(--high); border-color:var(--high); }
 .privacy { background:rgba(63,185,80,.08); border:1px solid var(--ok); border-radius:8px;
            padding:11px 14px; margin-bottom:22px; font-size:13.5px; }
 h2 { font-size:14px; text-transform:uppercase; letter-spacing:.4px; color:var(--muted);
      margin:30px 0 12px; padding-left:9px; border-left:3px solid var(--low); }
 h2.high { border-left-color:var(--high); } h2.medium { border-left-color:var(--medium); }
 .f { background:var(--panel); border:1px solid var(--border); border-left:3px solid var(--low);
      border-radius:0 8px 8px 0; padding:13px 16px; margin-bottom:10px; }
 .f.high { border-left-color:var(--high); } .f.medium { border-left-color:var(--medium); }
 .f .t { font-weight:600; }
 .f .w { color:var(--muted); font-size:13px; margin-top:3px; }
 .f .d { margin-top:7px; font-size:14px; }
 .f pre { background:var(--panel2); border-radius:6px; padding:9px 12px; margin:9px 0 0;
          overflow-x:auto; font:13px/1.5 "JetBrains Mono", Consolas, monospace; color:#c9d1d9; }
 .f .fix { margin-top:8px; font-size:13.5px; color:var(--muted); }
 .f .fix b { color:var(--text); }
 .none { background:var(--panel); border:1px solid var(--ok); border-radius:10px;
         padding:22px; text-align:center; }
 .foot { margin-top:44px; border-top:1px solid var(--border); padding-top:16px;
         color:var(--muted); font-size:13px; }
 a { color:var(--accent); }
</style></head><body><div class="wrap">
<h1>$h1</h1>
<div class="meta"><code>$filename</code> · $meta</div>
<div class="privacy">🔒 $privacy</div>
$overview
$body
<div class="foot">$foot</div>
</div></body></html>""")


def render_html(report, filename, lang, *, baseline_label=""):
    esc = html.escape
    score = engine.quality_score(report)
    sev_label = i18n.severity_label(lang)
    rule_help, rule_fix = i18n.rule_help(lang), i18n.rule_fix(lang)
    groups = {s: [f for f in report.findings if f.severity == s] for s in SEV_ORDER}

    parts = []
    if getattr(report, "notes", None):
        head = "Не разобрано" if lang == "ru" else "Not analyzed"
        parts.append(f'<h2 class="medium">{esc(head)} — {len(report.notes)}</h2>'
                     + "".join(f'<div class="f medium"><div class="w">{esc(n)}</div></div>'
                               for n in report.notes))
    if not report.findings:
        if baseline_label:
            parts.append('<div class="none">' + esc(i18n.t("cli.baseline_none", lang)) + "</div>")
        else:
            parts.append('<div class="none"><b>' + esc(i18n.t("report.none_big", lang)) + "</b><br>"
                         + '<span class="meta">' + esc(i18n.t("report.none_sub", lang)) + "</span></div>")
    for sev in SEV_ORDER:
        if not groups[sev]:
            continue
        parts.append(f'<h2 class="{sev}">{esc(sev_label.get(sev, sev))} — {len(groups[sev])}</h2>')
        for f in groups[sev]:
            where = esc(f.pou or "")
            if f.line:
                where += f":{f.line}"
            if getattr(f, "file", ""):
                where = esc(f"{f.pou} — {source_path(f, filename)}" + (f":{f.line}" if f.line else ""))
            block = [f'<div class="f {sev}"><div class="t">{esc(f.title)}</div>',
                     f'<div class="w">{where}</div>']
            if f.detail:
                block.append(f'<div class="d">{esc(f.detail)}</div>')
            if f.code:
                block.append(f"<pre>{esc(f.code)}</pre>")
            for step in _fix_steps(rule_fix, rule_help, f.rule):
                block.append(f'<div class="fix"><b>→</b> {esc(step)}</div>')
            block.append("</div>")
            parts.append("".join(block))

    s = report.summary
    meta = (f"{i18n.t('report.meta_pou', lang)}: {report.pou_count} · "
            f"{i18n.t('report.meta_globals', lang)}: {report.globals_count} · "
            f"{sev_label.get('high', 'high')} {s['high']} · "
            f"{sev_label.get('medium', 'medium')} {s['medium']} · "
            f"{sev_label.get('low', 'low')} {s['low']}")
    txt = {
        "ru": ("Отчёт PLC Lint", "Отчёт по проекту",
               "Проверено локально: файл не покидал этот компьютер, отчёт собран на нём же.",
               "Оценка", "Ориентир, а не приговор: смотрите находки, а не цифру.",
               f"PLC Lint {VERSION} · локальная версия · правил в наборе: {len(engine.RULES)} · "
               'подробности о правилах — <a href="https://plc-linter.ru/rules">plc-linter.ru/rules</a> · '
               '<a href="https://plc-linter.ru/second-opinion?utm_source=local_report">Разовый разбор инженером</a>'),
        "en": ("PLC Lint report", "Project report",
               "Checked locally: the file never left this computer, and neither did this report.",
               "Score", "A hint, not a verdict: read the findings, not the number.",
               f"PLC Lint {VERSION} · local build · rules: {len(engine.RULES)} · "
               'rule reference — <a href="https://plc-linter.com/rules">plc-linter.com/rules</a> · '
               '<a href="https://plc-linter.com/second-opinion?utm_source=local_report">One-time engineering review</a>'),
    }[lang if lang in ("ru", "en") else "ru"]

    if baseline_label:
        overview = f'<div class="claim">{esc(baseline_label)}</div>'
    else:
        score_class = "good" if score >= 85 else ("mid" if score >= 60 else "bad")
        overview = (f'<div class="claim"><div class="score {score_class}">{score}</div>'
                    f'<div><b>{esc(txt[3])}: {score}/100</b><br>'
                    f'<span class="meta">{esc(txt[4])}</span></div></div>')
    return _HTML.substitute(
        lang=lang, title=f"{txt[0]} — {esc(report.name)}", h1=f"{txt[1]}: {esc(report.name)}",
        filename=esc(os.path.basename(filename.rstrip("/\\"))), meta=esc(meta), privacy=esc(txt[2]),
        overview=overview, body="\n".join(parts), foot=txt[5])


# ---------- вывод в консоль ----------

def print_report(report, path, lang, quiet=False, *, baseline_label=""):
    sev_label = i18n.severity_label(lang)
    rule_fix = i18n.rule_fix(lang)
    s = report.summary
    score = engine.quality_score(report)

    print()
    print(c(f"  {report.name}", "b") + c(f"   ({os.path.basename(path)})", "dim"))
    print(c(f"  {'─' * 66}", "dim"))
    tone = "ok" if score >= 85 else ("medium" if score >= 60 else "high")
    if baseline_label:
        print(f"  {baseline_label}")
    line = ("  " + ("" if baseline_label else f"{c(str(score) + '/100', tone)}   ")
            + f"{c(str(s['high']), 'high')} · {c(str(s['medium']), 'medium')} · {c(str(s['low']), 'low')}"
            # у .export POU не читаются — показываем то, что реально разобрано
            f"   {c(('POU ' + str(report.pou_count)) if report.pou_count else i18n.term(lang, 'scope.units', n=report.units), 'dim')}")
    print(line)
    print()

    _print_notes(report, lang)
    if not report.findings:
        print("  " + c(i18n.t("cli.baseline_none" if baseline_label else "report.none_big", lang), "ok"))
        return

    for sev in SEV_ORDER:
        group = [f for f in report.findings if f.severity == sev]
        if not group:
            continue
        print(c(f"  {sev_label.get(sev, sev).upper()} ({len(group)})", sev))
        for f in group:
            where = f.pou or ""
            if f.line:
                where += f":{f.line}"
            if getattr(f, "file", ""):
                # проект CODESYS 4: файл:строка — по ним редактор и терминал переходят к месту
                where = f"{f.pou} — {source_path(f, path)}" + (f":{f.line}" if f.line else "")
            print(f"    • {f.title}" + (c(f"  [{where}]", "dim") if where else ""))
            if not quiet:
                if f.detail:
                    print(f"      {c(f.detail, 'dim')}")
                if f.code:
                    print(f"      {c(f.code.strip()[:110], 'dim')}")
                for step in _fix_steps(rule_fix, {}, f.rule)[:1]:  # в консоли — первый шаг
                    print(f"      {c('→ ' + step, 'dim')}")
        print()


def _print_notes(report, lang):
    """Что в проекте не разобрано. Молчать нельзя: «0 находок» на непрочитанном файле
    выглядело бы как «файл проверен и чист»."""
    if not getattr(report, "notes", None):
        return
    head = "Не разобрано" if lang == "ru" else "Not analyzed"
    print(c(f"  {head} ({len(report.notes)}):", "medium"))
    for n in report.notes:
        print(c(f"    – {n}", "dim"))
    print()


# ---------- сборка ----------

def expand(paths):
    """Разворачивает каталоги и маски. cmd.exe не раскрывает *.xml сам — это делает
    программа, иначе пакетный вызов в Windows молча проверяет один файл с именем «*.xml».

    Проект CODESYS 4 — это папка `.fbsdev` или `.fbslib`, а не файл: она идёт в список целиком. Рабочая
    область `.fbsws` разворачивается в свои проекты. Внутрь папки проекта поиск *.xml не
    заглядывает: там лежит XML кэша описаний устройств, и он не экспорт PLCopen."""
    out = []
    for p in paths:
        if c4_project.is_project(p) or c4_project.is_workspace(p):
            out.extend(c4_project.find_projects(p))
        elif os.path.isdir(p):
            found = c4_project.find_projects(p)
            for pat in ("*.xml", "*.export"):
                found.extend(f for f in glob.glob(os.path.join(p, "**", pat), recursive=True)
                             if not c4_project.inside_project(f))
            out.extend(sorted(found))
        elif any(ch in p for ch in "*?["):
            for match in sorted(glob.glob(p, recursive=True)):
                if c4_project.is_workspace(match):
                    out.extend(c4_project.workspace_projects(match))
                else:
                    out.append(match)
        else:
            out.append(p)
    seen, uniq = set(), []
    for p in out:                 # каталог и рабочая область могут назвать один проект дважды
        key = os.path.realpath(p)
        if key not in seen:
            seen.add(key)
            uniq.append(p.rstrip("/\\") if c4_project.is_project(p) else p)
    return uniq


def source_path(finding, path):
    """Путь к исходному файлу находки от текущего каталога — для `file=` в аннотациях
    GitHub и для перехода из редактора. Есть только у проектов CODESYS 4: в XML строка
    находки — строка тела POU, а не строка файла."""
    if not getattr(finding, "file", ""):
        return ""
    full = os.path.join(path, finding.file)
    try:
        rel = os.path.relpath(full)
    except ValueError:                    # другой диск в Windows
        rel = full
    return rel.replace(os.sep, "/")


def _finding_json(f, path):
    out = {"rule": f.rule, "severity": f.severity, "title": f.title,
           "pou": f.pou, "line": f.line, "detail": f.detail}
    src = source_path(f, path)
    if src:
        out["source"] = src            # строка line — строка в этом файле
    return out


_HTML_BESIDE = ""      # --html без значения: отчёт рядом с каждым входным файлом


def _is_single_input(path):
    return (c4_project.is_project(path) or
            os.path.isfile(path) and path.lower().endswith((".xml", ".export")))


def _analyze_input(path, profiles, lang):
    if c4_project.is_project(path):
        return engine.analyze_c4(path, profiles=profiles, lang=lang), os.path.splitext(path)[1]
    with open(path, "rb") as fh:
        data = fh.read()
    # CODESYS native exports sometimes carry the .xml extension.
    if export_file.looks_like_export(data[:400]):
        return engine.analyze_export(path, profiles=profiles, lang=lang), ".export"
    return engine.analyze(data, profiles=profiles, lang=lang), ".xml"


def _finding_identity(finding):
    # Lines can shift between saves. Keep repeated occurrences and distinguish
    # different statements in the same object, or use detail for non-code rules.
    return (finding.rule, finding.severity, finding.pou, finding.file,
            (finding.code or "").strip() or (finding.detail or "").strip())


def _new_findings(current, baseline):
    remaining = Counter(map(_finding_identity, baseline.findings))
    added = []
    for finding in current.findings:
        key = _finding_identity(finding)
        if remaining[key]:
            remaining[key] -= 1
        else:
            added.append(finding)
    return added


def _watch_snapshot(path, report_path):
    """Track saved inputs, leaving generated reports and IDE caches out of the scan."""
    snapshot = {}
    if path.endswith(c4_project.PROJECT_SUFFIXES):
        for folder, dirs, names in os.walk(path):
            dirs[:] = [name for name in dirs if not name.startswith(".")]
            for name in names:
                if not name.startswith("."):
                    _watch_stat(os.path.join(folder, name), report_path, snapshot)
    else:
        _watch_stat(path, report_path, snapshot)
    return snapshot


def _watch_stat(path, report_path, snapshot):
    if os.path.normcase(path) == report_path:
        return
    try:
        entry = os.stat(path)
    except OSError:
        return  # The editor may be replacing this file.
    snapshot[path] = (entry.st_ino, entry.st_size, entry.st_mtime_ns, entry.st_ctime_ns)


def _write_html_atomically(path, content):
    # Keep the last complete report readable while a new one is being written.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".plc-lint-",
                                         dir=os.path.dirname(path), delete=False) as report:
            temporary = report.name
            report.write(content)
        # A Windows reader can briefly block replacement of the report.
        for attempt in range(5):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if sys.platform != "win32" or attempt == 4:
                    raise
                time.sleep(0.15)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _watch(args, lang, baseline):
    path = args.files[0]

    def status_text(key):
        return i18n.t("cli.watch_" + key, lang)

    report_path = os.path.normcase(os.path.realpath(args.html)) if args.html else None
    print(status_text("running").format(path=path), flush=True)
    pending = _watch_snapshot(path, report_path)
    changed_at = time.monotonic()
    checked = None
    status = EXIT_OK
    try:
        while True:
            snapshot = _watch_snapshot(path, report_path)
            now = time.monotonic()
            if snapshot != pending:
                pending = snapshot
                changed_at = now
            if snapshot != checked and now - changed_at >= 1:
                checked = snapshot
                print(f"[{time.strftime('%H:%M:%S')}] {status_text('checking')}", flush=True)
                status = _run_once(args, lang, baseline=baseline)
                if status != EXIT_ERROR:
                    args.open_ = False
                else:
                    print(status_text("failed"), file=sys.stderr, flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        return status


def main(argv=None):
    global COLOR
    _fix_console_encoding()
    argv = list(sys.argv[1:] if argv is None else argv)
    dragged = sys.platform == "win32" and len(argv) == 1 and not argv[0].startswith("-")

    # язык нужен уже для справки, поэтому определяется до разбора аргументов
    lang = next((argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--lang"
                 and argv[i + 1] in ("ru", "en")), None) \
        or next((a.split("=", 1)[1] for a in argv if a in ("--lang=ru", "--lang=en")), None) \
        or ("ru" if (os.environ.get("LANG", "") + os.environ.get("LANGUAGE", "")).lower().startswith("ru")
            or sys.platform == "win32" and _win_is_russian() else "en")

    def H(key):
        return i18n.t("cli." + key, lang)

    ap = argparse.ArgumentParser(prog="plc-lint", description=H("desc"))
    ap.add_argument("files", nargs="*", help=H("files"))
    ap.add_argument("--lang", choices=("ru", "en"), default=None, help=H("lang"))
    ap.add_argument("--profile", action="append", choices=PROFILES, default=[],
                    help=H("profile"))
    # Без значения — рядом с каждым входом. Так GitHub Action просит HTML вместе
    # с --json: раньше HTML появлялся рядом с входом сам, и в «только чтение»
    # каталог проекта менялся без спроса.
    ap.add_argument("--html", metavar="PATH", nargs="?", const=_HTML_BESIDE, help=H("html"))
    ap.add_argument("--no-html", action="store_true", help=H("no_html"))
    ap.add_argument("--open", dest="open_", action="store_true", help=H("open"))
    ap.add_argument("--json", action="store_true", help=H("json"))
    ap.add_argument("--watch", action="store_true", help=H("watch"))
    ap.add_argument("--baseline", metavar="PATH", help=H("baseline"))
    ap.add_argument("--codesys", action="store_true", help=H("codesys"))
    ap.add_argument("--c4-cli", metavar="PATH", help=H("codesys_cli"))
    ap.add_argument("--fail-on", choices=("high", "medium", "low", "none"), default="none",
                    help=H("fail_on"))
    ap.add_argument("--quiet", "-q", action="store_true", help=H("quiet"))
    ap.add_argument("--no-color", action="store_true", help=H("no_color"))
    ap.add_argument("--version", action="version", version=f"PLC Lint {VERSION} (локальная версия)")
    args = ap.parse_args(argv)

    # `plc-lint --html p.xml`: argparse отдал файл в значение --html. Вход
    # перезаписывать отчётом нельзя — возвращаем его в список файлов.
    if args.html and args.html is not _HTML_BESIDE and not args.files \
            and os.path.splitext(args.html.rstrip("/\\"))[1].lower() in (
                ".xml", ".export", ".fbsdev", ".fbslib", ".fbsws") \
            and os.path.exists(args.html):
        args.files, args.html = [args.html], _HTML_BESIDE

    lang = args.lang or lang
    if args.c4_cli and not args.codesys:
        ap.error(H("codesys_cli_mode"))
    if args.codesys:
        if args.json or len(args.files) > 1:
            ap.error(H("codesys_project"))
        if not args.files:
            try:
                project = codesys_launcher.choose_path("project", lang)
            except Exception as exc:
                print(H("codesys_error").format(error=exc), file=sys.stderr)
                return EXIT_ERROR
            if not project:
                return EXIT_OK
            args.files = [project]
        if not c4_project.is_project(os.path.realpath(args.files[0])):
            ap.error(H("codesys_project"))
        args.watch = True

    if not args.files:
        ap.print_help()
        return EXIT_ERROR

    if args.watch or args.baseline:
        input_error = "baseline_input" if args.baseline else "watch_input"
        if len(args.files) != 1:
            ap.error(H(input_error))
        path = os.path.realpath(args.files[0])
        if not _is_single_input(path):
            ap.error(H(input_error))
        if args.watch and args.json:
            ap.error(H("watch_input"))
        args.files = [path]
        if not args.no_html and (args.html is not None or not args.json):
            suffix = "-new-findings.html" if args.baseline else "-report.html"
            args.html = os.path.abspath(args.html or os.path.splitext(path)[0] + suffix)
            if not args.html.lower().endswith((".html", ".htm")):
                ap.error(H("html_path"))
        else:
            args.html = None

    baseline = None
    if args.baseline:
        args.baseline = os.path.realpath(args.baseline)
        if not _is_single_input(args.baseline):
            ap.error(H("baseline_input"))
        try:
            baseline = _analyze_input(args.baseline, args.profile, lang)
        except Exception as exc:
            print(H("baseline_error").format(path=args.baseline, error=exc), file=sys.stderr)
            return EXIT_ERROR

    if args.codesys:
        try:
            executable = args.c4_cli or codesys_launcher.find_c4_cli()
            if not executable and sys.platform == "win32":
                executable = codesys_launcher.choose_path("cli", lang)
                if not executable:
                    return EXIT_OK
            if not executable:
                ap.error(H("codesys_cli_missing"))
            executable = os.path.abspath(executable)
            if not os.path.isfile(executable):
                raise FileNotFoundError(executable)
            codesys_launcher.open_project(executable, args.files[0])
        except Exception as exc:
            print(H("codesys_error").format(error=exc), file=sys.stderr)
            return EXIT_ERROR

    COLOR = not args.no_color and not args.json and _enable_ansi()
    return _watch(args, lang, baseline) if args.watch else _run_once(args, lang, dragged, baseline)


def _run_once(args, lang, dragged=False, baseline=None):
    # HTML пишется по умолчанию в обычном прогоне; машинный вывод (--json) файлов
    # не создаёт, пока HTML не попросили явно.
    want_html = not args.no_html and (args.html is not None or not args.json)

    try:
        files = expand(args.files)
    except c4_project.WorkspaceError as exc:
        print(exc, file=sys.stderr)
        if args.json:
            print("[]")
        return EXIT_ERROR
    if not files:
        print("нет файлов для проверки", file=sys.stderr)
        return EXIT_ERROR

    results, worst, failed = [], "none", False
    for path in files:
        try:
            report, input_type = _analyze_input(path, args.profile, lang)
        except FileNotFoundError:
            print(f"не найден: {path}", file=sys.stderr)
            failed = True
            continue
        except engine.NoProgramError:
            print(f"{os.path.basename(path)}: файл открылся, но ни одной программы (POU) не прочитано — "
                  f"оценки нет. Если программы в проекте есть, это вариант формата, который PLC Lint "
                  f"ещё не знает: https://github.com/caspershes/plc-lint/issues", file=sys.stderr)
            failed = True
            continue
        except engine.NotPlcOpenError as e:
            print(f"{os.path.basename(path)}: это не экспорт PLCopenXML ({e})", file=sys.stderr)
            failed = True
            continue
        except Exception as e:  # битый XML и прочее — не роняем пакетный прогон
            print(f"{os.path.basename(path)}: не удалось разобрать — {e}", file=sys.stderr)
            failed = True
            continue

        baseline_label = ""
        if baseline:
            accepted, accepted_type = baseline
            if input_type != accepted_type:
                print(i18n.t("cli.baseline_format", lang), file=sys.stderr)
                return EXIT_ERROR
            name = os.path.basename(args.baseline)
            baseline_label = i18n.t("cli.baseline_label", lang).format(name=name)
            notes = report.notes + [i18n.t("cli.baseline_note", lang).format(note=n) for n in accepted.notes]
            report = replace(report, findings=_new_findings(report, accepted), notes=notes)

        results.append((path, report))
        for sev in SEV_ORDER:
            if report.summary[sev] and SEV_ORDER.index(sev) < (SEV_ORDER.index(worst) if worst in SEV_ORDER else 99):
                worst = sev

        if not args.json:
            print_report(report, path, lang, quiet=args.quiet, baseline_label=baseline_label)

        if want_html:
            dst = args.html if (args.html and args.html is not _HTML_BESIDE and len(files) == 1) \
                else os.path.splitext(path.rstrip("/\\"))[0] + "-report.html"
            try:
                content = render_html(report, path, lang, baseline_label=baseline_label)
                if args.watch or baseline:
                    _write_html_atomically(dst, content)
                else:
                    with open(dst, "w", encoding="utf-8") as fh:
                        fh.write(content)
                if not args.json:
                    print(c(f"  HTML: {dst}", "dim"))
                if args.open_ or dragged:
                    webbrowser.open(Path(dst).absolute().as_uri() if args.watch
                                    else "file://" + os.path.abspath(dst))
            except OSError as e:
                print(f"не удалось записать HTML: {e}", file=sys.stderr)
                if args.watch or baseline:
                    return EXIT_ERROR

    if args.json:
        print(json.dumps([dict({
            "file": os.path.basename(p),
            "project": r.name,
            **({"baseline": os.path.basename(args.baseline)} if baseline else {"score": engine.quality_score(r)}),
            "pou_count": r.pou_count,
            "summary": r.summary,
            "rule_counts": engine.rule_counts(r),
            "findings": [_finding_json(f, p) for f in r.findings],
        }, **({"notes": r.notes} if r.notes else {})) for p, r in results],
            ensure_ascii=False, indent=2))

    if dragged:
        try:
            input("\n  Enter — закрыть окно… ")
        except (EOFError, KeyboardInterrupt):
            pass

    if failed and (not results or any(c4_project.is_workspace(p) for p in args.files)):
        return EXIT_ERROR
    if args.fail_on != "none" and worst in SEV_ORDER:
        if SEV_ORDER.index(worst) <= SEV_ORDER.index(args.fail_on):
            return EXIT_FINDINGS
    return EXIT_OK


def _win_is_russian():
    """Язык интерфейса Windows — чтобы по умолчанию говорить с инженером на его языке."""
    try:
        import ctypes
        return (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF) == 0x19
    except Exception:
        return False


if __name__ == "__main__":
    sys.exit(main())
