"""log.py: JSON Lines records, the ESIMTM_HOME override, rotation at a size limit."""

import json

from esimtm.log import FILE_NAME, ActionLog, log_dir


def test_location_from_env(tmp_path):
    assert log_dir({"ESIMTM_HOME": str(tmp_path)}) == tmp_path
    assert log_dir({"HOME": "/home/u"}).as_posix() == "/home/u/.esim-tm"


def test_write_and_read(tmp_path):
    log = ActionLog(tmp_path / "d", clock=lambda: "T")
    path = log.write({"argv": ["status"], "exit_code": 0})
    assert path.name == FILE_NAME
    assert json.loads(path.read_text()) == {"argv": ["status"], "exit_code": 0, "ts": "T"}
    log.write({"argv": ["doctor"]})
    assert [r["argv"] for r in log.read()] == [["status"], ["doctor"]]
    assert [r["argv"] for r in log.read(1)] == [["doctor"]]


def test_rotation_keeps_three_files(tmp_path):
    log = ActionLog(tmp_path, max_bytes=50, clock=lambda: "T")
    for i in range(6):
        log.write({"n": i, "pad": "x" * 40})
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == [FILE_NAME, f"{FILE_NAME}.1", f"{FILE_NAME}.2"]
    assert [r["n"] for r in log.read()] == [3, 4, 5]  # older ones were dropped


def test_corrupt_lines_are_skipped(tmp_path):
    (tmp_path / FILE_NAME).write_text('{"n": 1}\nnot json\n{"n": 2}\n')
    assert [r["n"] for r in ActionLog(tmp_path).read()] == [1, 2]
    assert ActionLog(tmp_path / "none").read() == []


def test_for_env_and_real_clock(tmp_path):
    log = ActionLog.for_env({"ESIMTM_HOME": str(tmp_path)})
    log.write({"x": 1})
    ts = log.read()[0]["ts"]
    assert ts.endswith("Z") and len(ts) == 20
