import json
import shlex
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pytest_mock import MockerFixture

from securedrop_manage.products import Product

SCRIPT_PATH = Path(__file__).parent.parent / "files/securedrop-submission-key.py"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A mock home directory, which the script's config paths are relative to"""
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def run_main(
    load_non_standard_module: Callable, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
) -> Callable:
    """Load the python RPC server module from its non-standard path"""
    generate_submission_key = load_non_standard_module(SCRIPT_PATH)
    mocker.patch.object(
        generate_submission_key, "get_installed_product", return_value=Product.JOURNALIST
    )

    def run(*args: Any) -> None:
        monkeypatch.setattr(sys, "argv", ["securedrop-submission-key", *args])
        generate_submission_key.main()

    return run


def test_generates_key(home: Path, run_main: Callable) -> None:
    run_main("generate", "Placeholder Org")
    config_dir = home / ".config/securedrop-manage"
    secret_key = (config_dir / "sd-journalist.sec").read_text()
    public_key = (config_dir / "sd-journalist.pub").read_text()
    config = json.loads((config_dir / "config.json").read_text())

    assert secret_key.startswith("-----BEGIN PGP PRIVATE KEY BLOCK-----")
    assert public_key.startswith("-----BEGIN PGP PUBLIC KEY BLOCK-----")
    assert (config_dir / "sd-journalist.sec").stat().st_mode & 0o777 == 0o600

    output = subprocess.check_output(
        ["gpg", "--batch", "--with-colons", "--show-keys"], input=public_key, text=True
    )
    records = [line.split(":") for line in output.splitlines()]
    assert config == {"submission_key_fpr": next(r[9] for r in records if r[0] == "fpr")}
    assert [r[9] for r in records if r[0] == "uid"] == [
        "SecureDrop ([Placeholder Org] SecureDrop Submission Key)"
    ]


def test_updates_existing_config(home: Path, run_main: Callable) -> None:
    config_dir = home / ".config/securedrop-manage"
    config_dir.mkdir(parents=True)
    (config_dir / "config.json").write_text(json.dumps({"environment": "prod"}))
    run_main("generate", "Placeholder Org")
    config = json.loads((config_dir / "config.json").read_text())
    assert config.keys() == {"environment", "submission_key_fpr"}
    assert config["environment"] == "prod"


def test_refuses_overwrite(home: Path, run_main: Callable) -> None:
    config_dir = home / ".config/securedrop-manage"
    config_dir.mkdir(parents=True)
    (config_dir / "sd-journalist.sec").write_text("existing")
    with pytest.raises(SystemExit):
        run_main("generate", "Placeholder Org")
    assert (config_dir / "sd-journalist.sec").read_text() == "existing"
    assert not (config_dir / "config.json").exists()


@pytest.fixture
def script(load_non_standard_module: Callable, mocker: MockerFixture) -> ModuleType:
    """The script, with the copy to the USB drive and its unmounting mocked"""
    script = load_non_standard_module(SCRIPT_PATH)
    mocker.patch.object(script, "copy_file_to_qube")
    mocker.patch.object(script.subprocess, "run")
    return script


def test_exports_to_usb_path_with_space(script: ModuleType, mocker: MockerFixture) -> None:
    mocker.patch("builtins.input", return_value="n")
    vault = mocker.Mock()
    vault.run_service_for_stdio.return_value = (b"/run/media/user/USB DISK\n", b"")
    script.copy_pub_key_to_usb(vault, overwrite=False)
    target_path = script.copy_file_to_qube.call_args.kwargs["target_path"]
    assert shlex.split(target_path) == ["/run/media/user/USB DISK/SecureDrop.asc"]


@pytest.mark.parametrize(
    "path",
    [b"/run/media/user/CL\xc3\x89\n", b"/run/media/user/USB\x1b[2J\n"],
    ids=["non-ascii", "control-character"],
)
def test_refuses_usb_path_outside_printable_ascii(
    script: ModuleType, mocker: MockerFixture, capsys: pytest.CaptureFixture[str], path: bytes
) -> None:
    prompt = mocker.patch("builtins.input", return_value="n")
    vault = mocker.Mock()
    vault.run_service_for_stdio.return_value = (path, b"")
    with pytest.raises(script.SubmissionKeyException):
        script.copy_pub_key_to_usb(vault, overwrite=False)
    prompt.assert_not_called()
    script.copy_file_to_qube.assert_not_called()
    assert "\x1b" not in capsys.readouterr().out
