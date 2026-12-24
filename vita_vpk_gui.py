#!/usr/bin/env python3
"""GUI front-end for vita_vpk.py (PySide6).

Run with the Python that has PySide6 + Pillow, e.g.:
    /usr/bin/python3 tools/vita_vpk_gui.py
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

TOOL = Path(__file__).resolve().with_name("vita_vpk.py")


def first_existing(*candidates) -> str:
    for c in candidates:
        if c and Path(c).expanduser().is_file():
            return str(Path(c).expanduser())
    return ""


class Row(QWidget):
    """A line edit with a Browse button."""

    def __init__(self, placeholder="", directory=False, file_filter="All files (*)"):
        super().__init__()
        self.directory = directory
        self.file_filter = file_filter
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        btn = QPushButton("Browse")
        btn.clicked.connect(self._browse)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)

    def _browse(self):
        if self.directory:
            path = QFileDialog.getExistingDirectory(self, "Choose folder", self.edit.text())
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Choose file", self.edit.text(), self.file_filter)
        if path:
            self.edit.setText(path)

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, value: str):
        self.edit.setText(value)


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GB → PS Vita VPK")
        self.resize(760, 640)
        self.proc: QProcess | None = None
        self._manual_vpk = False

        rom = Row("game.gb / game.gbc", file_filter="Game Boy ROMs (*.gb *.gbc);;All files (*)")
        title = QLineEdit()
        title.setPlaceholderText("Super Mario Land 2: Six Golden Coins")
        vpk = QLineEdit()
        vpk.setPlaceholderText("sml2")
        title_id = QLineEdit()
        title_id.setPlaceholderText("auto (9 chars, e.g. GBVK00001)")
        icon = Row("optional 128x128 icon", file_filter="Images (*.png *.jpg *.jpeg *.bmp);;All files (*)")
        bg = Row("optional 840x500 background", file_filter="Images (*.png *.jpg *.jpeg *.bmp);;All files (*)")
        startup = Row("optional 280x158 startup", file_filter="Images (*.png *.jpg *.jpeg *.bmp);;All files (*)")
        outdir = Row("where the .vpk is written", directory=True)
        outdir.setText(str(Path.cwd() / "vita_out"))

        self.rom = rom
        self.title = title
        self.vpk = vpk
        self.title_id = title_id
        self.icon = icon
        self.bg = bg
        self.startup = startup
        self.outdir = outdir

        self.opt_level = QComboBox()
        self.opt_level.addItems(["3 (fastest)", "2", "1 (small build)", "0"])
        self.opt_level.setCurrentIndex(0)
        self.ipo = QCheckBox("Enable LTO / IPO (slower build)")

        rom.edit.textChanged.connect(self._rom_changed)
        title.textEdited.connect(self._title_edited)
        vpk.textEdited.connect(self._vpk_edited)

        # Advanced paths
        self.vitasdk = QLineEdit(os.environ.get("VITASDK", str(Path.home() / "vitasdk")))
        self.cmake = QLineEdit(first_existing(shutil.which("cmake"), Path.home() / ".tools-venv/bin/cmake"))
        self.ninja = QLineEdit(first_existing(shutil.which("ninja"), Path.home() / ".tools-venv/bin/ninja"))
        repo = Path(os.environ.get("GBRECOMP_ROOT") or TOOL.parent.parent)
        self.gbrecomp = QLineEdit(first_existing(repo / "build/bin/gbrecomp"))

        form = QFormLayout()
        form.addRow("ROM", rom)
        form.addRow("Title", title)
        form.addRow("VPK name", vpk)
        form.addRow("Title ID", title_id)
        form.addRow("Icon", icon)
        form.addRow("Background", bg)
        form.addRow("Startup", startup)
        form.addRow("Output dir", outdir)
        form.addRow("Generated code opt", self.opt_level)
        form.addRow("", self.ipo)
        form.addRow("VitaSDK", self.vitasdk)
        form.addRow("cmake", self.cmake)
        form.addRow("ninja", self.ninja)
        form.addRow("gbrecomp", self.gbrecomp)

        self.build_btn = QPushButton("Build VPK")
        self.build_btn.clicked.connect(self.build)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Build output appears here…")

        root = QVBoxLayout(self)
        root.addLayout(form)
        root.addWidget(self.build_btn)
        root.addWidget(self.log, 1)

    def _rom_changed(self):
        if self.title.text().strip():
            return
        p = Path(self.rom.text())
        if p.is_file():
            self.title.setText(p.stem)

    def _title_edited(self, text):
        if not self._manual_vpk:
            self.vpk.setText("")

    def _vpk_edited(self):
        self._manual_vpk = True

    def append(self, text: str):
        self.log.appendPlainText(text.rstrip("\n"))

    def build(self):
        if self.proc is not None:
            return
        if not Path(self.rom.text()).is_file():
            self.append("Please choose a ROM first.")
            return
        cmd = [sys.executable, str(TOOL), self.rom.text()]
        for flag, widget in (("--title", self.title), ("--vpk-name", self.vpk),
                             ("--title-id", self.title_id), ("--icon", self.icon),
                             ("--bg", self.bg), ("--startup", self.startup),
                             ("--out-dir", self.outdir), ("--vitasdk", self.vitasdk),
                             ("--cmake", self.cmake), ("--ninja", self.ninja),
                             ("--gbrecomp", self.gbrecomp)):
            value = widget.text()
            if value:
                cmd += [flag, value]

        cmd += ["--opt-level", self.opt_level.currentText().split(" ")[0]]
        if self.ipo.isChecked():
            cmd.append("--ipo")

        self.log.clear()
        self.append("$ " + " ".join(cmd))
        self.build_btn.setEnabled(False)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._finished)
        env = self.proc.processEnvironment()
        env.insert("VITASDK", self.vitasdk.text())
        self.proc.setProcessEnvironment(env)
        self.proc.start(cmd[0], cmd[1:])

    def _read(self):
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self.append(data)

    def _finished(self, code, _status):
        self.append(f"\n=== finished (exit {code}) ===")
        self.proc.deleteLater()
        self.proc = None
        self.build_btn.setEnabled(True)


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
