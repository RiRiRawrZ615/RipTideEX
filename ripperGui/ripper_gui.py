#!/usr/bin/env python3
"""
ripper_gui.py - POC E: GUI frontend for the FOSS Vulkan ripper stack.

A lsfg-style tool: pick/launch a process under the vkcap Vulkan layer,
watch the capture live, then rip it to .nr + OBJ with one button.

Layout:
  left   - process list (scanned from /proc, live filter, refresh)
  right  - launch controls (command, driver, capture dir), live capture
           stats + log, rip button + results

Usage:  python3 ripper_gui.py
Headless test hook: see ../test_gui.py (offscreen platform).

Requires: PySide6.
"""
import os
import shlex
import subprocess
import sys
import time

from PySide6.QtCore import Qt, QProcess, QProcessEnvironment, QTimer, QUrl
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QPixmap,
                           QTextCursor)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QPlainTextEdit, QPushButton,
                               QSplitter, QTreeWidget, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
POC = os.path.dirname(HERE)
VKCAP_DIR = os.path.join(POC, 'vkcap')
VKRIP = os.path.join(POC, 'vkrip.py')
CAPTURES_ROOT = os.path.join(POC, 'captures')
LAYER_NAME = 'VK_LAYER_FOSS_vkcap'
LVP_ICD = '/usr/share/vulkan/icd.d/lvp_icd.x86_64.json'

DARK_QSS = """
* { font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 13px; }
QWidget { background: #16161e; color: #c0caf5; }
QGroupBox { border: 1px solid #2a2a3c; border-radius: 8px; margin-top: 14px;
            padding: 10px; background: #1a1a26; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px;
                   color: #7aa2f7; font-weight: bold; }
QPushButton { background: #2a2a3c; border: 1px solid #3a3a52; border-radius: 6px;
              padding: 6px 14px; color: #c0caf5; }
QPushButton:hover { background: #3a3a52; }
QPushButton:pressed { background: #1a1a26; }
QPushButton:disabled { color: #565f89; background: #22222e; }
QPushButton#accent { background: #bb9af7; color: #16161e; font-weight: bold;
                     border: none; }
QPushButton#accent:hover { background: #cfc0fa; }
QPushButton#danger { background: #f7768e; color: #16161e; font-weight: bold;
                     border: none; }
QLineEdit, QPlainTextEdit, QTreeWidget, QComboBox {
    background: #1a1a26; border: 1px solid #2a2a3c; border-radius: 6px;
    padding: 4px; selection-background-color: #3a3a52; }
QTreeWidget { alternate-background-color: #1a1a26; }
QTreeWidget::item:selected { background: #3a3a52; }
QHeaderView::section { background: #22222e; color: #7aa2f7; border: none;
                       padding: 4px; font-weight: bold; }
QLabel#hint { color: #565f89; }
QLabel#ok { color: #9ece6a; font-weight: bold; }
QLabel#bad { color: #f7768e; font-weight: bold; }
QLabel#accent { color: #e0af68; font-weight: bold; }
QPlainTextEdit { font-family: 'JetBrains Mono', monospace; font-size: 12px; }
QStatusBar { background: #1a1a26; color: #565f89; }
"""


def scan_processes(filter_text: str):
    """Return [(pid, comm, cmdline)] from /proc, filtered by substring."""
    rows = []
    ft = filter_text.lower()
    try:
        pids = [d for d in os.listdir('/proc') if d.isdigit()]
    except OSError:
        return rows
    for pid in pids:
        try:
            with open('/proc/%s/comm' % pid) as f:
                comm = f.read().strip()
            with open('/proc/%s/cmdline' % pid, 'rb') as f:
                cmd = f.read().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
        except OSError:
            continue
        if not cmd:
            continue  # kernel threads
        if ft and ft not in comm.lower() and ft not in cmd.lower():
            continue
        rows.append((int(pid), comm, cmd))
    rows.sort(key=lambda r: r[1].lower())
    return rows


class RipperGUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.proc = None
        self.sess_dir = None
        self.proc_name = ''
        self.setWindowTitle('RipTideEX - universal Vulkan/OpenGL ripper')
        self.resize(1180, 720)
        self.setStyleSheet(DARK_QSS)
        central = QWidget(self)
        self.setCentralWidget(central)
        self._central_layout = QHBoxLayout(central)
        self._build_ui()
        self._timers()
        self.refresh_procs()
        self.statusBar().showMessage(
            'Vulkan layers apply at LAUNCH: pick a process to copy its command '
            'line, or type one, then Start Capture. For Steam games use the '
            'vkrun wrapper in launch options.')

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = self._central_layout
        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter)

        # ---- left: process selector
        left = QFrame()
        lv = QVBoxLayout(left)
        grp = QFrame()
        gv = QVBoxLayout(grp)
        top = QHBoxLayout()
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText('filter processes (name or cmdline)...')
        self.filter_edit.textChanged.connect(self.refresh_procs)
        top.addWidget(self.filter_edit)
        rb = QPushButton('Refresh')
        rb.clicked.connect(self.refresh_procs)
        top.addWidget(rb)
        gv.addLayout(top)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['PID', 'Name', 'Command'])
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tree.itemSelectionChanged.connect(self._on_proc_selected)
        gv.addWidget(self.tree)
        hint = QLabel('Layers cannot attach to an already-running process:\n'
                      'selecting one fills the command box so you can relaunch\n'
                      'it under capture.')
        hint.setObjectName('hint')
        hint.setWordWrap(True)
        gv.addWidget(hint)
        lv.addWidget(grp)
        splitter.addWidget(left)

        # ---- right: launch + capture + rip
        right = QWidget()
        rv = QVBoxLayout(right)

        launch = QFrame()
        lvv = QVBoxLayout(launch)
        row1 = QHBoxLayout()
        row1.addWidget(QLabel('Command:'))
        self.cmd_edit = QLineEdit()
        self.cmd_edit.setPlaceholderText('/path/to/game or any shell command')
        row1.addWidget(self.cmd_edit, 1)
        lvv.addLayout(row1)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel('Driver:'))
        self.driver_combo = QComboBox()
        self.driver_combo.addItems(['auto (all ICDs)', 'llvmpipe (software)'])
        row2.addWidget(self.driver_combo)
        self.debug_chk = QCheckBox('verbose layer log (VKCAP_DEBUG=1)')
        row2.addWidget(self.debug_chk)
        row2.addStretch(1)
        self.start_btn = QPushButton('Start Capture')
        self.start_btn.setObjectName('accent')
        self.start_btn.clicked.connect(self.start_capture)
        row2.addWidget(self.start_btn)
        self.stop_btn = QPushButton('Stop')
        self.stop_btn.setObjectName('danger')
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_capture)
        row2.addWidget(self.stop_btn)
        lvv.addLayout(row2)
        self.sess_label = QLabel('no capture session yet')
        self.sess_label.setObjectName('hint')
        self.sess_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lvv.addWidget(self.sess_label)
        rv.addWidget(launch)

        stats_f = QFrame()
        sv = QVBoxLayout(stats_f)
        self.stats_label = QLabel('capture: -')
        self.stats_label.setObjectName('accent')
        sv.addWidget(self.stats_label)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(4000)
        f = QFont('JetBrains Mono', 10)
        self.log.setFont(f)
        sv.addWidget(self.log, 1)
        rv.addWidget(stats_f, 1)

        rip_f = QFrame()
        rvv = QVBoxLayout(rip_f)
        row3 = QHBoxLayout()
        self.rip_btn = QPushButton('Rip Capture  (vkrip -> .nr + .obj, official-parser verify)')
        self.rip_btn.setObjectName('accent')
        self.rip_btn.setEnabled(False)
        self.rip_btn.clicked.connect(self.rip_now)
        row3.addWidget(self.rip_btn)
        self.open_btn = QPushButton('Open Folder')
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self.open_folder)
        row3.addWidget(self.open_btn)
        row3.addStretch(1)
        rvv.addLayout(row3)
        row_fmt = QHBoxLayout()
        row_fmt.addWidget(QLabel('formats:'))
        self.chk_obj = QCheckBox('OBJ+MTL')
        self.chk_obj.setChecked(True)
        self.chk_gltf = QCheckBox('glTF')
        self.chk_gltf.setChecked(True)
        self.chk_fbx = QCheckBox('FBX (binary via Blender)')
        self.chk_fbx.setChecked(True)
        for c in (self.chk_obj, self.chk_gltf, self.chk_fbx):
            row_fmt.addWidget(c)
        row_fmt.addStretch(1)
        self.layout_edit = QLineEdit()
        self.layout_edit.setPlaceholderText(
            'vertex layout json (optional; stride/attribs per buffer)')
        self.layout_edit.setToolTip(
            'vkrip --layout file: {"0x<hexbuf>": {"stride": N, "attribs": [...]}}; '
            'needed when the capture lacks per-buffer layout info')
        row_fmt.addWidget(self.layout_edit, 1)
        self.install_btn = QPushButton('Install implicit layer')
        self.install_btn.setToolTip(
            'register VK_LAYER_riptideEX_capture as an IMPLICIT layer '
            '(lsfg-style); covers native Vulkan and Wine/DXVK apps when '
            'VKCAP_ENABLE=1')
        self.install_btn.clicked.connect(self.install_implicit)
        row_fmt.addWidget(self.install_btn)
        rvv.addLayout(row_fmt)
        self.result_label = QLabel('')
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        rvv.addWidget(self.result_label)
        rv.addWidget(rip_f)
        splitter.addWidget(right)
        splitter.setSizes([460, 720])

    def _timers(self):
        self.stats_timer = QTimer(self)
        self.stats_timer.timeout.connect(self.update_stats)
        self.stats_timer.start(500)
        # self-portrait hook: write a path to /tmp/rippergui_shot.req and the
        # running window saves its own rendering there (POC inspection aid)
        self.shoot_timer = QTimer(self)
        self.shoot_timer.timeout.connect(self._check_shot_request)
        self.shoot_timer.start(500)

    # ------------------------------------------------------- process list
    def refresh_procs(self):
        sel = None
        items = self.tree.selectedItems()
        if items:
            sel = items[0].text(0)
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        for pid, comm, cmd in scan_processes(self.filter_edit.text()):
            row = [str(pid), comm, cmd if len(cmd) <= 120 else cmd[:117] + '...']
            item = self.treeTreeWidgetItemSafe(row)
            if sel == row[0]:
                item.setSelected(True)
        self.tree.setSortingEnabled(True)

    def treeTreeWidgetItemSafe(self, row):
        from PySide6.QtWidgets import QTreeWidgetItem
        it = QTreeWidgetItem(row)
        self.tree.addTopLevelItem(it)
        return it

    def _on_proc_selected(self):
        items = self.tree.selectedItems()
        if not items:
            return
        cmd = items[0].text(2)
        if cmd.endswith('...'):
            return  # truncated; don't paste half a command
        self.cmd_edit.setText(cmd)
        self.statusBar().showMessage('command filled from PID %s' % items[0].text(0), 4000)

    # ------------------------------------------------------------- capture
    def start_capture(self):
        cmd = self.cmd_edit.text().strip()
        if not cmd:
            self.statusBar().showMessage('enter a command first', 4000)
            return
        os.makedirs(CAPTURES_ROOT, exist_ok=True)
        self.sess_dir = os.path.join(
            CAPTURES_ROOT, time.strftime('cap_%Y%m%d_%H%M%S'))
        os.makedirs(self.sess_dir, exist_ok=True)
        self.sess_label.setText('capturing to: ' + self.sess_dir)

        env = QProcessEnvironment.systemEnvironment()
        env.insert('VK_LAYER_PATH', VKCAP_DIR)
        env.insert('VK_INSTANCE_LAYERS', LAYER_NAME)
        env.insert('VKCAP_LOG', os.path.join(self.sess_dir, 'capture.jsonl'))
        env.insert('VKCAP_DUMP_BUFFERS', '1')
        env.insert('VKCAP_DUMP_DIR', self.sess_dir)
        if self.driver_combo.currentIndex() == 1:
            env.insert('VK_DRIVER_FILES', LVP_ICD)
        if self.debug_chk.isChecked():
            env.insert('VKCAP_DEBUG', '1')

        self.proc = QProcess(self)
        self.proc.setProgram('/bin/sh')
        self.proc.setArguments(['-c', cmd])
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.SeparateChannels)
        self.proc.readyReadStandardOutput.connect(
            lambda: self._log_stream(self.proc.readAllStandardOutput()))
        self.proc.readyReadStandardError.connect(
            lambda: self._log_stream(self.proc.readAllStandardError()))
        self.proc.finished.connect(self._on_finished)
        self.proc_name = shlex.split(cmd)[0]
        self.log.setPlainText('')
        self.append_log('$ %s\n' % cmd)
        self.result_label.setText('')
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.rip_btn.setEnabled(False)
        self.proc.start()
        self.append_log('--- capture started (vkcap layer active) ---\n')

    def stop_capture(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.terminate()
            self.append_log('--- terminate sent ---\n')

    def _on_finished(self, code=-1, _status=None):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.rip_btn.setEnabled(True)
        self.append_log('--- process exited with code %s ---\n' % code)
        self.update_stats()

    def _log_stream(self, ba):
        try:
            self.append_log(bytes(ba).decode('utf-8', 'replace'))
        except Exception:
            pass

    def append_log(self, text):
        c = self.log.textCursor()
        c.movePosition(QTextCursor.MoveOperation.End)
        self.log.setTextCursor(c)
        self.log.insertPlainText(text)

    # -------------------------------------------------------------- stats
    def update_stats(self):
        if not self.sess_dir or not os.path.isdir(self.sess_dir):
            return
        d = self.sess_dir
        cap = os.path.join(d, 'capture.jsonl')
        n_draws = n_dumped = 0
        if os.path.exists(cap):
            try:
                with open(cap) as f:
                    for line in f:
                        if '"draw' in line:
                            n_draws += 1
                        elif '"dumped"' in line:
                            n_dumped += 1
            except OSError:
                pass
        bins = [x for x in os.listdir(d) if x.endswith('.bin')]
        total = sum(os.path.getsize(os.path.join(d, x)) for x in bins)
        running = self.proc and self.proc.state() != QProcess.NotRunning
        state = 'RECORDING' if running else 'idle'
        self.stats_label.setText(
            'capture [%s]: %d draw events, %d buffer dumps, %d files, %.1f KB'
            % (state, n_draws, n_dumped, len(bins), total / 1024.0))

    def _check_shot_request(self):
        req = '/tmp/rippergui_shot.req'
        if not os.path.exists(req):
            return
        try:
            out = open(req).read().strip() or '/tmp/ripper_gui_shot.png'
            pix = self.grab()
            if not pix.isNull():
                pix.save(out)
                self.statusBar().showMessage('self-screenshot saved: %s' % out, 5000)
        finally:
            try:
                os.remove(req)
            except OSError:
                pass

    # ---------------------------------------------------------------- rip
    def rip_now(self):
        if not self.sess_dir:
            return
        self.result_label.setText('ripping...')
        self.result_label.setObjectName('hint')
        out_nr = os.path.join(self.sess_dir, 'ripped.nr')
        out_obj = os.path.join(self.sess_dir, 'ripped.obj')
        self._rip_out = []
        args = [VKRIP, self.sess_dir, '-o', out_nr, '--verify']
        if self.chk_obj.isChecked():
            args += ['--obj', out_obj]
        if self.chk_gltf.isChecked():
            args += ['--gltf', os.path.splitext(out_nr)[0] + '.gltf']
        if self.chk_fbx.isChecked():
            args += ['--fbx', os.path.splitext(out_nr)[0] + '.fbx']
        lay = self.layout_edit.text().strip()
        if lay:
            args += ['--layout', lay]
        self._rip_proc = QProcess(self)
        self._rip_proc.setProgram(sys.executable or 'python3')
        self._rip_proc.setArguments(args)
        self._rip_proc.setProcessChannelMode(QProcess.SeparateChannels)
        self._rip_proc.readyReadStandardOutput.connect(self._rip_stdout)
        self._rip_proc.readyReadStandardError.connect(
            lambda: self._log_stream(self._rip_proc.readAllStandardError()))
        self._rip_proc.finished.connect(
            lambda code, _s=None: self._rip_done(code, out_nr, out_obj))
        self._rip_proc.start()

    def _rip_stdout(self):
        b = self._rip_proc.readAllStandardOutput()
        self._rip_out.append(bytes(b).decode('utf-8', 'replace'))
        self._log_stream(b)

    def _rip_done(self, code, out_nr, out_obj):
        if code == 0 and os.path.exists(out_nr):
            txt = ''.join(getattr(self, '_rip_out', []))
            extra = []
            for line in txt.splitlines():
                ls = line.strip()
                if ls.startswith(('dedup:', 'materialized', 'wrote ',
                                  '[verify]')):
                    extra.append(ls)
            sizes = []
            for name in sorted(os.listdir(self.sess_dir)):
                if name.startswith('ripped.'):
                    sizes.append('%s %.0fKB' % (
                        name, os.path.getsize(
                            os.path.join(self.sess_dir, name)) / 1024.0))
            self.result_label.setText(
                'RIPPED + verified by the official NinjaRipper parser\n'
                + ' | '.join(sizes) + '\n' + '\n'.join(extra[:6]))
            self.result_label.setObjectName('ok')
            self.open_btn.setEnabled(True)
        else:
            self.result_label.setText('rip failed (exit %s) - see log' % code)
            self.result_label.setObjectName('bad')
        # force style re-evaluation
        self.result_label.style().unpolish(self.result_label)
        self.result_label.style().polish(self.result_label)

    def install_implicit(self):
        script = os.path.join(POC, 'install_implicit.sh')
        if not os.path.exists(script):
            self.result_label.setText('install_implicit.sh not found')
            self.result_label.setObjectName('bad')
            return
        r = subprocess.run(['sh', script], capture_output=True, text=True)
        ok = r.returncode == 0
        self.result_label.setText(
            ('implicit layer installed: ' if ok else 'install failed: ')
            + (r.stdout or r.stderr).strip()[-200:])
        self.result_label.setObjectName('ok' if ok else 'bad')
        self.result_label.style().unpolish(self.result_label)
        self.result_label.style().polish(self.result_label)

    def open_folder(self):
        if self.sess_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.sess_dir))


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    w = RipperGUI()
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
