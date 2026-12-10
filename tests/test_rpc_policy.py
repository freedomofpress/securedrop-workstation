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

# Filecopy pairings (with a dom0 prompt) granted by 31-securedrop-admin.policy
ADMIN_FILECOPY_PAIRS = [
    ("sd-admin", "sd-admin-usb"),
]

# Edge colors emitted by qrexec-policy-graph for each resolved action
POLICY_GRAPH_COLORS = {"allow": "red", "ask": "orange"}


@functools.cache
def qrexec_policy_graph(service: str) -> str:
    # --include-ask is needed, otherwise "ask" routes are silently omitted
    cmd = ["qrexec-policy-graph", "--include-ask", "--service", service]
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return p.stdout


def policy_exists(source: str, target: str, service: str, action: str = "allow") -> bool:
    """
    Whether a qrexec call from source to target resolves to the given action
    ("allow" or "ask").
    """
    service_policy_graph = qrexec_policy_graph(service)
    color = POLICY_GRAPH_COLORS[action]
    policy_str = f'"{source}" -> "{target}" [label="{service}" color={color}]'
    return policy_str in service_policy_graph


def route_exists(source: str, target: str, service: str) -> bool:
    """Whether any route (allow or ask) exists from source to target"""
    return any(policy_exists(source, target, service, action) for action in POLICY_GRAPH_COLORS)


@pytest.mark.provisioning
@needs_journalist
def test_policy_files_exist() -> None:
    """verify the policies are installed"""
    assert os.path.exists("/etc/qubes/policy.d/31-securedrop-journalist.policy")
    assert os.path.exists("/etc/qubes/policy.d/32-securedrop-journalist.policy")
    assert os.path.exists("/etc/qubes/policy.d/36-securedrop-journalist.policy")
    # Transitional denies for VMs not yet retagged with sd-journalist
    assert os.path.exists("/etc/qubes/policy.d/32-securedrop-workstation.policy")
    assert os.path.exists("/etc/qubes/policy.d/36-securedrop-workstation.policy")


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
            elif vm.klass == "AdminVM":
                # dom0 is allowed to paste via ask rule
                continue
            for pair in ((admin_vm.name, vm.name), (vm.name, admin_vm.name)):
                if pair in allowed:
                    continue
                assert not route_exists(
                    pair[0], pair[1], "qubes.ClipboardPaste"
                ), f"qubes.ClipboardPaste from {pair[0]} to {pair[1]} should be denied"


@pytest.mark.provisioning
@pytest.mark.parametrize(("first", "second"), ADMIN_FILECOPY_PAIRS)
@needs_admin
def test_admin_filecopy_asks(all_vms: VMCollection, first: str, second: str) -> None:
    """
    The admin needs to move secrets between sd-admin and the USB qube
    (sd-admin-usb), in both directions. Every copy must be confirmed in dom0.
    """
    for vm in (first, second):
        if vm not in all_vms:
            pytest.skip(f"{vm} does not exist")

    for source, target in ((first, second), (second, first)):
        assert policy_exists(
            source, target, "qubes.Filecopy", "ask"
        ), f"qubes.Filecopy from {source} to {target} should ask"
        assert not policy_exists(
            source, target, "qubes.Filecopy", "allow"
        ), f"qubes.Filecopy from {source} to {target} should not be allowed without asking"


@pytest.mark.provisioning
@needs_admin
def test_admin_filecopy_from_other_denied(all_vms: VMCollection) -> None:
    """
    File copying to and from admin qubes is otherwise denied, even for
    qubes that are themselves part of SecureDrop Workstation.
    """

    allowed = {
        pair
        for first, second in ADMIN_FILECOPY_PAIRS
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
                assert not route_exists(
                    pair[0], pair[1], "qubes.Filecopy"
                ), f"qubes.Filecopy from {pair[0]} to {pair[1]} should be denied"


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
        assert not route_exists(
            vm.name, "sd-log", "securedrop.Log"
        ), f"Not expecting logs from {vm} to sd-log"


# securedrop.Log from anything else to sd-log should be denied
@pytest.mark.provisioning
def test_sdlog_from_other_to_sdlog_denied(
    all_vms: VMCollection, sdw_tagged_vms: list[QubesVM]
) -> None:
    """
    Only SDW VMs should be permitted to send logs to `sd-log`;
    all other VMs on the system should not be able to.
    """

    # Filter out preloaded disposables and side-effects from other tests
    all_vms_set = set([vm for vm in all_vms if is_managed_qube(vm)])
    non_sd_workstation_vms = all_vms_set.difference(set(sdw_tagged_vms))
    for vm in non_sd_workstation_vms:
        if vm.name == "sd-log":
            continue
        assert not route_exists(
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
    assert not route_exists("sys-net", "sd-proxy", "securedrop.Proxy")
    assert not route_exists("sys-firewall", "sd-proxy", "securedrop.Proxy")


# qubes.Gpg, qubes.GpgImportKey, and qubes.Gpg2 from anything else to sd-gpg should be denied
@pytest.mark.provisioning
@needs_journalist
def test_qubesgpg_from_other_to_sdgpg_denied() -> None:
    assert not route_exists("sys-net", "sd-gpg", "qubes.Gpg")
    assert not route_exists("sys-firewall", "sd-gpg", "qubes.Gpg")
    assert not route_exists("sys-net", "sd-gpg", "qubes.GpgImportKey")
    assert not route_exists("sys-firewall", "sd-gpg", "qubes.GpgImportKey")
    assert not route_exists("sys-net", "sd-gpg", "qubes.Gpg2")
    assert not route_exists("sys-firewall", "sd-gpg", "qubes.Gpg2")


@pytest.mark.provisioning
def test_policy_from_sdgpg_to_dom0_allowed(sdw_tagged_vms: list[QubesVM], qubes_ver: str) -> None:
    """Securedrop.GetSecretKeys only allowed in: sd-gpg -> dom0"""

    for qube in sdw_tagged_vms:
        if qube.name == "sd-gpg":
            assert policy_exists(qube.name, "dom0", "securedrop.GetSecretKeys")
        else:
            assert not route_exists(qube.name, "dom0", "securedrop.GetSecretKeys")


@pytest.mark.provisioning
def test_usb_policy_sd_workstation(sdw_tagged_vms: list[QubesVM]) -> None:
    """
    No qrexec USB routes to or from SDW qubes, including sd-devices/sd-printers
    """
    # Representative non-SDW VMs that should not be able to attach USB to an
    # sd-workstation-tagged VM (or have USB attached from one).
    non_sdw_sources = ["sys-net", "sys-firewall", "sys-usb"]

    for vm in sdw_tagged_vms:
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
