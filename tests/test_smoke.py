import pytest

import esimtm
from esimtm.cli import main


def test_package_imports():
    assert esimtm.__name__ == "esimtm"


def test_version():
    assert esimtm.__version__ == "0.1.0"


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == "esimtm 0.1.0"


def test_no_command_prints_help(capsys):
    assert main([]) == 0
    assert "usage: esimtm" in capsys.readouterr().out
