import functools
import os
import subprocess

import pytest
from qubesadmin.app import VMCollection
from qubesadmin.vm import QubesVM

from tests.base import is_managed_qube
from tests.markers import needs_admin, needs_dom0, needs_journalist

pytestmark = needs_dom0

# Clipboard pairings granted by 31-securedrop-admin.policy
ADMIN_CLIPBOARD_PAIRS = [
    ("sd-admin", "sd-admin-vault"),
]


@functools.cache
def qrexec_policy_graph(service: str) -> str:
    cmd = ["qrexec-policy-graph", "--service", service]
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return p.stdout


@pytest.mark.provisioning
def policy_exists(source: str, target: str, service: str) -> bool:
    service_policy_graph = qrexec_policy_graph(service)
    policy_str = f'"{source}" -> "{target}" [label="{service}"'
    return policy_str in service_policy_graph


@pytest.mark.provisioning
@needs_journalist
def test_policy_files_exist() -> None:
    """verify the policies are installed"""
    assert os.path.exists("/etc/qubes/policy.d/31-securedrop-journalist.policy")
    assert os.path.exists("/etc/qubes/policy.d/32-securedrop-journalist.policy")
    assert os.path.exists("/etc/qubes/policy.d/36-securedrop-journalist.policy")


@pytest.mark.provisioning
@needs_admin
def test_admin_policy_files_exist() -> None:
    """verify the admin policies are installed"""
    assert os.path.exists("/etc/qubes/policy.d/31-securedrop-admin.policy")
    assert os.path.exists("/etc/qubes/policy.d/32-securedrop-admin.policy")
    assert os.path.exists("/etc/qubes/policy.d/36-securedrop-admin.policy")


@pytest.mark.provisioning
@pytest.mark.parametrize(("first", "second"), ADMIN_CLIPBOARD_PAIRS)
@needs_admin
def test_admin_clipboard_allowed(all_vms: VMCollection, first: str, second: str) -> None:
    """
    The admin needs to move credentials between the qube that stores them
    (sd-vault) and the qubes that use them, in both directions.
    """
    for vm in (first, second):
        if vm not in all_vms:
            pytest.skip(f"{vm} does not exist")

    assert policy_exists(first, second, "qubes.ClipboardPaste")
    assert policy_exists(second, first, "qubes.ClipboardPaste")


@pytest.mark.provisioning
@needs_admin
def test_admin_clipboard_from_other_denied(all_vms: VMCollection) -> None:
    """
    Clipboard access to and from admin qubes is otherwise denied, even for
    qubes that are themselves part of SecureDrop Workstation.
    """

    allowed = {
        pair
        for first, second in ADMIN_CLIPBOARD_PAIRS
        for pair in ((first, second), (second, first))
    }
    admin_vms = [vm for vm in all_vms if "sd-admin" in vm.tags]
    if not admin_vms:
        pytest.skip("no sd-admin-tagged qubes exist")

    for admin_vm in admin_vms:
        for vm in all_vms:
            if vm.name == admin_vm.name:
                continue
            for pair in ((admin_vm.name, vm.name), (vm.name, admin_vm.name)):
                if pair in allowed:
                    continue
                assert not policy_exists(
                    pair[0], pair[1], "qubes.ClipboardPaste"
                ), f"qubes.ClipboardPaste from {pair[0]} to {pair[1]} should be denied"


@pytest.mark.provisioning
@needs_journalist
def test_sdlog_from_journalist_sdw_to_sdlog_allowed(journalist_tagged_vms: list[QubesVM]) -> None:
    """
    All SDW VMs should be permitted to send logs to `sd-log`,
    with the grant applying to all SDW VMs via `@tag:sd-journalist`.
    """
    for vm in journalist_tagged_vms:
        if vm.name == "sd-log":
            continue
        assert policy_exists(
            vm.name, "sd-log", "securedrop.Log"
        ), f"Missing for logs from {vm} to sd-log"


@pytest.mark.provisioning
@needs_admin
def test_sdlog_from_admin_sdw_to_sdlog_rejected(admin_tagged_vms: list[QubesVM]) -> None:
    """
    All SDW VMs should be permitted to send logs to `sd-log`,
    with the grant applying to all SDW VMs via `@tag:sd-journalist`.
    """
    for vm in admin_tagged_vms:
        assert not policy_exists(
            vm.name, "sd-log", "securedrop.Log"
        ), f"Not expecting logs from {vm} to sd-log"


