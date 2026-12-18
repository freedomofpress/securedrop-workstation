import dataclasses
import json
import os
import re
import time
from collections.abc import Generator
from pathlib import Path
from types import EllipsisType
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
import qubesadmin
from qubesadmin.app import VMCollection
from qubesadmin.tests.mock_app import MockQube, QubesTestWrapper

from securedrop_manage import main as manage
from securedrop_manage import tails_import, usb
from tests.base import (
    ADMIN_VMS,
    CURRENT_SD_FEDORA_DVM,
    JOURNALIST_VMS,
    SD_TEMPLATE_BASE,
)
from tests.markers import needs_dom0, needs_journalist

if TYPE_CHECKING:
    from qubesadmin.vm import QubesVM


@pytest.fixture
def template_upgrades_available(mocker: Any) -> None:
    """
    Pretend that there are template upgrades available
    """
    mocker.patch.object(
        manage.template_upgrade_handler, "template_upgrades_skipped", return_value=False
    )


@pytest.fixture
def cleanup_prohibit_start() -> Generator:
    """
    Ensure cleanup in case of a test failure when testing with prohibit-start feature
    """
    yield
    for qube in qubesadmin.Qubes().domains:
        if qube.features.get("prohibit-start") == "disabled during set up":
            del qube.features["prohibit-start"]


@pytest.fixture
def suppress_policies() -> Generator:
    """
    Temporarily suppress SDW RPC services to prevent qube startup

    Qrexec services have the ability to start a qube. This may create
    race-conditions during a VM startup.

    NOTE: this might be https://github.com/freedomofpress/securedrop-workstation/issues/1751
    """

    policy_path = "/run/qubes/policy.d/20-sdw-override.policy"

    with open(policy_path, "w") as policy_f:
        policy_f.write(
            "securedrop.Log           *  @tag:sd-journalist    sd-log    deny        notify=no\n"
            "securedrop.GetSecretKeys *  sd-gpg                dom0      deny        notify=no\n"
            "securedrop.Proxy         *  sd-app                sd-proxy  deny        notify=no\n"
        )
    yield
    os.unlink(policy_path)


@pytest.fixture
def mock_product() -> MagicMock:
    """
    Mocked product, with a tag no real qube has
    """
    return MagicMock(tag="sd-test-product")


@pytest.fixture
def mock_qubes_app(mocker: Any, mock_product: MagicMock) -> QubesTestWrapper:
    """
    Simulate a qubesadmin.Qubes() object called by securedrop_manage
    """

    class MockQubesWorkstation(QubesTestWrapper):
        def __init__(self) -> None:
            super().__init__()

            # 1. A few SD-specific qubes
            sd_templates = [
                MockQube(
                    name="sd-debian-template-1",
                    qapp=self,
                    klass="TemplateVM",
                    netvm="",
                ),
                MockQube(
                    name="sd-debian-template-2",
                    qapp=self,
                    klass="TemplateVM",
                    netvm="",
                ),
            ]
            sd_app_qubes = [
                MockQube("sd-qube-1", self, template=sd_templates[0]),
                MockQube("sd-qube-2", self, template=sd_templates[1]),
            ]

            sd_disposables = [
                MockQube("sd-disp-1", self, klass="DisposableVM", template=sd_app_qubes[0]),
                MockQube("sd-disp-2", self, klass="DisposableVM", template=sd_app_qubes[1]),
            ]

            # Some default system qubes
            default_template = MockQube(
                name="default-template",
                qapp=self,
                klass="TemplateVM",
                netvm="",
            )
            default_app_qube = MockQube(
                name="default-qube",
                qapp=self,
                template=default_template,
                netvm="sys-firewall",
            )
            default_disp = MockQube(
                name="default-disp",
                qapp=self,
                template=default_app_qube,
                netvm="",
            )

            self.update_vm_calls()

            # Populate some expected qubesd queries

            # Report these with the SD tag
            for qube in sd_templates + sd_app_qubes + sd_disposables:
                self.expected_calls[(qube.name, "admin.vm.tag.Get", mock_product.tag, None)] = (
                    b"0\x001"
                )

            # Report these without the SD tag (if asked)
            for qube in [self.domains["dom0"], default_template, default_app_qube, default_disp]:
                self.expected_calls[(qube.name, "admin.vm.tag.Get", mock_product.tag, None)] = (
                    b"0\x000"
                )

    mock_qubes_app = MockQubesWorkstation()

    # Patch "Qubes()" to allow tests to run on this fake mock
    mocker.patch.object(manage, "Qubes", return_value=mock_qubes_app)

    # yield the mock to allow for further modifications in tests
    return mock_qubes_app


@needs_journalist
def test_is_managed() -> None:
    assert manage.is_managed("sd-app")


@pytest.fixture
def let_sd_viewer_preloads_settle(all_vms: VMCollection) -> Any:
    """
    Wait for preloaded qubes to be fully settled before next test

    The way to set preloaded disposables in Qubes (preload-dispvm-max feature)
    is non-blocking. This means that disposables may still be in the process
    of being created. This teardown makes sure they are ready for the next
    test (assumed sequential).
    """
    yield

    all_vms.refresh_cache(force=True)
    max_preloads = int(all_vms["dom0"].features["preload-dispvm-max"])
    expected_preload_names = set(all_vms["sd-viewer"].features.get("preload-dispvm", "").split())

    # OpenQA takes much longer to start/stop qubes
    timeout = 90 if os.environ.get("CI") else 30

    for attempt in range(timeout):
        all_vms.refresh_cache(force=True)

        # Preload completeness needs multiple conditions to be true
        ready_preloads = [
            p
            for p in all_vms["sd-viewer"].appvms
            if p.is_running()
            and p.features.get("preload-dispvm-completed", "") != ""
            and getattr(p, "is_preload")
            and p.name in expected_preload_names  # ignore "zombie" preloads (qubes-issues#11129)
        ]
        if len(ready_preloads) == max_preloads:
            return

        time.sleep(1)

    pytest.fail("Failed to clean up preloaded disposables")


@pytest.mark.run_alone  # Otherwise it would interfere in parallel tests
@pytest.mark.provisioning
@needs_journalist
def test_suppress_preloaded_disposables(let_sd_viewer_preloads_settle: Any) -> None:
    def get_preloaded_qubes() -> list["QubesVM"]:
        return list(filter(lambda q: getattr(q, "is_preload", False), app.domains))

    app = qubesadmin.Qubes()

    # Save num of preloaded disposables
    old_preload_dispvm_max = int(app.domains["dom0"].features["preload-dispvm-max"])
    old_preload_disposables = get_preloaded_qubes()
    assert old_preload_dispvm_max == len(old_preload_disposables) != 0

    with manage.suppress_preloaded_disposables():
        app.domains.refresh_cache(force=True)

        # Ensure set back to 0 during contextual execution
        assert int(app.domains["dom0"].features["preload-dispvm-max"]) == 0

        # No preloaded disposables remain
        assert len(get_preloaded_qubes()) == 0

    # Value is set back to previous one
    app.domains.refresh_cache(force=True)
    new_preload_dispvm_max = int(app.domains["dom0"].features["preload-dispvm-max"])
    new_preload_disposables = get_preloaded_qubes()
    assert new_preload_disposables != old_preload_disposables
    assert new_preload_dispvm_max == int(app.domains["dom0"].features["preload-dispvm-max"])


