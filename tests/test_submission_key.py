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


PUBLIC_KEY = "-----BEGIN PGP PUBLIC KEY BLOCK-----"

# The tests of the export replace subprocess.run, to check the unmounting
real_run = subprocess.run


class FakeVault:
    """A 'vault' qube that runs the commands on this machine"""

    name = "vault"

    def __init__(self, selected_folder: bytes) -> None:
        self.selected_folder = selected_folder
        self.users: list[str] = []

    def run_service_for_stdio(self, service: str) -> tuple[bytes, bytes]:
        assert service == "qubes.SelectDirectory"
        return self.selected_folder + b"\n", b""

    def run(self, command: str, input: bytes = b"", user: str = "user") -> tuple[bytes, bytes]:
        self.users.append(user)
        process = real_run(["sh", "-c", command], input=input, capture_output=True, check=True)
        return process.stdout, process.stderr


@pytest.fixture
def usb(tmp_path: Path) -> Path:
    """The folder where the USB drive is mounted in the fake vault"""
    path = tmp_path / "run/media/user/USB DISK"
    path.mkdir(parents=True)
    return path


@pytest.fixture
def vault(usb: Path) -> FakeVault:
    return FakeVault(bytes(usb))


@pytest.fixture
def script(
    load_non_standard_module: Callable, mocker: MockerFixture, tmp_path: Path, vault: FakeVault
) -> ModuleType:
    """The script, with a public key to export and the unmounting of the USB drive mocked"""
    script = load_non_standard_module(SCRIPT_PATH)
    script.DOM0_PUB_KEY_PATH = tmp_path / "sd-journalist.pub"
    script.DOM0_PUB_KEY_PATH.write_text(PUBLIC_KEY)
    script.USB_MOUNT_DIRS = (f"{tmp_path}/run/media/",)
    mocker.patch.object(script.subprocess, "run")
    return script


def test_exports_to_usb_path_with_space(script: ModuleType, usb: Path, vault: FakeVault) -> None:
    script.copy_pub_key_to_usb(vault, overwrite=False)
    assert [path.name for path in usb.iterdir()] == ["SecureDrop.asc"]
    assert (usb / "SecureDrop.asc").read_text() == PUBLIC_KEY
    unmount_command = script.subprocess.run.call_args.args[0][-1]
    assert shlex.quote(str(usb)) in unmount_command


def test_export_to_usb_refuses_overwrite(script: ModuleType, usb: Path, vault: FakeVault) -> None:
    (usb / "SecureDrop.asc").write_text("old key")
    with pytest.raises(script.SubmissionKeyException, match="already exists"):
        script.copy_pub_key_to_usb(vault, overwrite=False)
    assert (usb / "SecureDrop.asc").read_text() == "old key"

    script.copy_pub_key_to_usb(vault, overwrite=True)
    assert (usb / "SecureDrop.asc").read_text() == PUBLIC_KEY


@pytest.mark.parametrize("target_exists", [True, False], ids=["existing", "dangling"])
def test_export_to_usb_replaces_symlink(
    script: ModuleType, usb: Path, vault: FakeVault, tmp_path: Path, target_exists: bool
) -> None:
    """A symlink on the USB drive must not decide which file in the vault is written"""
    vault_file = tmp_path / "vault_file"
    if target_exists:
        vault_file.write_text("secret")
    (usb / "SecureDrop.asc").symlink_to(vault_file)

    with pytest.raises(script.SubmissionKeyException, match="already exists"):
        script.copy_pub_key_to_usb(vault, overwrite=False)
    assert vault_file.exists() == target_exists

    script.copy_pub_key_to_usb(vault, overwrite=True)
    assert not (usb / "SecureDrop.asc").is_symlink()
    assert (usb / "SecureDrop.asc").read_text() == PUBLIC_KEY
    assert vault_file.exists() == target_exists
    if target_exists:
        assert vault_file.read_text() == "secret"


@pytest.mark.parametrize("folder", ["symlink", "../../../../vault_folder"])
def test_refuses_folder_outside_usb(
    script: ModuleType, usb: Path, tmp_path: Path, mocker: MockerFixture, folder: str
) -> None:
    prompt = mocker.patch("builtins.input", return_value="n")
    (tmp_path / "vault_folder").mkdir()
    (usb / "symlink").symlink_to(tmp_path / "vault_folder")
    with pytest.raises(script.SubmissionKeyException, match="cancelled"):
        script.copy_pub_key_to_usb(FakeVault(bytes(usb / folder)), overwrite=False)
    prompt.assert_called_once()
    assert list((tmp_path / "vault_folder").iterdir()) == []


def test_export_to_usb_only_uses_root_if_needed(
    script: ModuleType, usb: Path, vault: FakeVault
) -> None:
    script.copy_pub_key_to_usb(vault, overwrite=False)
    assert set(vault.users) == {"user"}

    usb.chmod(0o500)
    try:
        # "root" can't write here either, as the fake vault doesn't change the user
        with pytest.raises(script.SubmissionKeyException, match="Failed to save"):
            script.copy_pub_key_to_usb(vault, overwrite=True)
    finally:
        usb.chmod(0o700)
    assert "root" in vault.users


@pytest.mark.parametrize(
    "path",
    [b"/run/media/user/CL\xc3\x89", b"/run/media/user/USB\x1b[2J"],
    ids=["non-ascii", "control-character"],
)
def test_refuses_usb_path_outside_printable_ascii(
    script: ModuleType,
    vault: FakeVault,
    mocker: MockerFixture,
    capsys: pytest.CaptureFixture[str],
    path: bytes,
) -> None:
    prompt = mocker.patch("builtins.input", return_value="n")
    vault.selected_folder = path
    with pytest.raises(script.SubmissionKeyException):
        script.copy_pub_key_to_usb(vault, overwrite=False)
    prompt.assert_not_called()
    assert vault.users == []
    assert "\x1b" not in capsys.readouterr().out
