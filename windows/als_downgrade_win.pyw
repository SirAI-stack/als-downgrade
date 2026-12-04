"""ALS Downgrade for Windows - window around als_downgrade.py.

Open a newer Ableton Live project in the older Live installed on this PC.
Drop a .als (or a project folder) on ALS Downgrade.exe, or open the app and choose one.
"""
import contextlib
import io
import locale
import os
import re
import sys
import threading
import tkinter as tk
from tkinter import filedialog, ttk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import als_downgrade as core  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import updater  # noqa: E402

ES = (locale.getdefaultlocale()[0] or "").lower().startswith("es")
T = {
    "title": ("ALS Downgrade", "ALS Downgrade"),
    "intro": ("Open newer Ableton Live projects in your Live.",
              "Abre proyectos de Ableton Live más nuevos en tu Live."),
    "target": ("Convert for:", "Convertir para:"),
    "none": ("Ableton Live not found in C:\\ProgramData\\Ableton. Choose its folder.",
             "No encuentro Ableton Live en C:\\ProgramData\\Ableton. Elige su carpeta."),
    "pick_live": ("Choose Live folder…", "Elegir carpeta de Live…"),
    "choose": ("Choose .als…", "Elegir .als…"),
    "folder": ("Choose project folder…", "Elegir carpeta de proyecto…"),
    "ready": ("Getting ready…", "Preparando…"),
    "working": ("Converting…", "Convirtiendo…"),
    "done": ("Done. Your original was not touched.", "Hecho. El original no se ha tocado."),
    "failed": ("Could not convert. Details below.", "No se pudo convertir. Detalles abajo."),
    "open_live": ("Open in Live", "Abrir en Live"),
    "open_folder": ("Show folder", "Mostrar carpeta"),
}


def tr(k):
    return T[k][1 if ES else 0]


class App:
    def __init__(self, root, initial):
        self.root, self.out = root, None
        root.title(tr("title"))
        root.geometry("640x460")
        root.minsize(520, 380)
        f = ttk.Frame(root, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="ALS Downgrade", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(f, text=tr("intro")).pack(anchor="w", pady=(0, 12))

        row = ttk.Frame(f); row.pack(fill="x")
        ttk.Label(row, text=tr("target")).pack(side="left")
        self.apps = core.find_apps()
        self.var = tk.StringVar()
        self.combo = ttk.Combobox(row, textvariable=self.var, state="readonly", width=48)
        self.combo.pack(side="left", padx=8)
        ttk.Button(row, text=tr("pick_live"), command=self.pick_live).pack(side="left")
        self.fill_apps()

        btns = ttk.Frame(f); btns.pack(fill="x", pady=12)
        ttk.Button(btns, text=tr("choose"), command=self.choose).pack(side="left")
        ttk.Button(btns, text=tr("folder"), command=self.choose_folder).pack(side="left", padx=8)

        self.status = ttk.Label(f, text="", font=("Segoe UI", 10, "bold"))
        self.status.pack(anchor="w")
        self.log = tk.Text(f, height=12, wrap="word", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, pady=8)

        end = ttk.Frame(f); end.pack(fill="x")
        self.b_live = ttk.Button(end, text=tr("open_live"), command=self.open_live, state="disabled")
        self.b_live.pack(side="right")
        self.b_dir = ttk.Button(end, text=tr("open_folder"), command=self.open_dir, state="disabled")
        self.b_dir.pack(side="right", padx=8)
        try:
            self.logo = tk.PhotoImage(file=os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(__file__)),
                                                       "carni-logo.png")).subsample(6)
            ttk.Label(end, image=self.logo).pack(side="left")
        except tk.TclError:
            pass
        ttk.Label(end, text="by Carni", foreground="#888").pack(side="left", padx=6)

        # Mandatory updates: conversions wait for the check; a newer .exe replaces this one.
        self.checking, self.waiting = True, list(initial)
        threading.Thread(target=self.check_update, daemon=True).start()

    def check_update(self):
        try:
            updated = updater.update()
        except Exception as ex:  # never block the app on the updater
            updater.log("check error: %r" % ex)
            updated = False
        self.root.after(0, self.update_done, updated)

    def update_done(self, updated):
        self.checking = False
        if updated:
            import subprocess
            subprocess.Popen([updater.exe_path(), *self.waiting], close_fds=True)
            self.root.destroy()
            return
        if self.waiting:
            w, self.waiting = self.waiting, []
            self.convert(w)

    def fill_apps(self):
        labels = ["Live %s  —  %s" % (v, p) for _, v, p in self.apps]
        self.combo["values"] = labels
        if labels:
            self.combo.current(len(labels) - 1)
        else:
            self.status.config(text=tr("none"))

    def pick_live(self):
        d = filedialog.askdirectory(initialdir=os.environ.get("ProgramData", "C:\\"))
        if d:
            d = os.path.normpath(d)
            if os.path.basename(d).lower() == "program":
                d = os.path.dirname(d)
            try:
                v = core.app_version(d)
                self.apps.append((tuple(int(x) for x in v.split(".")[:3]), v, d))
                self.fill_apps()
                self.combo.current(len(self.apps) - 1)
            except Exception as ex:  # shown, never fatal
                self.status.config(text=str(ex))

    def choose(self):
        p = filedialog.askopenfilenames(filetypes=[("Ableton Live Set", "*.als")])
        if p:
            self.convert(list(p))

    def choose_folder(self):
        p = filedialog.askdirectory()
        if p:
            self.convert([p])

    def convert(self, paths):
        if self.checking:
            self.waiting += list(paths)
            self.status.config(text=tr("ready"))
            return
        if not self.apps:
            self.status.config(text=tr("none"))
            return
        app = self.apps[self.combo.current()][2]
        self.log.delete("1.0", "end")
        self.status.config(text=tr("working"))
        self.b_live.config(state="disabled"); self.b_dir.config(state="disabled")
        threading.Thread(target=self.run, args=(paths, app), daemon=True).start()

    def run(self, paths, app):
        buf, code = io.StringIO(), 0
        argv = sys.argv
        try:
            sys.argv = ["als_downgrade", *paths, "--app", app]
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                core.main()
        except SystemExit as ex:
            code = ex.code if isinstance(ex.code, int) else (0 if ex.code is None else 1)
            if isinstance(ex.code, str):
                buf.write(ex.code + "\n")
        except Exception as ex:
            code = 1
            buf.write("ERROR: %r\n" % ex)
        finally:
            sys.argv = argv
        self.root.after(0, self.finish, buf.getvalue(), code)

    def finish(self, text, code):
        self.log.insert("end", text)
        made = re.findall(r"Created: (.+)", text)
        self.out = made[-1].strip() if made else None
        self.status.config(text=tr("done") if code == 0 else tr("failed"))
        if self.out:
            self.b_live.config(state="normal"); self.b_dir.config(state="normal")

    def open_live(self):
        if self.out:
            os.startfile(self.out)

    def open_dir(self):
        if self.out:
            os.startfile(os.path.dirname(self.out))


def main():
    if "--update-only" in sys.argv:
        updater.cleanup()
        updater.update()
        return
    updater.cleanup()
    try:
        updater.install_autostart()
    except Exception as ex:
        updater.log("autostart: %r" % ex)
    root = tk.Tk()
    try:
        root.iconbitmap(os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(__file__)), "icon.ico"))
    except tk.TclError:
        pass
    App(root, [a for a in sys.argv[1:] if os.path.exists(a)])
    root.mainloop()


if __name__ == "__main__":
    main()