@needs_dom0
class TestTemplateUpgradesAvailable:
    @pytest.mark.run_alone  # Otherwise it would interfere in parallel tests
    @pytest.mark.parametrize(
        ("product", "some_product_qube", "needs_fixtures"),
        [
            (manage.Product.JOURNALIST, "sd-proxy", ["needs_journalist"]),
            (manage.Product.ADMIN, "sd-admin", ["needs_admin"]),
            (manage.Product.ALL, "sd-proxy", ["needs_journalist", "needs_admin"]),
        ],
    )
    def test_template_upgrade_handler(
        self,
        template_upgrades_available: None,
        suppress_policies: None,
        cleanup_prohibit_start: None,
        product: manage.Product,
        some_product_qube: str,
        needs_fixtures: list[str],
        request: pytest.FixtureRequest,
    ) -> None:
        # Skip if the product isn't installed
        for needs_fixture in needs_fixtures:
            request.getfixturevalue(needs_fixture)

        # Start with an SDW qube
        app = qubesadmin.Qubes()
        qube = app.domains[some_product_qube]
        if qube.is_halted():
            qube.start()

        with manage.template_upgrade_handler(product):
            # SDW qubes should have all be shut down
            assert qube.is_halted()

            # And they can no longer be started
            with pytest.raises(qubesadmin.exc.QubesException) as exc_info:
                qube.start()
            assert "Qube start is prohibited" in str(exc_info.value)

        # sd-proxy should start just fine (startup has been re-enabled)
        qube.start()

        # Shut down sd-proxy so it doesn't start sd-log through 'securedrop.Log'
        # after test finishes
        qube.shutdown()

    @pytest.mark.parametrize(
        ("template_ver", "expected_ver", "should_upgrades_be_skipped"),
        [
            ("11", "13", False),  # Version jump
            ("12", "13", False),  # Regular version bump
            ("13", "13", True),  # Same version; no upgrade needed
        ],
    )
    def test_template_upgrades_skipped(
        self,
        template_ver: str,
        expected_ver: str,
        should_upgrades_be_skipped: bool,
        mock_qubes_app: QubesTestWrapper,
        mock_product: MagicMock,
        mocker: Any,
    ) -> None:
        # Patch securedrop-manage to expect a certain Debian version
        mocker.patch.object(manage, "DEBIAN_VERSION", expected_ver)

        # Make templates return report a specific 'os-version' without
        # actually messing with the system
        for qube in mock_qubes_app.domains:
            if qube.klass == "TemplateVM" and mock_product.tag in qube.tags:
                mock_qubes_app.expected_calls[
                    (qube.name, "admin.vm.feature.Get", "os-version", None)
                ] = b"0\x00" + template_ver.encode()

        upgrade_handler = manage.template_upgrade_handler(mock_product)
        assert upgrade_handler.template_upgrades_skipped() == should_upgrades_be_skipped


def test_legacy_config_is_migrated(tmp_path: Path) -> None:
    CONFIG_PATH: Path = tmp_path / "new_config"
    LEGACY_CONFIG_PATH: Path = tmp_path / "old_config"

    CONFIG_PATH.mkdir()
    LEGACY_CONFIG_PATH.mkdir()

    config_file: Path = LEGACY_CONFIG_PATH / "config.json"
    key_file: Path = LEGACY_CONFIG_PATH / "sd-journalist.sec"
    dummy_file: Path = LEGACY_CONFIG_PATH / "nocopy.txt"

    new_config_file: Path = CONFIG_PATH / "config.json"
    new_key_file: Path = CONFIG_PATH / "sd-journalist.sec"
    new_dummy_file: Path = CONFIG_PATH / "nocopy.txt"

    for source_file in [config_file, key_file, dummy_file]:
        source_file.write_text(str(source_file))

    manage.move_legacy_config(LEGACY_CONFIG_PATH, CONFIG_PATH)

    # config files should be moved
    for source_file in [config_file, key_file]:
        assert not source_file.exists()

    # other files should not be moved
    assert dummy_file.exists()

    # only the config files should be present in new location
    for source_file in [new_config_file, new_key_file]:
        assert source_file.exists()

    # other files should not be moved
    assert not new_dummy_file.exists()


@pytest.mark.parametrize(
    ("installed", "argv", "expected"),
    [
        # only one product installed, --target defaults to it
        (manage.Product.JOURNALIST, ["apply"], manage.Product.JOURNALIST),
        (manage.Product.ADMIN, ["apply"], manage.Product.ADMIN),
        (
            manage.Product.JOURNALIST,
            ["apply", "--target", "journalist"],
            manage.Product.JOURNALIST,
        ),
        # only one product installed, --target all means just that product
        (manage.Product.JOURNALIST, ["apply", "--target", "all"], manage.Product.JOURNALIST),
        (manage.Product.ADMIN, ["apply", "--target", "all"], manage.Product.ADMIN),
        # both installed, --target must be explicit
        (manage.Product.ALL, ["apply", "--target", "journalist"], manage.Product.JOURNALIST),
        (manage.Product.ALL, ["apply", "--target", "admin"], manage.Product.ADMIN),
        (manage.Product.ALL, ["apply", "--target", "all"], manage.Product.ALL),
    ],
)
def test_parse_args_target(
    mocker: Any,
    monkeypatch: pytest.MonkeyPatch,
    installed: "manage.Product",
    argv: list[str],
    expected: "manage.Product",
) -> None:
    mocker.patch.object(manage, "get_installed_product", return_value=installed)
    monkeypatch.setattr("sys.argv", ["securedrop-manage", *argv])
    args = manage.parse_args()
    assert args.product is expected


@pytest.mark.parametrize(
    ("installed", "argv"),
    [
        # both installed, but no --target given
        (manage.Product.ALL, ["apply"]),
        # --target for a product that isn't installed
        (manage.Product.JOURNALIST, ["apply", "--target", "admin"]),
        (manage.Product.ADMIN, ["apply", "--target", "journalist"]),
    ],
)
def test_parse_args_target_invalid(
    mocker: Any, monkeypatch: pytest.MonkeyPatch, installed: "manage.Product", argv: list[str]
) -> None:
    mocker.patch.object(manage, "get_installed_product", return_value=installed)
    monkeypatch.setattr("sys.argv", ["securedrop-manage", *argv])
    with pytest.raises(SystemExit):
        manage.parse_args()


