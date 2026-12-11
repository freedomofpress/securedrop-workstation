from pathlib import Path
from types import SimpleNamespace

import pytest
from pytest_mock import MockerFixture
from qubesadmin.app import VMCollection

from securedrop_manage import products
from tests.base import is_managed_qube

Product = products.Product

# Tag sets of the qubes each product provisions (in addition to the shared tag)
JOURNALIST_QUBE_TAGS = {Product.JOURNALIST.tag, Product.ALL.tag}
ADMIN_QUBE_TAGS = {Product.ADMIN.tag, Product.ALL.tag}
UNRELATED_QUBE_TAGS = {"some-other-tag"}

PRODUCT_FILES = {
    Product.JOURNALIST: ["journalist-workstation.json"],
    Product.ADMIN: ["admin-workstation.json"],
    Product.ALL: ["journalist-workstation.json", "admin-workstation.json"],
}


def mock_qubes(mocker: MockerFixture, *qube_tags: set[str]) -> None:
    """Make qubesadmin.Qubes().domains contain one fake qube per tag set"""
    domains = [SimpleNamespace(tags=tags) for tags in qube_tags]
    mocker.patch("qubesadmin.Qubes", return_value=SimpleNamespace(domains=domains))


def install_product(products_path: Path, product: Product) -> None:
    for filename in PRODUCT_FILES[product]:
        (products_path / filename).write_text("{}")


def test_get_installed_product(tmp_path: Path) -> None:
    with pytest.raises(products.NoProductInstalledError):
        # nothing installed in our tmp_path yet
        products.get_installed_product(tmp_path)

    (tmp_path / "admin-workstation.json").write_text("{}")
    assert products.get_installed_product(tmp_path) is products.Product.ADMIN

    (tmp_path / "journalist-workstation.json").write_text("{}")
    assert products.get_installed_product(tmp_path) is products.Product.ALL

    (tmp_path / "admin-workstation.json").unlink()
    assert products.get_installed_product(tmp_path) is products.Product.JOURNALIST


def test_product_tags(all_vms: VMCollection) -> None:
    """
    Checks that product's tags are disjoint, but also share a common tag
    """
    from collections import defaultdict

    vms_by_tag = defaultdict(set)
    for vm in all_vms:
        for tag in vm.tags:
            if is_managed_qube(vm):
                vms_by_tag[tag].add(vm)

    product_journalist_vms = vms_by_tag[products.Product.JOURNALIST.tag]
    product_admin_vms = vms_by_tag[products.Product.ADMIN.tag]
    product_all_vms = vms_by_tag[products.Product.ALL.tag]

    # No overlap between admin and journalist workstations
    assert product_journalist_vms.isdisjoint(product_admin_vms)

    # VM in either is always tagged with a shared workstation tag
    assert product_all_vms == product_journalist_vms.union(product_admin_vms)


@pytest.mark.parametrize(
    ("qube_tags", "expected"),
    [
        ([], {Product.JOURNALIST: False, Product.ADMIN: False, Product.ALL: False}),
        (
            [UNRELATED_QUBE_TAGS],
            {Product.JOURNALIST: False, Product.ADMIN: False, Product.ALL: False},
        ),
        (
            [JOURNALIST_QUBE_TAGS],
            {Product.JOURNALIST: True, Product.ADMIN: False, Product.ALL: False},
        ),
        ([ADMIN_QUBE_TAGS], {Product.JOURNALIST: False, Product.ADMIN: True, Product.ALL: False}),
        (
            [JOURNALIST_QUBE_TAGS, ADMIN_QUBE_TAGS, UNRELATED_QUBE_TAGS],
            {Product.JOURNALIST: True, Product.ADMIN: True, Product.ALL: True},
        ),
        # A qube with only the shared tag doesn't make either sub-product provisioned
        (
            [{Product.ALL.tag}],
            {Product.JOURNALIST: False, Product.ADMIN: False, Product.ALL: False},
        ),
    ],
    ids=["no-qubes", "unrelated-only", "journalist-only", "admin-only", "both", "shared-tag-only"],
)
def test_product_is_provisioned(
    mocker: MockerFixture, qube_tags: list[set[str]], expected: dict[Product, bool]
) -> None:
    mock_qubes(mocker, *qube_tags)
    for product, is_provisioned in expected.items():
        assert product.is_provisioned is is_provisioned, product


@pytest.mark.parametrize(
    ("installed", "qube_tags", "expected"),
    [
        (Product.JOURNALIST, [JOURNALIST_QUBE_TAGS], Product.JOURNALIST),
        (Product.ADMIN, [ADMIN_QUBE_TAGS], Product.ADMIN),
        (Product.ALL, [JOURNALIST_QUBE_TAGS, ADMIN_QUBE_TAGS], Product.ALL),
        # Both installed, but only one provisioned: fall back to that one
        (Product.ALL, [JOURNALIST_QUBE_TAGS], Product.JOURNALIST),
        (Product.ALL, [ADMIN_QUBE_TAGS], Product.ADMIN),
        # Only one installed: the other product's qubes are ignored
        (Product.JOURNALIST, [JOURNALIST_QUBE_TAGS, ADMIN_QUBE_TAGS], Product.JOURNALIST),
        (Product.ADMIN, [JOURNALIST_QUBE_TAGS, ADMIN_QUBE_TAGS], Product.ADMIN),
    ],
)
def test_get_provisioned_product(
    tmp_path: Path,
    mocker: MockerFixture,
    installed: Product,
    qube_tags: list[set[str]],
    expected: Product,
) -> None:
    install_product(tmp_path, installed)
    mock_qubes(mocker, *qube_tags)
    assert products.get_provisioned_product(tmp_path) is expected


@pytest.mark.parametrize(
    ("installed", "qube_tags"),
    [
        (Product.JOURNALIST, []),
        (Product.ADMIN, []),
        (Product.ALL, []),
        (Product.ALL, [UNRELATED_QUBE_TAGS]),
        # Installed product doesn't match what's provisioned
        (Product.JOURNALIST, [ADMIN_QUBE_TAGS]),
        (Product.ADMIN, [JOURNALIST_QUBE_TAGS]),
    ],
)
def test_get_provisioned_product_none_provisioned(
    tmp_path: Path, mocker: MockerFixture, installed: Product, qube_tags: list[set[str]]
) -> None:
    install_product(tmp_path, installed)
    mock_qubes(mocker, *qube_tags)
    with pytest.raises(products.NoProductProvisionedError):
        products.get_provisioned_product(tmp_path)


def test_get_provisioned_product_none_installed(tmp_path: Path, mocker: MockerFixture) -> None:
    mock_qubes(mocker, JOURNALIST_QUBE_TAGS, ADMIN_QUBE_TAGS)
    with pytest.raises(products.NoProductInstalledError):
        products.get_provisioned_product(tmp_path)