# securedrop.Log from anything else to sd-log should be denied
@pytest.mark.provisioning
@needs_journalist
def test_sdlog_from_other_to_sdlog_denied(
    all_vms: VMCollection, journalist_tagged_vms: list[QubesVM]
) -> None:
    """
    Only Journalist Workstation VMs should be permitted to send logs to
    `sd-log`; all other VMs on the system should not be able to.
    """

    # Filter out preloaded disposables and side-effects from other tests
    all_vms_set = set([vm for vm in all_vms if is_managed_qube(vm)])
    non_journalist_vms = all_vms_set.difference(set(journalist_tagged_vms))
    for vm in non_journalist_vms:
        if vm.name == "sd-log":
            continue
        assert not policy_exists(
            vm.name, "sd-log", "securedrop.Log"
        ), f"Found unexpected policy for non-SDW {vm.name} to sd-log"


# securedrop.Proxy from sd-app to sd-proxy should be allowed
@pytest.mark.provisioning
@needs_journalist
def test_sdproxy_from_sdapp_to_sdproxy_allowed() -> None:
    assert policy_exists("sd-app", "sd-proxy", "securedrop.Proxy")


# securedrop.Proxy from anything else to sd-proxy should be denied
@pytest.mark.provisioning
@needs_journalist
def test_sdproxy_from_other_to_sdproxy_denied() -> None:
    assert not policy_exists("sys-net", "sd-proxy", "securedrop.Proxy")
    assert not policy_exists("sys-firewall", "sd-proxy", "securedrop.Proxy")


# qubes.Gpg, qubes.GpgImportKey, and qubes.Gpg2 from anything else to sd-gpg should be denied
@pytest.mark.provisioning
@needs_journalist
def test_qubesgpg_from_other_to_sdgpg_denied() -> None:
    assert not policy_exists("sys-net", "sd-gpg", "qubes.Gpg")
    assert not policy_exists("sys-firewall", "sd-gpg", "qubes.Gpg")
    assert not policy_exists("sys-net", "sd-gpg", "qubes.GpgImportKey")
    assert not policy_exists("sys-firewall", "sd-gpg", "qubes.GpgImportKey")
    assert not policy_exists("sys-net", "sd-gpg", "qubes.Gpg2")
    assert not policy_exists("sys-firewall", "sd-gpg", "qubes.Gpg2")


@pytest.mark.provisioning
@needs_journalist
def test_policy_from_sdgpg_to_dom0_allowed(
    journalist_tagged_vms: list[QubesVM], qubes_ver: str
) -> None:
    """Securedrop.GetSecretKeys only allowed in: sd-gpg -> dom0"""

    for qube in journalist_tagged_vms:
        allowed = policy_exists(qube.name, "dom0", "securedrop.GetSecretKeys")
        if qube.name == "sd-gpg":
            assert allowed
        else:
            assert not allowed


@pytest.mark.provisioning
def test_usb_policy_sd_workstation(product_tagged_vms: list[QubesVM]) -> None:
    """
    No qrexec USB routes to or from SDW qubes, including sd-devices/sd-printers
    """
    # Representative non-SDW VMs that should not be able to attach USB to an
    # sd-workstation-tagged VM (or have USB attached from one).
    non_sdw_sources = ["sys-net", "sys-firewall", "sys-usb"]

    for vm in product_tagged_vms:
        for non_sdw_qube in non_sdw_sources:
            for usb_service in ["qubes.USBAttach", "qubes.USB"]:
                # No external VM should be able to attach USB to an sd-workstation VM.
                assert not policy_exists(non_sdw_qube, vm.name, usb_service), (
                    f"{usb_service} from {non_sdw_qube} to {vm.name} should be denied, "
                    f"but another policy route was found."
                )

                # No sd-workstation VM should be able to initiate a USB attach to
                # an external VM either.
                assert not policy_exists(vm.name, non_sdw_qube, usb_service), (
                    f"{usb_service} from {vm.name} to {non_sdw_qube} should be denied, "
                    f"but another policy route was found."
                )
