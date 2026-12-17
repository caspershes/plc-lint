"""Open a saved CODESYS 4 project alongside the local PLC Lint watcher."""

import os
import subprocess
import sys
from pathlib import Path

import i18n


def choose_path(kind, lang):
    # Import lazily so other CLI modes work without a desktop or Tk.
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        title = i18n.t(f"cli.codesys_choose_{kind}", lang)
        if kind == "project":
            return filedialog.askdirectory(parent=root, title=title, mustexist=True)
        return filedialog.askopenfilename(parent=root, title=title,
                                         filetypes=[("CODESYS 4 CLI", "c4-cli.exe")])
    finally:
        root.destroy()


def find_c4_cli():
    windows = sys.platform == "win32"
    executable = "c4-cli.exe" if windows else "c4-cli"
    folders = []
    if windows:
        for key in ("ProgramW6432", "ProgramFiles"):
            if os.environ.get(key):
                install = Path(os.environ[key]) / "CODESYS-4"
                folders.extend((install, install / "bin"))
    folders.extend(Path(folder.strip('"')) for folder in os.get_exec_path())
    return next((str(folder / executable) for folder in folders
                 if folder.is_absolute() and (folder / executable).is_file()
                 and os.access(folder / executable, os.X_OK)), None)


def open_project(executable, project):
    options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
               if sys.platform == "win32" else {"start_new_session": True})
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        # External CODESYS processes must use their own DLLs.
        from ctypes import windll

        windll.kernel32.SetDllDirectoryW(None)
        try:
            session = subprocess.Popen([executable, "standalone-session", project], **options)
        finally:
            windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
    else:
        session = subprocess.Popen([executable, "standalone-session", project], **options)
    try:
        code = session.wait(timeout=1)
    except subprocess.TimeoutExpired:
        return
    if code != 0:
        raise OSError(f"c4-cli exited with code {code}")
