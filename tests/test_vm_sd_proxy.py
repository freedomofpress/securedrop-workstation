"""
Integration tests for validating SecureDrop Workstation config,
specifically for the "sd-proxy" VM and related functionality.
"""

import pytest
from qubesadmin.app import VMCollection

from securedrop_manage.config_types import JournalistConfig
from tests.base import (
    JOURNALIST_TAG,
    SD_INBOX_TEMPLATE,
    SD_TAG,
    QubeWrapper,
)
from tests.base import (
    Test_SD_VM_Common as Test_SD_Proxy_Common,  # noqa: F401 [HACK: import so base tests run]
)
from tests.markers import needs_journalist

pytestmark = needs_journalist


@pytest.fixture(scope="module")
def qube() -> QubeWrapper:
    return QubeWrapper(
        "sd-proxy",
        expected_config_keys={"SD_PROXY_ORIGIN", "SD_PROXY_ORIGIN_KEY", "SD_MIME_HANDLING"},
        enforced_apparmor_profiles={"/usr/bin/securedrop-proxy"},
        mime_types_handling=True,
    )


@pytest.mark.configuration
def test_do_not_open_here(qube: QubeWrapper) -> None:
    """
    The do-not-open here script has been removed from sd-proxy.
    All VMs now default to using open-in-dvm.
    """
    assert not qube.fileExists("/usr/bin/do-not-open-here")


@pytest.mark.configuration
def test_sd_proxy_package_installed(qube: QubeWrapper) -> None:
    assert qube.package_is_installed("securedrop-proxy")


@pytest.mark.configuration
def test_tor_hidserv_auth_url(qube: QubeWrapper, journalist_config: JournalistConfig) -> None:
    assert f"http://{journalist_config.hidserv.hostname}" == qube.vm_config_read("SD_PROXY_ORIGIN")


@pytest.mark.configuration
def test_logging_configured(qube: QubeWrapper) -> None:
    qube.logging_configured()


@pytest.mark.configuration
def test_mailcap_hardened(qube: QubeWrapper) -> None:
    qube.mailcap_hardened()


@pytest.mark.configuration
def test_sd_proxy_services(qube: QubeWrapper) -> None:
    assert qube.service_is_active("securedrop-mime-handling")
    assert qube.service_is_active("securedrop-proxy-onion-config")
    assert qube.service_is_active("tor")


@pytest.mark.provisioning
def test_sd_proxy_config(all_vms: VMCollection, qube: QubeWrapper) -> None:
    """
    Confirm that qvm-prefs for the VM match expectations.
    """
    vm = all_vms["sd-proxy"]
    assert vm.template.name == "sd-proxy-dvm"
    assert vm.klass == "DispVM"
    assert vm.netvm is not None
    assert vm.netvm.name == "sys-firewall"
    assert vm.autostart
    assert not vm.provides_network
    assert vm.default_dispvm is None
    assert SD_TAG in vm.tags
    assert JOURNALIST_TAG in vm.tags
    assert vm.features["service.securedrop-mime-handling"] == "1"
    assert vm.features["service.securedrop-arti"] == "1"
    assert vm.features["vm-config.SD_MIME_HANDLING"] == "default"


def test_sd_proxy_dvm_services(qube: QubeWrapper, all_vms: VMCollection) -> None:
    """
    Confirm that systemd services for the sd-proxy DispVM are running.
    """
    dvm_qube = QubeWrapper("sd-proxy-dvm")
    assert not dvm_qube.service_is_active("securedrop-mime-handling")


def test_sd_proxy_dvm_config(all_vms: VMCollection, journalist_config: JournalistConfig) -> None:
    """
    Confirm that qvm-prefs for the "sd-proxy" DispVM match expectations.
    """
    dvm_qube = QubeWrapper("sd-proxy-dvm")
    vm = all_vms[dvm_qube.name]
    assert vm.template_for_dispvms
    assert vm.netvm is not None
    assert vm.netvm.name == "sys-firewall"
    assert vm.template.name == SD_INBOX_TEMPLATE
    assert vm.default_dispvm is None
    assert SD_TAG in vm.tags
    assert JOURNALIST_TAG in vm.tags
    assert not vm.autostart
    assert "service.securedrop-mime-handling" not in vm.features

    # VM will be marked "internal" only in prod context.
    if journalist_config.environment == "prod":
        assert vm.features.get("internal") == "1"
