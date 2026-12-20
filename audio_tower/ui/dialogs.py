"""Message boxes and file pickers for whichever toolkit is running.

The controller and studio call ``messagebox.showerror(...)`` as they always have. Under the
Qt app these open the Mac alerts (qtui.dialogs.Sheet); elsewhere (the Tk test harness) they go to
tkinter, looked up at call time so tests can patch ``tkinter.messagebox.*``.
"""

from __future__ import annotations

import sys


def _qt(parent=None) -> bool:
    """Qt when the parent is a Qt widget, or with no parent while a QApplication runs."""
    if "PySide6.QtWidgets" not in sys.modules:
        return False
    from PySide6.QtWidgets import QApplication, QWidget

    if parent is not None:
        return isinstance(parent, QWidget)
    return QApplication.instance() is not None


def _tk(module: str):
    import importlib

    return importlib.import_module(f"tkinter.{module}")


def _detail(detail):
    """The raw error text, passed on only when there is one (Tk and Qt both call it detail)."""
    return {"detail": detail} if detail else {}


class _MessageBox:
    def showinfo(self, title, message, parent=None, detail="", rows=(), guides=(), about=(), **_):
        """rows: groups of (key, action) laid out as an aligned grid above the message.
        guides: (situation, what to check, view, action) rows that open a view (Qt); about:
        (word, meaning) rows beside them."""
        if _qt(parent):
            from ..qtui.dialogs import notice
            return notice(parent, title, message, "info", rows=rows, guides=guides, about=about,
                          **_detail(detail))
        rows = ([[(f"{situation}", f"{place}: {check}") for situation, check, place, _ in guides]]
                if guides else []) + ([list(about)] if about else []) + list(rows)
        if rows:
            message = "\n\n".join(["\n".join([*([group.title] if getattr(group, "title", "") else []),
                                               *(f"{key}  {action}" for key, action in group)])
                                    for group in rows] + [message])
        return _tk("messagebox").showinfo(title, message, parent=parent, **_detail(detail))

    def showwarning(self, title, message, parent=None, detail="", **_):
        if _qt(parent):
            from ..qtui.dialogs import notice
            return notice(parent, title, message, "warning", **_detail(detail))
        return _tk("messagebox").showwarning(title, message, parent=parent, **_detail(detail))

    def showerror(self, title, message, parent=None, detail="", action=None, **_):
        """action: (label, callback), offered beside 확인 under Qt (출력 장치 고르기)."""
        if _qt(parent):
            from ..qtui.dialogs import notice
            more = {"action": action} if action else {}
            return notice(parent, title, message, "error", **more, **_detail(detail))
        return _tk("messagebox").showerror(title, message, parent=parent, **_detail(detail))

    def askyesno(self, title, message, parent=None, icon="question", default="yes", yes="예",
                 no="아니요", rows=(), **_):
        """icon "warning" and default "no" (Tk's names) for a question that deletes: the
        Qt sheet then shows the yellow triangle and makes the no answer its default. yes and
        no label the answers by their action (휴지통으로 보내기, 취소); True means yes. rows:
        as showinfo's, what the answer changes."""
        if _qt(parent):
            from ..qtui.dialogs import ask
            return ask(parent, title, message, cancel=False, kind=icon, default=default,
                       yes=yes, no=no, rows=rows)
        if rows:
            message = "\n\n".join(["\n".join(f"{key}  {action}" for key, action in group)
                                    for group in rows] + [message])
        return _tk("messagebox").askyesno(title, message, parent=parent)

    def askyesnocancel(self, title, message, parent=None, icon="question", default="yes", **_):
        if _qt(parent):
            from ..qtui.dialogs import ask
            return ask(parent, title, message, cancel=True, kind=icon, default=default)
        return _tk("messagebox").askyesnocancel(title, message, parent=parent)


class _FileDialog:
    def askdirectory(self, parent=None, title="", initialdir=None, **options):
        if _qt(parent):
            from PySide6.QtWidgets import QFileDialog
            return QFileDialog.getExistingDirectory(parent, title, str(initialdir or "")) or ""
        return _tk("filedialog").askdirectory(parent=parent, title=title, initialdir=initialdir,
                                              **options)

    def asksaveasfilename(self, parent=None, title="", initialdir=None, initialfile="",
                          defaultextension="", filetypes=(), **options):
        if _qt(parent):
            from pathlib import Path

            from PySide6.QtWidgets import QFileDialog
            start = str(Path(initialdir or "") / initialfile) if initialdir else initialfile
            filters = ";;".join(f"{label} ({pattern})" for label, pattern in filetypes)
            chosen, _ = QFileDialog.getSaveFileName(parent, title, start, filters)
            if chosen and defaultextension and not Path(chosen).suffix:
                chosen += defaultextension
            return chosen or ""
        return _tk("filedialog").asksaveasfilename(
            parent=parent, title=title, initialdir=initialdir, initialfile=initialfile,
            defaultextension=defaultextension, filetypes=filetypes, **options)


messagebox = _MessageBox()
filedialog = _FileDialog()