@pytest.fixture
def fake_qubes(tmp_path: Path, mocker: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """
    Stand in for vault and sd-admin with local directories: a fake qvm-run on PATH runs
    the command locally, and the paths on both ends point into tmp_path.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    qvm_run = bin_dir / "qvm-run"
    # qvm-run [--pass-io] <vm> <command>...
    qvm_run.write_text(
        '#!/bin/sh\nwhile [ "${1#-}" != "$1" ]; do shift; done\nshift\nexec sh -c "$*"\n'
    )
    qvm_run.chmod(0o755)
    # shipped in sd-admin by securedrop-admin-qubes; record how it's called
    set_site_specific = bin_dir / tails_import.SET_SITE_SPECIFIC
    set_site_specific_log = tmp_path / "set-site-specific.log"
    set_site_specific.write_text(f'#!/bin/sh\necho "$@" >> "{set_site_specific_log}"\n')
    set_site_specific.chmod(0o755)
    # don't wait on the host's systemd
    systemctl = bin_dir / "systemctl"
    systemctl.write_text("#!/bin/sh\nexit 0\n")
    systemctl.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    usb = tmp_path / "TailsData/securedrop-admin"
    usb_ssh = tmp_path / "TailsData/openssh-client"
    sd_admin = tmp_path / "sd-admin/.config/securedrop-admin"
    sd_admin_ssh = tmp_path / "sd-admin/.ssh"
    staging = tmp_path / "sd-admin/.securedrop-admin-import"
    usb.mkdir(parents=True)
    usb_ssh.mkdir()
    (usb_ssh / "id_rsa").write_text("private\n")
    (usb_ssh / "id_rsa.pub").write_text("public\n")
    sd_admin.parent.mkdir(parents=True)
    usb_persistent = tmp_path / "TailsData/Persistent"
    usb_persistent.mkdir()
    # sd-admin-vault and sd-journalist-vault, each with its blank template
    kdbx_vaults = {}
    for attribute in ("ADMIN_KEEPASSXC_VAULT", "JOURNALIST_KEEPASSXC_VAULT"):
        vault = getattr(tails_import, attribute)
        template = tmp_path / vault.vm / "template.kdbx"
        template.parent.mkdir()
        template.write_text(f"blank {vault.vm} template\n")
        kdbx_vaults[vault.vm] = dataclasses.replace(
            vault,
            path=str(tmp_path / vault.vm / "Persistent" / Path(vault.path).name),
            template=str(template),
        )
        mocker.patch.object(tails_import, attribute, kdbx_vaults[vault.vm])
    vault_kdbx = Path(kdbx_vaults[tails_import.SD_ADMIN_VAULT_VM].path)
    vault_kdbx_template = Path(kdbx_vaults[tails_import.SD_ADMIN_VAULT_VM].template)
    journalist_kdbx = Path(kdbx_vaults[tails_import.SD_JOURNALIST_VAULT_VM].path)
    mocker.patch.object(tails_import, "TAILS_PERSISTENT_PATH", usb_persistent)
    mocker.patch.object(tails_import, "TAILS_KEEPASSXC_PATH", usb_persistent / "Passwords.kdbx")
    mocker.patch.object(tails_import, "TAILS_GIT_CHECKOUT_PATH", usb_persistent / "securedrop")
    mocker.patch.object(
        tails_import,
        "TAILS_GIT_SITE_SPECIFIC",
        usb_persistent / "securedrop/install_files/ansible-base/group_vars/all/site-specific",
    )
    mocker.patch.object(tails_import, "TAILS_ADMIN_CONFIG_PATH", usb)
    mocker.patch.object(tails_import, "TAILS_SSH_PATH", usb_ssh)
    mocker.patch.object(tails_import, "SD_ADMIN_CONFIG_PATH", str(sd_admin))
    mocker.patch.object(tails_import, "SD_ADMIN_SSH_PATH", str(sd_admin_ssh))
    mocker.patch.object(tails_import, "SD_ADMIN_STAGING_PATH", str(staging))
    mocker.patch.object(tails_import, "Qubes").return_value.domains = [
        tails_import.SD_ADMIN_VM,
        tails_import.SD_ADMIN_VAULT_VM,
        tails_import.SD_JOURNALIST_VAULT_VM,
        "vault",
    ]
    return {
        "usb": usb,
        "usb_ssh": usb_ssh,
        "sd_admin": sd_admin,
        "sd_admin_ssh": sd_admin_ssh,
        "staging": staging,
        "set_site_specific": set_site_specific,
        "set_site_specific_log": set_site_specific_log,
        "usb_persistent": usb_persistent,
        "vault_kdbx": vault_kdbx,
        "vault_kdbx_template": vault_kdbx_template,
        "journalist_kdbx": journalist_kdbx,
    }


def _start_vault_is_skipped(mocker: Any) -> None:
    # qvm-start vault is fire-and-forget; don't try to run it
    real_popen = tails_import.subprocess.Popen

    def popen(args: list[str], **kwargs: Any) -> Any:
        if args[0] == "qvm-start":
            return mocker.Mock()
        return real_popen(args, **kwargs)

    mocker.patch.object(tails_import.subprocess, "Popen", side_effect=popen)


class TestImportFromTailsAdmin:
    @pytest.fixture(autouse=True)
    def _admin_installed(self, mocker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        mocker.patch.object(manage.os, "geteuid", return_value=1000)
        mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.ADMIN)
        monkeypatch.setattr("sys.argv", ["securedrop-manage", "import", "--from", "tails"])

    def test_validates_before_import(self, mocker: Any) -> None:
        calls = mocker.Mock()
        mocker.patch.object(manage, "validate_config", calls.validate_config)
        mocker.patch.object(manage, "import_admin_config", calls.import_admin_config)

        manage.main()

        assert calls.mock_calls == [
            mocker.call.validate_config(manage.CONFIG_PATH, manage.Product.ADMIN),
            mocker.call.import_admin_config(),
        ]

    def test_admin_only_leaves_usb_autoattach_alone(self, mocker: Any) -> None:
        mocker.patch.object(manage, "validate_config")
        mocker.patch.object(manage, "import_admin_config")
        systemctl = mocker.patch.object(usb, "user_systemctl")

        manage.main()

        systemctl.assert_not_called()

    def test_combined_pauses_usb_autoattach(
        self, mocker: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.ALL)
        mocker.patch.object(manage, "move_legacy_config")
        monkeypatch.setattr(
            "sys.argv", ["securedrop-manage", "import", "--from", "tails", "--target", "admin"]
        )
        calls = mocker.Mock()
        calls.user_systemctl.return_value.returncode = 0
        mocker.patch.object(manage, "validate_config")
        mocker.patch.object(manage, "import_admin_config", calls.import_admin_config)
        mocker.patch.object(usb, "user_systemctl", calls.user_systemctl)

        manage.main()

        assert calls.mock_calls == [
            mocker.call.user_systemctl("stop", usb.USB_ATTACH_UNIT),
            mocker.call.import_admin_config(),
            mocker.call.user_systemctl("start", usb.USB_ATTACH_UNIT),
        ]

    def test_combined_resumes_usb_autoattach_on_failure(
        self, mocker: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.ALL)
        mocker.patch.object(manage, "move_legacy_config")
        monkeypatch.setattr(
            "sys.argv", ["securedrop-manage", "import", "--from", "tails", "--target", "admin"]
        )
        mocker.patch.object(manage, "validate_config")
        mocker.patch.object(
            manage, "import_admin_config", side_effect=manage.ManageException("no USB")
        )
        systemctl = mocker.patch.object(usb, "user_systemctl")
        systemctl.return_value.returncode = 0

        with pytest.raises(manage.ManageException, match="no USB"):
            manage.main()
        assert systemctl.call_args == mocker.call("start", usb.USB_ATTACH_UNIT)

    def test_invalid_config_skips_import(self, mocker: Any) -> None:
        mocker.patch.object(
            manage, "validate_config", side_effect=manage.ManageException("invalid")
        )
        import_admin_config = mocker.patch.object(manage, "import_admin_config")

        with pytest.raises(manage.ManageException):
            manage.main()
        import_admin_config.assert_not_called()


class TestImportAdminConfig:
    def test_copies_config_into_sd_admin(self, fake_qubes: dict[str, Path], mocker: Any) -> None:
        _start_vault_is_skipped(mocker)
        usb = fake_qubes["usb"]
        (usb / "site-specific").write_text("app_hostname: app\n")
        (usb / "app-journalist.auth_private").write_text("abc:descriptor:x25519:key\n")
        (usb / "app-journalist.auth_private").chmod(0o644)
        mocker.patch("builtins.input", return_value="y")

        tails_import.import_admin_config()

        sd_admin = fake_qubes["sd_admin"]
        assert sorted(p.name for p in sd_admin.iterdir()) == [
            "app-journalist.auth_private",
            "site-specific",
        ]
        assert (sd_admin / "site-specific").read_text() == "app_hostname: app\n"
        assert sd_admin.stat().st_mode & 0o777 == 0o700
        for path in sd_admin.iterdir():
            assert path.stat().st_mode & 0o777 == 0o600

        ssh = fake_qubes["sd_admin_ssh"]
        assert ssh.stat().st_mode & 0o777 == 0o700
        assert (ssh / "id_rsa").read_text() == "private\n"
        assert (ssh / "id_rsa").stat().st_mode & 0o777 == 0o600
        assert (ssh / "id_rsa.pub").read_text() == "public\n"
        assert (ssh / "id_rsa.pub").stat().st_mode & 0o777 == 0o644

        assert not fake_qubes["staging"].exists()

    def test_copies_only_files(self, fake_qubes: dict[str, Path]) -> None:
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        (fake_qubes["usb"] / "subdir").mkdir()

        assert tails_import.copy_admin_config() == ["site-specific"]

    def test_replaces_leftover_staging(self, fake_qubes: dict[str, Path]) -> None:
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        leftover = fake_qubes["staging"] / "config"
        leftover.mkdir(parents=True)
        (leftover / "stale").write_text("stale\n")

        assert tails_import.copy_admin_config() == ["site-specific"]

    def test_removes_staging_on_exception(self, fake_qubes: dict[str, Path], mocker: Any) -> None:
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")

        def pipe_file(source: str, destination: str) -> None:
            assert fake_qubes["staging"].exists()
            raise KeyboardInterrupt

        mocker.patch.object(tails_import, "_pipe_vault_file", side_effect=pipe_file)

        with pytest.raises(KeyboardInterrupt):
            tails_import.copy_admin_config()
        assert not fake_qubes["staging"].exists()

    def test_rejects_missing_ssh_keys(self, fake_qubes: dict[str, Path], mocker: Any) -> None:
        _start_vault_is_skipped(mocker)
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        (fake_qubes["usb_ssh"] / "id_rsa").unlink()
        mocker.patch("builtins.input", return_value="y")
        copy = mocker.patch.object(tails_import, "copy_admin_config")

        with pytest.raises(manage.ManageException, match="No SSH keys"):
            tails_import.import_admin_config()
        copy.assert_not_called()

    def test_sets_config_path(self, fake_qubes: dict[str, Path]) -> None:
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")

        tails_import.copy_admin_config()

        staged_site_specific = fake_qubes["staging"] / "config/site-specific"
        assert fake_qubes["set_site_specific_log"].read_text() == (
            f"--file {staged_site_specific} config_path {fake_qubes['sd_admin']}\n"
        )

    def test_skips_config_path_without_set_site_specific(
        self, fake_qubes: dict[str, Path], capsys: pytest.CaptureFixture[str]
    ) -> None:
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        # older securedrop-admin-qubes without the script
        fake_qubes["set_site_specific"].unlink()

        assert tails_import.copy_admin_config() == ["site-specific"]

        assert (fake_qubes["sd_admin"] / "site-specific").read_text() == "app_hostname: app\n"
        assert not fake_qubes["set_site_specific_log"].exists()
        assert "not updating config_path" in capsys.readouterr().out

    def test_requires_sd_admin(self, fake_qubes: dict[str, Path], mocker: Any) -> None:
        mocker.patch.object(tails_import, "Qubes").return_value.domains = ["vault"]
        with pytest.raises(manage.ManageException, match="does not exist"):
            tails_import.import_admin_config()

    def test_rejects_journalist_usb(self, fake_qubes: dict[str, Path], mocker: Any) -> None:
        _start_vault_is_skipped(mocker)
        (fake_qubes["usb"] / "app-journalist.auth_private").write_text("abc\n")
        mocker.patch("builtins.input", return_value="y")
        copy = mocker.patch.object(tails_import, "copy_admin_config")

        with pytest.raises(manage.ManageException, match="Journalist Workstation USB"):
            tails_import.import_admin_config()
        copy.assert_not_called()

    def test_rejects_locked_usb(self, fake_qubes: dict[str, Path], mocker: Any) -> None:
        _start_vault_is_skipped(mocker)
        fake_qubes["usb"].rmdir()
        mocker.patch("builtins.input", return_value="y")

        with pytest.raises(manage.ManageException, match="No securedrop-admin configuration"):
            tails_import.import_admin_config()

    def test_keeps_existing_config_unless_confirmed(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        fake_qubes["sd_admin"].mkdir()
        (fake_qubes["sd_admin"] / "site-specific").write_text("existing\n")
        mocker.patch("builtins.input", return_value="n")
        copy = mocker.patch.object(tails_import, "copy_admin_config")

        tails_import.import_admin_config()

        copy.assert_not_called()
        assert (fake_qubes["sd_admin"] / "site-specific").read_text() == "existing\n"

    def test_keeps_existing_ssh_key_unless_confirmed(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        fake_qubes["sd_admin_ssh"].mkdir()
        (fake_qubes["sd_admin_ssh"] / "id_rsa").write_text("existing\n")
        mocker.patch("builtins.input", return_value="n")
        copy = mocker.patch.object(tails_import, "copy_admin_config")

        tails_import.import_admin_config()

        copy.assert_not_called()

    def test_failed_transfer_leaves_existing_config(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        fake_qubes["sd_admin"].mkdir()
        (fake_qubes["sd_admin"] / "site-specific").write_text("existing\n")
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        # reading the last file fails on the vault end, after the others were copied
        (fake_qubes["usb_ssh"] / "id_rsa.pub").unlink()

        with pytest.raises(manage.ManageException, match="Error copying"):
            tails_import.copy_admin_config()

        assert (fake_qubes["sd_admin"] / "site-specific").read_text() == "existing\n"
        assert not fake_qubes["sd_admin_ssh"].exists()
        assert not fake_qubes["staging"].exists()

    def test_failed_listing_leaves_existing_config(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        fake_qubes["sd_admin"].mkdir()
        (fake_qubes["sd_admin"] / "site-specific").write_text("existing\n")
        mocker.patch.object(tails_import, "TAILS_ADMIN_CONFIG_PATH", fake_qubes["usb"] / "missing")

        with pytest.raises(manage.ManageException, match="Error listing"):
            tails_import.copy_admin_config()

        assert (fake_qubes["sd_admin"] / "site-specific").read_text() == "existing\n"
        assert not fake_qubes["staging"].exists()

    def test_failed_install_leaves_existing_config(self, fake_qubes: dict[str, Path]) -> None:
        fake_qubes["sd_admin"].mkdir()
        (fake_qubes["sd_admin"] / "site-specific").write_text("existing\n")
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        # securedrop-set-site-specific fails on the sd-admin end
        fake_qubes["set_site_specific"].write_text("#!/bin/sh\nexit 1\n")

        with pytest.raises(manage.ManageException, match="Error installing"):
            tails_import.copy_admin_config()

        assert (fake_qubes["sd_admin"] / "site-specific").read_text() == "existing\n"
        assert not fake_qubes["sd_admin_ssh"].exists()
        assert not fake_qubes["staging"].exists()


class TestApply:
    @staticmethod
    def assert_call_matches_pattern(actual: list[str], expected: list[str | EllipsisType]) -> None:
        """
        Check for expected items in order

        Ignores ellipses in `expected` and allows intervening items in `actual`.

        Examples:
            >>> actual = ["--", "state.sls", "extra", "my.state"]
            >>> expected = [..., "state.sls", ..., "my.state"]
            >>> contains_in_order(actual, expected)
            True

            >>> actual = ["--", "my.state", "state.sls"]
            >>> contains_in_order(actual, expected)
            False
        """
        pattern = "".join("(?:.*\0)?" if arg is ... else re.escape(arg) + "\0" for arg in expected)
        text = "".join(arg + "\0" for arg in actual)
        assert re.fullmatch(pattern, text) is not None

    @pytest.mark.parametrize(
        ("product", "needs_fixtures", "qubesctl_calls_expected"),
        [
            # both installed, only one targeted: use its top file and VMs
            (
                manage.Product.ADMIN,
                ["needs_admin"],
                [
                    [..., "state.sls", "securedrop_shared.sd-sys-vms", ...],
                    [..., "state.top", "admin_salt/sd-admin.top", ...],
                    [..., "--targets", ",".join(sorted(ADMIN_VMS)), "state.highstate"],
                ],
            ),
            (
                manage.Product.ALL,
                ["needs_admin", "needs_journalist"],
                [
                    [..., "state.sls", "securedrop_shared.sd-sys-vms", ...],
                    [..., "state.sls", "securedrop_salt.sd-base-template", ...],
                    [..., "--targets", SD_TEMPLATE_BASE, "state.highstate"],
                    [..., "state.top", "top.sls", ...],
                    [
                        ...,
                        "--targets",
                        ",".join(sorted(JOURNALIST_VMS + ADMIN_VMS)),
                        "state.highstate",
                    ],
                    [..., "--targets", CURRENT_SD_FEDORA_DVM, "state.highstate"],
                ],
            ),
            (
                manage.Product.JOURNALIST,
                ["needs_journalist"],
                [
                    [..., "state.sls", "securedrop_shared.sd-sys-vms", ...],
                    [..., "state.sls", "securedrop_salt.sd-base-template", ...],
                    [..., "--targets", SD_TEMPLATE_BASE, "state.highstate"],
                    ["state.top", "securedrop_salt/sd-workstation.top", ...],
                    [
                        ...,
                        "--targets",
                        ",".join(sorted(JOURNALIST_VMS)),
                        "state.highstate",
                    ],
                    [..., "--targets", CURRENT_SD_FEDORA_DVM, "state.highstate"],
                ],
            ),
        ],
        ids=["admin", "journalist+admin", "journalist"],
    )
    @patch.object(manage, "qubesctl_call")
    @patch.object(manage, "subprocess")
    def test_provision_and_configure(
        self,
        subprocess: MagicMock,
        qubesctl_call: MagicMock,
        product: manage.Product,
        needs_fixtures: list[str],
        qubesctl_calls_expected: list[list[str | EllipsisType]],
        request: pytest.FixtureRequest,
    ) -> None:
        for needs_fixture in needs_fixtures:
            request.getfixturevalue(needs_fixture)

        manage.provision_and_configure(product)

        # Get all qubesctl args (2nd argument of 'qubesctl_call')
        qubesctl_call_actual = [call.args[1] for call in qubesctl_call.call_args_list]

        assert len(qubesctl_call_actual) == len(qubesctl_calls_expected)
        for actual, expected in zip(qubesctl_call_actual, qubesctl_calls_expected):
            self.assert_call_matches_pattern(actual, expected)

    @pytest.mark.parametrize(
        ("product", "state"),
        [
            (manage.Product.JOURNALIST, ["state.top", "securedrop_salt/sd-workstation.top"]),
            (manage.Product.ADMIN, ["state.top", "admin_salt/sd-admin.top"]),
            (manage.Product.ALL, ["state.top", "top.sls"]),
        ],
    )
    @patch.object(manage, "qubesctl_call")
    @needs_dom0
    def test_provision_all(
        self, qubesctl_call: MagicMock, product: manage.Product, state: list[str]
    ) -> None:
        manage.provision_all(product)

        args = qubesctl_call.call_args.args[1]
        assert args[:-1] == state
        pillar_arg = json.loads(args[-1].removeprefix("pillar="))
        assert pillar_arg == manage.PILLAR_DISABLE_PRELOAD


class TestImportKeePassXCDatabase:
    @pytest.fixture(params=["ADMIN_KEEPASSXC_VAULT", "JOURNALIST_KEEPASSXC_VAULT"])
    def vault(
        self, request: pytest.FixtureRequest, fake_qubes: dict[str, Path], mocker: Any
    ) -> tails_import.KeePassXCVault:
        """Each vault qube a database can be imported into, as set up by fake_qubes"""
        return getattr(tails_import, request.param)

    def test_finds_documented_location_first(self, fake_qubes: dict[str, Path]) -> None:
        persistent = fake_qubes["usb_persistent"]
        (persistent / "Archive").mkdir()
        (persistent / "Archive/old.KDBX").write_text("old\n")
        (persistent / "Passwords.kdbx").write_text("current\n")
        (persistent / "notes.txt").write_text("not a database\n")

        assert tails_import.find_keepassxc_databases() == [
            persistent / "Passwords.kdbx",
            persistent / "Archive/old.KDBX",
        ]

    def test_ignores_git_checkout(self, fake_qubes: dict[str, Path]) -> None:
        checkout = fake_qubes["usb_persistent"] / "securedrop/tails_files"
        checkout.mkdir(parents=True)
        (checkout / "securedrop-keepassx.kdbx").write_text("template\n")

        assert tails_import.find_keepassxc_databases() == []

    def test_find_fails_without_persistent_storage(self, fake_qubes: dict[str, Path]) -> None:
        fake_qubes["usb_persistent"].rmdir()

        with pytest.raises(manage.ManageException, match="Error searching"):
            tails_import.find_keepassxc_databases()

    @pytest.mark.parametrize(("response", "chosen"), [("y", True), ("n", False), ("", False)])
    def test_prompt_single(
        self, mocker: Any, response: str, chosen: bool, vault: tails_import.KeePassXCVault
    ) -> None:
        prompt = mocker.patch("builtins.input", return_value=response)
        path = Path("/Persistent/Passwords.kdbx")

        expected = path if chosen else None
        assert tails_import._prompt_choose_keepassxc_database([path], vault) == expected
        assert f"{vault.vm}:{vault.path}" in prompt.call_args.args[0]

    @pytest.mark.parametrize(
        ("response", "index"), [("1", 0), ("2", 1), ("", None), ("3", None), ("x", None)]
    )
    def test_prompt_multiple(
        self, mocker: Any, response: str, index: int | None, vault: tails_import.KeePassXCVault
    ) -> None:
        mocker.patch("builtins.input", return_value=response)
        paths = [Path("/Persistent/Passwords.kdbx"), Path("/Persistent/old.kdbx")]

        expected = None if index is None else paths[index]
        assert tails_import._prompt_choose_keepassxc_database(paths, vault) == expected

    def test_copies_database(
        self,
        fake_qubes: dict[str, Path],
        vault: tails_import.KeePassXCVault,
    ) -> None:
        source = fake_qubes["usb_persistent"] / "Passwords.kdbx"
        source.write_text("secrets\n")

        assert tails_import.copy_keepassxc_database(source, vault)

        vault_kdbx = Path(vault.path)
        assert vault_kdbx.read_text() == "secrets\n"
        assert vault_kdbx.stat().st_mode & 0o777 == 0o600
        assert vault_kdbx.parent.stat().st_mode & 0o777 == 0o700
        assert sorted(p.name for p in vault_kdbx.parent.iterdir()) == [vault_kdbx.name]

    def test_replaces_blank_template_without_asking(
        self,
        fake_qubes: dict[str, Path],
        vault: tails_import.KeePassXCVault,
        mocker: Any,
    ) -> None:
        source = fake_qubes["usb_persistent"] / "Passwords.kdbx"
        source.write_text("secrets\n")
        vault_kdbx = Path(vault.path)
        vault_kdbx.parent.mkdir()
        vault_kdbx.write_text(Path(vault.template).read_text())
        prompt = mocker.patch("builtins.input")

        assert tails_import.copy_keepassxc_database(source, vault)

        prompt.assert_not_called()
        assert vault_kdbx.read_text() == "secrets\n"
        assert sorted(p.name for p in vault_kdbx.parent.iterdir()) == [vault_kdbx.name]

    def test_keeps_existing_database_unless_confirmed(
        self,
        fake_qubes: dict[str, Path],
        vault: tails_import.KeePassXCVault,
        mocker: Any,
    ) -> None:
        source = fake_qubes["usb_persistent"] / "Passwords.kdbx"
        source.write_text("secrets\n")
        vault_kdbx = Path(vault.path)
        vault_kdbx.parent.mkdir()
        vault_kdbx.write_text("existing\n")
        mocker.patch("builtins.input", return_value="n")

        assert not tails_import.copy_keepassxc_database(source, vault)

        assert vault_kdbx.read_text() == "existing\n"
        assert sorted(p.name for p in vault_kdbx.parent.iterdir()) == [vault_kdbx.name]

    def test_replaces_existing_database_if_confirmed(
        self,
        fake_qubes: dict[str, Path],
        vault: tails_import.KeePassXCVault,
        mocker: Any,
    ) -> None:
        source = fake_qubes["usb_persistent"] / "Passwords.kdbx"
        source.write_text("secrets\n")
        vault_kdbx = Path(vault.path)
        vault_kdbx.parent.mkdir()
        vault_kdbx.write_text("existing\n")
        mocker.patch("builtins.input", return_value="y")

        assert tails_import.copy_keepassxc_database(source, vault)

        assert vault_kdbx.read_text() == "secrets\n"
        assert sorted(p.name for p in vault_kdbx.parent.iterdir()) == [vault_kdbx.name]

    def test_failed_transfer_leaves_existing_database(
        self,
        fake_qubes: dict[str, Path],
        vault: tails_import.KeePassXCVault,
        mocker: Any,
    ) -> None:
        vault_kdbx = Path(vault.path)
        vault_kdbx.parent.mkdir()
        vault_kdbx.write_text("existing\n")
        mocker.patch("builtins.input", return_value="y")

        with pytest.raises(manage.ManageException, match="Error copying"):
            tails_import.copy_keepassxc_database(
                fake_qubes["usb_persistent"] / "missing.kdbx", vault
            )

        assert vault_kdbx.read_text() == "existing\n"
        assert sorted(p.name for p in vault_kdbx.parent.iterdir()) == [vault_kdbx.name]

    def test_reports_missing_vault_qube(
        self,
        fake_qubes: dict[str, Path],
        mocker: Any,
        capsys: pytest.CaptureFixture[str],
        vault: tails_import.KeePassXCVault,
    ) -> None:
        mocker.patch.object(tails_import, "Qubes").return_value.domains = [
            tails_import.SD_ADMIN_VM,
            "vault",
        ]

        assert not tails_import._vault_exists(vault)

        out = capsys.readouterr().out
        assert f"provision the {vault.workstation}" in out
        assert f"securedrop-manage import --from keepassxc --target {vault.product.value}" in out

    def test_vault_qube_exists(self, fake_qubes: dict[str, Path], vault: Any) -> None:
        assert tails_import._vault_exists(vault)

    def test_skips_without_database(
        self,
        fake_qubes: dict[str, Path],
        mocker: Any,
        capsys: pytest.CaptureFixture[str],
        vault: tails_import.KeePassXCVault,
    ) -> None:
        prompt = mocker.patch("builtins.input")

        assert not tails_import.import_keepassxc_database(vault)

        prompt.assert_not_called()
        assert "No KeePassXC database found" in capsys.readouterr().out

    def test_admin_import_includes_database(
        self, fake_qubes: dict[str, Path], mocker: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _start_vault_is_skipped(mocker)
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="y")

        tails_import.import_admin_config()

        assert fake_qubes["vault_kdbx"].read_text() == "secrets\n"
        assert "KeePassXC database imported" in capsys.readouterr().out

    def test_admin_import_survives_database_failure(
        self, fake_qubes: dict[str, Path], mocker: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _start_vault_is_skipped(mocker)
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        mocker.patch("builtins.input", return_value="y")
        mocker.patch.object(
            tails_import, "find_keepassxc_databases", side_effect=manage.ManageException("boom")
        )

        tails_import.import_admin_config()

        assert (fake_qubes["sd_admin"] / "site-specific").exists()
        out = capsys.readouterr().out
        assert "KeePassXC database was not imported" in out
        assert "Admin Workstation configuration imported" in out

    def test_admin_import_leaves_journalist_vault_alone(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        _start_vault_is_skipped(mocker)
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="y")

        tails_import.import_admin_config()

        assert not fake_qubes["journalist_kdbx"].exists()

    def test_admin_import_without_admin_vault(
        self, fake_qubes: dict[str, Path], mocker: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _start_vault_is_skipped(mocker)
        mocker.patch.object(tails_import, "Qubes").return_value.domains = [
            tails_import.SD_ADMIN_VM,
            "vault",
        ]
        (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="y")

        tails_import.import_admin_config()

        assert (fake_qubes["sd_admin"] / "site-specific").exists()
        assert not fake_qubes["vault_kdbx"].exists()
        out = capsys.readouterr().out
        assert f"{tails_import.SD_ADMIN_VAULT_VM} does not exist yet" in out
        assert "Admin Workstation configuration imported" in out


class TestImportJournalistKeePassXCDatabase:
    def test_imports_into_sd_journalist_vault(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="y")

        assert tails_import.import_journalist_keepassxc_database()

        assert fake_qubes["journalist_kdbx"].read_text() == "secrets\n"
        assert fake_qubes["journalist_kdbx"].name == "journalist.kdbx"
        assert not fake_qubes["vault_kdbx"].exists()

    def test_new_config_skips_database_before_provisioning(
        self, fake_qubes: dict[str, Path], mocker: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        mocker.patch.object(
            tails_import, "validate_config", side_effect=manage.ManageException("no config")
        )
        mocker.patch.object(tails_import, "_import_new_journalist_config", return_value=True)
        mocker.patch.object(tails_import, "Qubes").return_value.domains = ["vault"]
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        prompt = mocker.patch("builtins.input")

        tails_import.import_journalist_config()

        prompt.assert_not_called()
        assert not fake_qubes["journalist_kdbx"].exists()
        assert (
            "securedrop-manage import --from keepassxc --target journalist"
            in capsys.readouterr().out
        )

    @pytest.mark.parametrize(
        "site_specific",
        [
            "securedrop-admin/site-specific",
            "Persistent/securedrop/install_files/ansible-base/group_vars/all/site-specific",
        ],
        ids=["package", "git"],
    )
    def test_admin_workstation_usb_declined(
        self, fake_qubes: dict[str, Path], mocker: Any, site_specific: str
    ) -> None:
        site_specific_path = fake_qubes["usb"].parent / site_specific
        site_specific_path.parent.mkdir(parents=True, exist_ok=True)
        site_specific_path.write_text("app_hostname: app\n")
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("admin secrets\n")
        prompt = mocker.patch("builtins.input", return_value="n")

        assert not tails_import.import_journalist_keepassxc_database()

        prompt.assert_called_once()
        assert "This is an" in prompt.call_args.args[0]
        assert not fake_qubes["journalist_kdbx"].exists()

    @pytest.mark.parametrize(
        "site_specific",
        [
            "securedrop-admin/site-specific",
            "Persistent/securedrop/install_files/ansible-base/group_vars/all/site-specific",
        ],
        ids=["package", "git"],
    )
    def test_admin_workstation_usb_confirmed(
        self, fake_qubes: dict[str, Path], mocker: Any, site_specific: str
    ) -> None:
        site_specific_path = fake_qubes["usb"].parent / site_specific
        site_specific_path.parent.mkdir(parents=True, exist_ok=True)
        site_specific_path.write_text("app_hostname: app\n")
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("admin secrets\n")
        mocker.patch("builtins.input", return_value="y")

        assert tails_import.import_journalist_keepassxc_database()

        assert fake_qubes["journalist_kdbx"].read_text() == "admin secrets\n"

    def test_survives_database_failure(
        self, fake_qubes: dict[str, Path], mocker: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        mocker.patch.object(
            tails_import, "find_keepassxc_databases", side_effect=manage.ManageException("boom")
        )

        assert not tails_import.import_journalist_keepassxc_database()

        assert "KeePassXC database was not imported" in capsys.readouterr().out

    def test_journalist_config_import_includes_database(
        self, fake_qubes: dict[str, Path], mocker: Any, tmp_path: Path
    ) -> None:
        _start_vault_is_skipped(mocker)
        config_path = tmp_path / "securedrop-manage"
        config_path.mkdir()
        (config_path / tails_import.SUBMISSION_KEY_FILENAME).write_text("key\n")
        mocker.patch.object(tails_import, "CONFIG_PATH", config_path)
        mocker.patch.object(tails_import, "get_submission_key_fingerprint", return_value="F" * 40)
        mocker.patch.object(
            tails_import,
            "validate_config",
            side_effect=[manage.ManageException("no config"), None],
        )
        mocker.patch.object(
            tails_import, "import_journalist_interface_config", return_value=("addr", "token")
        )
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="y")

        tails_import.import_journalist_config()

        assert (config_path / tails_import.CONFIG_FILENAME).exists()
        assert fake_qubes["journalist_kdbx"].read_text() == "secrets\n"

    def _valid_journalist_config(self, mocker: Any) -> Any:
        mocker.patch.object(tails_import, "validate_config")
        _start_vault_is_skipped(mocker)
        return mocker.patch.object(tails_import, "_import_new_journalist_config")

    def test_valid_journalist_config_still_imports_database(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        import_new_config = self._valid_journalist_config(mocker)
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="y")

        tails_import.import_journalist_config()

        import_new_config.assert_not_called()
        assert fake_qubes["journalist_kdbx"].read_text() == "secrets\n"

    @pytest.mark.parametrize("responses", [["n"], ["y", "n"]], ids=["declines-import", "not-ready"])
    def test_valid_journalist_config_can_skip_database(
        self, fake_qubes: dict[str, Path], mocker: Any, responses: list[str]
    ) -> None:
        self._valid_journalist_config(mocker)
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", side_effect=responses)

        tails_import.import_journalist_config()

        assert not fake_qubes["journalist_kdbx"].exists()

    def test_valid_journalist_config_skips_database_before_provisioning(
        self, fake_qubes: dict[str, Path], mocker: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._valid_journalist_config(mocker)
        mocker.patch.object(tails_import, "Qubes").return_value.domains = ["vault"]
        prompt = mocker.patch("builtins.input")

        tails_import.import_journalist_config()

        prompt.assert_not_called()
        assert (
            "securedrop-manage import --from keepassxc --target journalist"
            in capsys.readouterr().out
        )

    def test_cancelled_journalist_config_import_skips_database(
        self, fake_qubes: dict[str, Path], mocker: Any
    ) -> None:
        mocker.patch.object(
            tails_import, "validate_config", side_effect=manage.ManageException("no config")
        )
        mocker.patch.object(tails_import, "_import_new_journalist_config", return_value=False)
        import_database = mocker.patch.object(tails_import, "import_journalist_keepassxc_database")

        tails_import.import_journalist_config()

        import_database.assert_not_called()


@pytest.mark.parametrize(
    ("product", "kdbx", "other_kdbx"),
    [
        (manage.Product.JOURNALIST, "journalist_kdbx", "vault_kdbx"),
        (manage.Product.ADMIN, "vault_kdbx", "journalist_kdbx"),
    ],
)
class TestImportKeePassXCOnly:
    def test_imports_only_database(
        self,
        fake_qubes: dict[str, Path],
        mocker: Any,
        capsys: pytest.CaptureFixture[str],
        product: manage.Product,
        kdbx: str,
        other_kdbx: str,
    ) -> None:
        _start_vault_is_skipped(mocker)
        validate_config = mocker.patch.object(tails_import, "validate_config")
        import_new_config = mocker.patch.object(tails_import, "_import_new_journalist_config")
        copy_admin_config = mocker.patch.object(tails_import, "copy_admin_config")
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="y")

        tails_import.import_keepassxc(product)

        validate_config.assert_not_called()
        import_new_config.assert_not_called()
        copy_admin_config.assert_not_called()
        assert fake_qubes[kdbx].read_text() == "secrets\n"
        assert not fake_qubes[other_kdbx].exists()
        assert "KeePassXC database imported" in capsys.readouterr().out

    def test_not_ready_skips_database(
        self,
        fake_qubes: dict[str, Path],
        mocker: Any,
        product: manage.Product,
        kdbx: str,
        other_kdbx: str,
    ) -> None:
        _start_vault_is_skipped(mocker)
        (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
        mocker.patch("builtins.input", return_value="n")

        tails_import.import_keepassxc(product)

        assert not fake_qubes[kdbx].exists()

    def test_skips_before_provisioning(
        self,
        fake_qubes: dict[str, Path],
        mocker: Any,
        capsys: pytest.CaptureFixture[str],
        product: manage.Product,
        kdbx: str,
        other_kdbx: str,
    ) -> None:
        mocker.patch.object(tails_import, "Qubes").return_value.domains = ["vault"]
        prompt = mocker.patch("builtins.input")

        tails_import.import_keepassxc(product)

        prompt.assert_not_called()
        assert (
            f"securedrop-manage import --from keepassxc --target {product.value}"
            in capsys.readouterr().out
        )


def test_import_journalist_keepassxc_asks_about_admin_usb(
    fake_qubes: dict[str, Path], mocker: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    _start_vault_is_skipped(mocker)
    (fake_qubes["usb"] / "site-specific").write_text("app_hostname: app\n")
    (fake_qubes["usb_persistent"] / "Passwords.kdbx").write_text("secrets\n")
    # ready to proceed, but not sure about the Admin Workstation USB
    mocker.patch("builtins.input", side_effect=["y", "n"])

    tails_import.import_keepassxc(manage.Product.JOURNALIST)

    assert not fake_qubes["journalist_kdbx"].exists()
    assert "Not importing a KeePassXC database." in capsys.readouterr().out


def test_import_keepassxc_needs_one_workstation() -> None:
    with pytest.raises(ValueError, match="one workstation"):
        tails_import.import_keepassxc(manage.Product.ALL)


class TestImportFromTailsJournalist:
    @pytest.fixture(autouse=True)
    def _journalist_installed(self, mocker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        mocker.patch.object(manage.os, "geteuid", return_value=1000)
        mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.JOURNALIST)
        mocker.patch.object(manage, "move_legacy_config")
        monkeypatch.setattr("sys.argv", ["securedrop-manage", "import", "--from", "tails"])
        # don't touch the host's USB auto-attach daemon
        mocker.patch.object(usb, "user_systemctl").return_value.returncode = 0

    def test_calls_import_journalist_config(self, mocker: Any) -> None:
        validate_config = mocker.patch.object(manage, "validate_config")
        import_config = mocker.patch.object(manage, "import_journalist_config")

        manage.main()

        import_config.assert_called_once_with()
        validate_config.assert_not_called()

    @pytest.mark.parametrize(
        ("source", "import_function", "import_args"),
        [
            ("tails", "import_journalist_config", ()),
            ("keepassxc", "import_keepassxc", (manage.Product.JOURNALIST,)),
        ],
    )
    def test_pauses_usb_autoattach(
        self,
        mocker: Any,
        monkeypatch: pytest.MonkeyPatch,
        source: str,
        import_function: str,
        import_args: tuple[manage.Product, ...],
    ) -> None:
        # the Journalist USB is attached to vault, not sd-devices
        monkeypatch.setattr("sys.argv", ["securedrop-manage", "import", "--from", source])
        calls = mocker.Mock()
        calls.user_systemctl.return_value.returncode = 0
        mocker.patch.object(manage, import_function, calls.import_function)
        mocker.patch.object(usb, "user_systemctl", calls.user_systemctl)

        manage.main()

        assert calls.mock_calls == [
            mocker.call.user_systemctl("stop", usb.USB_ATTACH_UNIT),
            mocker.call.import_function(*import_args),
            mocker.call.user_systemctl("start", usb.USB_ATTACH_UNIT),
        ]


@pytest.mark.parametrize(
    ("installed", "target", "journalist", "admin"),
    [
        (manage.Product.JOURNALIST, [], True, False),
        (manage.Product.ADMIN, [], False, True),
        (manage.Product.ALL, ["--target", "journalist"], True, False),
        (manage.Product.ALL, ["--target", "admin"], False, True),
        (manage.Product.ALL, ["--target", "all"], True, True),
    ],
)
def test_import_keepassxc_only_imports_database(
    mocker: Any,
    monkeypatch: pytest.MonkeyPatch,
    installed: manage.Product,
    target: list[str],
    journalist: bool,
    admin: bool,
) -> None:
    mocker.patch.object(manage.os, "geteuid", return_value=1000)
    mocker.patch.object(manage, "get_installed_product", return_value=installed)
    mocker.patch.object(manage, "move_legacy_config")
    autoattach_paused = mocker.patch.object(manage, "usb_autoattach_paused")
    monkeypatch.setattr("sys.argv", ["securedrop-manage", "import", "--from=keepassxc", *target])
    validate_config = mocker.patch.object(manage, "validate_config")
    import_config = mocker.patch.object(manage, "import_journalist_config")
    import_admin = mocker.patch.object(manage, "import_admin_config")
    import_keepassxc = mocker.patch.object(manage, "import_keepassxc")

    manage.main()

    expected = [manage.Product.JOURNALIST] * journalist + [manage.Product.ADMIN] * admin
    assert import_keepassxc.call_args_list == [mocker.call(product) for product in expected]
    autoattach_paused.assert_called_once_with(installed)
    import_config.assert_not_called()
    import_admin.assert_not_called()
    validate_config.assert_not_called()


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        ([], []),
        (["apply", "--target", "all"], ["apply", "--target", "all"]),
        (["--apply"], ["apply"]),
        (["--apply", "--target", "admin"], ["apply", "--target", "admin"]),
        (["--target", "admin", "--validate"], ["validate", "--target", "admin"]),
        (["--configure"], ["import", "--from", "tails"]),
        (
            ["--configure", "--target", "admin"],
            ["import", "--from", "tails", "--target", "admin"],
        ),
        (["--uninstall", "--force"], ["uninstall", "--force"]),
        (
            ["--force", "--uninstall", "--target", "all"],
            ["uninstall", "--force", "--target", "all"],
        ),
        # --force is passed through as-is, argparse rejects it for non-uninstall
        (["--apply", "--force"], ["apply", "--force"]),
    ],
)
def test_rewrite_legacy_args(argv: list[str], expected: list[str]) -> None:
    assert manage.rewrite_legacy_args(argv) == expected


@pytest.mark.parametrize(
    "argv",
    [
        ["--apply", "--validate"],
        ["--configure", "--uninstall", "--target", "all"],
        # repeating the same flag is also an error
        ["--apply", "--apply"],
    ],
)
def test_rewrite_legacy_args_multiple(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        manage.rewrite_legacy_args(argv)


@pytest.mark.parametrize(
    ("argv", "command", "force"),
    [
        (["--apply"], manage.Command.APPLY, None),
        (["--validate"], manage.Command.VALIDATE, None),
        (["--configure"], manage.Command.IMPORT, None),
        (["--uninstall"], manage.Command.UNINSTALL, False),
        (["--uninstall", "--force"], manage.Command.UNINSTALL, True),
        (["uninstall", "--force"], manage.Command.UNINSTALL, True),
    ],
)
def test_parse_args_legacy(
    mocker: Any, argv: list[str], command: "manage.Command", force: bool | None
) -> None:
    mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.JOURNALIST)
    args = manage.parse_args("sdw-admin", argv)
    assert args.command is command
    assert args.product is manage.Product.JOURNALIST
    assert getattr(args, "force", None) is force


@pytest.mark.parametrize(
    "argv",
    [
        ["import", "--from", "tails"],
        ["import", "--from=tails"],
        ["import", "--target", "all", "--from", "tails"],
    ],
)
def test_parse_args_import_from_tails(mocker: Any, argv: list[str]) -> None:
    mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.JOURNALIST)
    args = manage.parse_args("securedrop-manage", argv)
    assert args.command is manage.Command.IMPORT
    assert args.source is manage.ImportSource.TAILS


@pytest.mark.parametrize(
    "argv",
    [
        ["import", "--from", "keepassxc"],
        ["import", "--from=keepassxc"],
    ],
)
def test_parse_args_import_from_keepassxc(mocker: Any, argv: list[str]) -> None:
    mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.JOURNALIST)
    args = manage.parse_args("securedrop-manage", argv)
    assert args.command is manage.Command.IMPORT
    assert args.source is manage.ImportSource.KEEPASSXC


@pytest.mark.parametrize(
    ("argv0", "command"),
    [
        ("/usr/bin/sdw-admin", manage.Command.APPLY),
        ("sdw-admin", manage.Command.APPLY),
    ],
)
def test_parse_args_legacy_argv0(
    mocker: Any, monkeypatch: pytest.MonkeyPatch, argv0: str, command: "manage.Command"
) -> None:
    mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.JOURNALIST)
    monkeypatch.setattr("sys.argv", [argv0, "--apply"])
    assert manage.parse_args().command is command


@pytest.mark.parametrize(
    ("prog", "argv"),
    [
        # a subcommand is required
        ("securedrop-manage", []),
        ("sdw-admin", []),
        # --force is only valid for uninstall
        ("securedrop-manage", ["apply", "--force"]),
        ("sdw-admin", ["--apply", "--force"]),
        # import requires a source
        ("securedrop-manage", ["import"]),
        # unknown import source
        ("securedrop-manage", ["import", "--from", "usb"]),
        # the old flag is gone
        ("securedrop-manage", ["import", "--from-tails"]),
        # the old subcommand name is gone
        ("securedrop-manage", ["configure"]),
        # legacy flags are only accepted via sdw-admin
        ("securedrop-manage", ["--apply"]),
        ("securedrop-manage", ["--configure"]),
        ("securedrop-manage", ["--uninstall", "--force"]),
    ],
)
def test_parse_args_invalid(mocker: Any, prog: str, argv: list[str]) -> None:
    mocker.patch.object(manage, "get_installed_product", return_value=manage.Product.JOURNALIST)
    with pytest.raises(SystemExit):
        manage.parse_args(prog, argv)


@pytest.mark.parametrize(
    "features",
    [
        # as set by admin_salt.sd-admin
        {
            "menu-favorites": "press.freedom.SecureDropSshApp.desktop",
            "menu-initial-page": "favorites_page",
        },
        # changed by the user since
        {"menu-favorites": "my-app.desktop", "menu-initial-page": "search_page"},
    ],
)
def test_revert_dom0_menu(mocker: Any, features: dict[str, str]) -> None:
    features = {**features, "unrelated-feature": "1"}
    app = mocker.MagicMock()
    app.domains = {"dom0": mocker.MagicMock(features=features)}
    mocker.patch.object(manage, "Qubes", return_value=app)

    manage.revert_dom0_menu()

    assert features == {"unrelated-feature": "1"}
