#!/usr/bin/env python3
"""
test_gui.py - headless end-to-end test + screenshot for ripper_gui.

Runs the GUI offscreen: launches vkcap_rec_test under capture (the "game"
stand-in), waits for it to finish, rips via vkrip with --verify, then grabs
a screenshot to gui_preview.png.

Usage: python3 test_gui.py
"""
import os
import sys
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication

from ripper_gui import VKCAP_DIR, RipperGUI


def wait_proc(proc, timeout=90):
    deadline = time.time() + timeout
    while proc is not None and proc.state() != QProcess.NotRunning \
            and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.05)
    return proc is not None and proc.state() == QProcess.NotRunning


def main():
    app = QApplication(sys.argv)
    w = RipperGUI()
    w.show()
    app.processEvents()

    target = os.path.join(VKCAP_DIR, 'vkcap_rec_test')
    assert os.path.exists(target), 'build vkcap first: sh %s/build.sh' % VKCAP_DIR
    w.cmd_edit.setText(target)
    w.refresh_procs()
    app.processEvents()
    print('process tree rows:', w.tree.topLevelItemCount())

    print('--- starting capture ---')
    w.start_capture()
    assert wait_proc(w.proc), 'target process did not finish in time'
    w.update_stats()
    print('stats:', w.stats_label.text())

    print('--- ripping ---')
    w.rip_now()
    rip = getattr(w, '_rip_proc', None)
    assert wait_proc(rip, timeout=120), 'rip did not finish in time'
    app.processEvents()
    print('result:', w.result_label.text())

    sess = w.sess_dir
    print('session dir:', sess)
    for f in sorted(os.listdir(sess)):
        print('   %-28s %8d bytes' % (f, os.path.getsize(os.path.join(sess, f))))

    out_png = os.path.join(HERE, 'gui_preview.png')
    pix = w.grab()
    assert not pix.isNull(), 'empty screenshot'
    pix.save(out_png)
    print('screenshot:', out_png)

    ok = ('RIPPED' in w.result_label.text()
          and 'draw events' in w.stats_label.text())
    print('GUI E2E:', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
