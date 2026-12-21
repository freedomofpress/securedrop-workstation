# changelog

## 2.0.0-rc3

* Admin Workstation
  * Standalone `import --from keepassxc` to import only a KeePassXC database (#2092)
  * Set relative path for securedrop_app_gpg_public_key in site-specific (#2106)

* Internal and development
  * Explicitly set chmod on README + LICENSE in RPMs (#2088)

## 2.0.0-rc2

* Admin Workstation
  * Install grub2-pvh-xen for grsec kernel to work (#2043)
  * Don't set sd-admin-usb internal (through inheritance) (#2052)
  * Add launcher for sd-admin-usb Files (#2069)
  * Increase sd-admin's private volume to 10G (#2064)
  * Update dom0 launchers with Tor Browser change (#2076)

* Journalist Workstation
  * Use vault for securedrop-submission-key export --target=usb (#2036)
  * Keep sd-workstation catch-all denies during the 2.0.0 upgrade (#2033)
  * tails-import: also copy over journalist keepassxc db (#2039)

* Common
  * Update only provisioned products (#2063)
  * Simplify Tails import instructions (#2075)

* Internal and development
  * [OpenQA fix] dev: stop copying submission key to Salt tree (#2057)
  * Allow running revert_dom0_menu() multiple times during uninstall (#2072)

## 2.0.0-rc1

This release introduces the SecureDrop Admin Workstation, which fully replaces
all the needs for the equivalent Tails Drive. They can be installed separately
or installed on the same system under certain circumstances. Please refer to the
documentation for full details.

* Admin Workstation:
  * Persist tor data and home in `sd-admin` (#1909)
  * Add `sd-admin-vault` with KeePassXC for administrator secrets (#1884)
  * In `sd-admin-vault` persist only data only in ~/Persistent (#1968)
  * Add RPC policies for Admin Workstation (#1851)
  * Add `sd-admin-usb` for USB operations, including creating Export Devices with GNOME Disks (#1966, #2030)
  * Base `sd-admin` template on `debian-13-minimal` with grsec kernel (#1849)
  * Install admin packages in admin template (#1852, #1882)
  * Provision with `securedrop-manage apply [--target admin]` (#1899)
  * Validate with `securedrop-manage validate [--target admin]` (#1898)
  * Import configuration and KeePassXC database from a Tails Admin Workstation USB with
    `securedrop-manage import --from tails --target admin` (#1897, #1985, #1997)
  * Add admin applications to the Qubes menu (as favorites) (#1929, #1978, #1979, #1986, #2012)
  * Allow provisioning Journalist and Admin Workstations independently on the same computer, sharing the `sys-*` qube setup (#1888, #1972)

* Journalist Workstation:
  * Add `sd-journalist-vault` for journalist secrets instead of the general-purpose `vault` (#1960)
  * Rename `sd-workstation` tag to `sd-journalist` where appropriate and limit `securedrop.Log` to journalist qubes (#2010)
  * Remove leftover Debian 12 (Bookworm) templates (#1926)
  * Add `securedrop-submission-key generate` to create the Submission Key in dom0 (#1886, #1954)
  * Add `securedrop-submission-key export` to export the public key to a USB drive or `sd-admin` (#1946)
  * Store `config.json` and `sd-journalist.sec` in `~/.config/securedrop-manage/` so they are included in Qubes backups (existing files are moved automatically) (#1861)

* Common:
  * Rename `sdw-admin` to `securedrop-manage`, with legacy commands still available (#1879)
  * Drop `--` from `--apply`, `--validate`, `--uninstall`; Rename `--configure` to `import --from tails` subcommands; Add `--target journalist|admin|all`. (#1918, #1984, #1959, #1961)
  * Update all templates tagged `sd-updater`, including newsroom-created templates (#1857)
  * Move the updater, launcher, notifier and login prompt to `securedrop-dom0-manager` (#1863, #1923, #1925, #1927, #1933)
  * Create way to check for installed workstation products (#1866, #1940)
  * Make updater not launch Inbox at end in certain cases (#1893)
  * Make `uninstall` work for both workstation products (#1870, #1885)
  * Do not stage the Submission Private Key in the Salt tree by @poorniamlu210-max (#2016, #2026)

* Internal and development:
  * Drop PyQt5 support (#1892)
  * Remove Salt files on RPM uninstall and drop `clean-salt` (#1873)
  * Add ADR for updater migrations (#1834)
  * Add ADR that discusses Debian 13 upgrade issues and fixes (#1848)
  * Add ADRs on shared `sys-*` qubes and separate admin/journalist vaults (#1890, #1891)
  * Run `rpmlint` against built RPMs (#1824)
  * Remove obsolete `sdlog.conf` (#1869)
  * Remove reference to obsolete `sd-dom0-crontab.sls` (#1889)
  * Remove unused apt-prod and apt-test signing keys from Salt (#1859)
  * Add `make dev-all` and `make staging-all` targets (#1943)
  * Add `--admin` support to `try-client-pr` and rename it to `try-pr` (#1896)
  * `local-yum-server`: warn when VM dependencies are missing (#1844)
  * Reorganize tests and implement coherent skip markers (#1917)
  * Add tests for the Admin Workstation (#1981, #1998, #2000, #2002, #2003, #2005)
  * Add OpenQA admin variant (#1895)
  * Add tests for Tails import (#1877, #1948), LUKS export (#1935) and USB auto-attachment (#1988)
  * Add sdw-admin tests (#1839)
  * Template upgrade unit tests (#1754)
  * Wait for preloaded disposables to reset after switching default_dispVM (#1939)
  * Disable parallel tests in CI (#1845)
  * Show qube names in test failures (#1975)
  * Make the JUnit XML report ASCII-only (#1976)
  * Minor test improvements and fixture renames (#1838, #1876, #1913, #2018)
  * Bump certifi from 2026.7.22 to 2026.10.18 (#1969)

## 1.9.2

* Update to Fedora 44

## 1.9.1

This release contains a high-priority security fix.

* Harden device auto-attachment: move logic to dom0 ([GHSA-mp93-xwqc-7rm5](https://github.com/advisories/GHSA-mp93-xwqc-7rm5))

## 1.9.0

This release focused on hardening some edge-cases updater issues discovered during
the 1.8.0 release.

* Obtain list of templates to update on the fly instead of hardcoding (#1793)
* Do not run dom0 states independently if full migration is needed (#1784)
* Use %triggerun to enable migration flag for all pre-1.8.0 upgrades (#1783)
* Remove "whonix removal" code (#1748)
* Prevent qubes.USBAttach ask from overwriting other policies by @mausamrijall (#1825)

* Internal and development:
  * Rename sd-admin's template use `debian-13` in name (#1749)
  * release.md: add step about setting migration flag (#1760)
  * Use Debian 13 in CI (#1808)
  * Use shellcheck-py package (#1826)
  * Have `make test-launcher` fully pass locally (#1802)
  * Don't have any wildcard versions in pyproject.toml (#1809)
  * Deploy locally built RPMs as a server (for updater testing) (#1804)
  * ci: add semgrep workflow (#1770)
  * ci: remove semgrep workflow (#1820)
  * Skip test_mock_device_attach_deny for now because it's broken (#1774)
  * Add retroactive ADR for the updater's purpose (#1832)
  * Undo dependabot grouping (#1794)
  * Bump requests from 2.33.1 to 2.34.2 (#1801)
  * Bump mypy-extensions from 1.0.0 to 1.1.0 (#1798)
  * Bump anyio from 4.13.0 to 4.14.2 (#1814)
  * Bump pluggy from 1.5.0 to 1.6.0 (#1819)
  * Bump markdown-it-py from 4.0.0 to 4.2.0 (#1812)
  * Bump face from 26.0.0 to 26.0.1 (#1810)
  * Bump tomli from 2.0.2 to 2.4.1 (#1811)
  * Bump sse-starlette from 3.4.1 to 3.4.8 (#1830)
  * Bump python-debian from 0.1.49 to 1.1.1 (#1829)
  * Bump pydantic-settings from 2.14.0 to 2.14.2 (#1828)
  * Bump certifi from 2026.4.22 to 2026.7.22 (#1827)
  * Bump cryptography from 47.0.0 to 50.0.0 (#1835)

## 1.8.0

This release focused on upgrading SecureDrop Workstation qubes from Debian 12 (Bookworm)
to Debian 13 (Trixie). Some document viewer applications have been replaced and others
updated with major visual changes.

* Update SDW templates to Debian 13 (Trixie) (#1719, #1739, #1759)
* Include 4.2 'sdw-upgrade' script (previously unreleased in Qubes 4.3) (#1653, #1687, #1693)

* Internal and development:
  * Rename templates to `sd-inbox-*`/`sd-viewer-*` (#1737)
  * Inbox now requires two tabs to move from the password field to TOTP (#1726)
  * Finish removing (mostly internal) SecureDrop Client Classic references now that Inbox is the default (#1721)
  * Stop writing update flags to sd-app (used in SecureDrop Client Classic) (#1637)
  * Fix install across different versions in the prep script (#1747)
  * Remove Qubes 4.2 references; build for Qubes 4.3 by default; bump min. Python to 3.13 (#1724)
  * Replace `handle-upgrade` with combination of `prohibit-start` and preloaded disps. disabling (#1744)
  * Disable dom0 highstate to work around updater bugs with template switches (#1769)
  * Fix `make staging` under Qubes 4.3 (#1728)
  * Enable dependency cooldowns within poetry (#1717)
  * Add semgrep check for Salt pitfalls (`watch`, `cmd.wait`) (#1666)
  * Use installed validation script for `make dev`/`make staging` (#1681)
  * Fix nightlies when there's only one version; run commit-and-push job in dry-run mode (#1745)
  * Remove obsolete Inbox special-casing in try-client-pr (#1741)
  * Add sd-printers to documentation and other locations (#1613)
  * Salt: avoid running sd-dom0-files.sls twice (#1586)
  * Bump idna from 3.13 to 3.15 (#1694)
  * Bump actions/checkout from 6 to 7 (#1742)
  * Bump actions/dependency-review-action from 4 to 5 (#1674)
  * Bump actions/github-script from 8 to 9 (#1617)
  * Add type annotations for Python code (#1625, #1656)

## 1.7.1

* Stop installing securedrop-client and hide it (#1683)
* fix hardware-dependent breakage when upgrading Fedora templates (#1691)

## 1.7.0

This release primarily completes Qubes 4.3 support and takes advantage of the new features it brings.

* Qubes 4.3 support:
  * Qubes 4.3 base compatibility improvements (#1373)
  * Adjust headline font weight for Qt6 (#1654)
  * Skip launching SecureDrop Workstation updater during Qubes in-place upgrade (#1616)
  * Deny device attachment to all VMs except sd-devices and sd-printers (#1553)
  * Enable custom-persist for sd-app, sd-gpg and sd-log, making them semi-disposable (#1555, #1651, #1662, #1664)
  * Suppress security warning on desktop launcher (#1582)
* Import sd-gpg secret key from dom0 on boot via qrexec, replacing Salt configuration (#1521)
* Internal and development:
  * Add security note clarifying ANSI character handling is intentional (#1609, #1624)
  * Simpler RPM spec declaration (#1565)
  * Remove erroneous double-slash in .spec install path (#1575)
  * Test preloading of sd-viewer disposable qubes on Qubes 4.3+ (#1557)
  * Set dependabot update cooldown to 7 days (#1595)
  * Introduce basic but incomplete structure for sd-admin VM (#1572)
  * Add semgrep for SaltStack regression tests (#1640)
  * Set fail-fast: false on OpenQA jobs (#1583)
  * Bump actions/upload-artifact from 6 to 7 (#1615)
  * Bump actions/download-artifact from 7 to 8 (#1587)
  * Bump actions/create-github-app-token from 2 to 3 (#1614)

## 1.6.2

* Stop installing securedrop-client and hide it (#1683)
* complete sdw-upgrade script (#1687, #1693)

## 1.6.1

This release enables upgrading to Qubes 4.3; please review the migration guide for detailed instructions.

* Switch to Fedora 43 (#1638)
* Internal:
  * Rename CI jobs and run against 4.3 (#1373)
  * Add upgrade prep script draft (#1653)

## 1.6.0

This release switches to using the [new SecureDrop Inbox](https://securedrop.org/news/securedrop-inbox-is-coming/)
by default, which is a rewrite of the SecureDrop Client using a new framework
(Electron), a more efficient sync system, plus many UX improvements and
[new features](https://securedrop.org/news/new-features-in-securedrop-inbox/).

* Install and default to SecureDrop Inbox (#1534, #1619, #1622)
* Suppress GPG prompt (#1466)
* Qubes 4.3 support:
  * Start building Qubes 4.3 (Fedora 41) nightlies (#1485, #1489)
  * PyQt6 compatibility (#1495, #1622)
* Internal and development:
  * Add switch-apt-source script to flip between APT repos (#1449)
  * Add missing `qubes-dom0-update --clean` calls in dev setup (#1468)
  * Improvements to OpenQA jobs (#1472, #1473, #1483, #1491, #1493, #1504, #1509, #1515, #1524, #1544, #1546, #1548)
  * Migrate tests to pytest (#1487, #1512, #1525, #1537, #1542)
  * Bump actions/checkout from 5 to 6 (#1496)
  * Bump actions/download-artifact from 4 to 7 (#1462, #1518)
  * Bump actions/upload-artifact from 4 to 6 (#1463, #1519)
  * Fix clock skew on `make dev` RPM build (#1501)
  * Fix first-run `make dev` via dom0 keyring (#1500)
  * Improve `try-client-pr` (#1497, #1551, #1560)
  * Add `make run-app` (#1520)
  * Sleep before pushing nightlies (#1529)
  * Add architecture decision records (ADR) (#1527)
  * Have a deeper `make clean` (#1531)
  * Update tests for repo baseurl including `$releasever` (#1533)

## 1.5.2

This release contains a low-priority security fix. We are not aware of any
exploitation in the wild.

* Move printers out of sd-devices into a dedicated sd-printers VM

## 1.5.1

* Update sdw-admin configure action to check for packaged Tails config (#1506)

## 1.5.0

This release introduced two key changes:
1. Removal of `sd-whonix`: in the previous release
[we had switched the Tor connectivity](https://securedrop.org/news/securedrop-workstation-1_4_0-released/)
to happen directly in `sd-proxy` instead of needing `sd-whonix`. In this release,
we remove the remaining dependencies that the SecureDrop Workstation had on Whonix
templates. Please note that Whonix will still be installed as it is a default
configuration in Qubes.
2. Simplification of installation procedures, enabled by the publication of a
`securedrop-workstation-keyring` package in the Qubes-contrib repo. More
information on this can be found in [this blog post](https://securedrop.org/news/bootstrapping-securedrop-workstation-via-qubes-contrib/).

* Update flow diagram and README to reflect removal of sd-whonix (#1434)
* Remove sd-whonix and whonix-gateway FPF packages and repos (#1415, #1448)
* Create bootstrap make target for keyring installation (#1405)
* Configure dom0 rpm repo settings via bootstrap rpm package (#1210)
* Make grub2-xen-pvh a dependency of dom0 config rpm (#1211)
* Merge keyring feature branch (#1450)
* Revert "internal" setting for sd-proxy (#1425)

*  Internal and development
    * Fix test_proxy_config (#1427)
    * Add release template (#1418)
    * Point to FPF's fork of OpenQA tests (#1435)
    * Update nightlies GHA workflow to use more narrowly-scoped GH app (#1439)
    * Simplify and improve testing of apt sources (#1440)
    * Add install-rpm target that installs dom0 config rpm and dependencies (#1416)

## 1.4.0

* Connect to Tor directly in sd-proxy, using Arti, instead of through sd-whonix (#1414, #1427)
* Unmark sd-proxy as "internal" to allow user-initiated restarts (#1425, #1427)
* Fix bug where Fedora would unecessarily be updated twice (#1280, #1400)
* Perform salt 'migration' to fix device auto-attach (#1422)

* Internal and development
  * Remove individual VM provisioning targets from Makefile (#1390)
  * Display OpenQA Tests Results / Links as GitHub PR Checks (#1363)
  * Remove obsolete project.json and add GHA for dependency review (#1401)
  * Bump GitHub actions/checkout from 4 to 5 (#1403)
  * Run launcher tests dom0 (#1362)
  * Add nightly OpenQA run (#1407)

## 1.3.0

* Update Fedora base template to `fedora-42-xfce` (#1383)
* Add `--configure` option to `sdw-admin` to simplify installation (#1349)
* Start sd-proxy VM before starting client (#1340)

* Internal and development
  * Use `quay.io` to pull fedora images for CI and build proceses (#1387, #1388)
  * Update `poetry` to version 2.1.1 (#1368)
  * Use OpenQA for testing (#1343, #1350, #1356)
  * Updated tests against qubes-rpc to use `qrexec-policy-graph` (#1346, #1352)
  * Updated dom0 tests to use pytest (#1329)
  * Added script to build and deploy test packages from a PR (#1290)
  * version updater script fixes (#1318)

## 1.2.1

* Disable SELinux to work around failed update of Fedora templates (#1370)

## 1.2.0

This release mainly enables support for driverless printing, which
the upcoming SecureDrop Client release will make use of. It
also lays the groundwork for future Whonix releases.

* Enable driverless printing on sd-devices (#1235)
* Delegate Whonix-related qubes setup to upstream formulas (#1227, #1295)

* Internal and development
  * Update README to reflect open beta phase (#1283)
  * Minor test fixes (#1297, #1293)
  * Code comments fixes (#1277)
  * Makefile: do make <vm> work again (#1281)
  * Fix development-facing autologin #1275

## 1.1.2

* Remove `sd-retain-logvm` (#1285)

## 1.1.1
   - Run qubes-vm-update as gui user during Fedora VM provisioning (#1260)

## 1.1.0
   - Set up sd-log at the same time as other VMs (#1253)
   - Enforce template setting via qvm-prefs (#1226)
   - Revert "internal" setting for sd-app and sd-devices (#1216)
   - Bump supported Fedora version to Fedora-41 (#1221)
   - Remove nopat kernelopt (#1172)
   - Add additional Submission Key validation checks in SDWConfigValidator (#1205)
   - Provisioning/configuration tooling improvements (#1159)
   - Updater improvements (#1165)
   - Use systemd timer instead of Salt for sdw-notify (#1088)
   - Remove Salt orchestration of libreoffice and handle via Debian packages (#1162)

## 1.0.2

This release is in response to a security issue in the logging component of
SecureDrop Client (CVE-2025-24889), please see our advisory for more details.

A manual step will be needed to apply this update; please follow
[these instructions](https://workstation.securedrop.org/en/stable/admin/reference/troubleshooting_updates.html#expired-securedrop-signing-key)
to retrieve the updated expiry date for our release signing key.
If you need help or have any questions with this step, please reach out.

* Recreate sd-log VM from scratch; save backup in new sd-retain-logvm VM
* Update dom0 release signing key expiry to May 2027

Note that the 1.0.1 version was skipped because of an issue while preparing this release.

## 1.0.0

This is the first release targeting Qubes 4.2 and will require
a full reinstall. As we have reached 1.0.0, we are transitioning
from a closed pilot to an open beta program. If you are interested
in using SecureDrop Workstation, please reach out to us via the
[support portal](https://docs.securedrop.org/en/stable/getting_support.html).

* Add Qubes 4.2 support (#970, #976, #983, #987, #993, #995, #1126)
* Create base template by cloning debian-12-minimal template (#970)
* Switch to new [RPC .policy file format](https://www.qubes-os.org/doc/qrexec/#policy-files) (#990)
* Add scalable version of SecureDrop icon (#974)
* Update for proxy v2 (#1026)
* Update release signing key expiry to May 2027 (#1046)
* Integrate Qubes 4.2 updater into ours (#1023, #1128, #1142)
* Require securedrop-workstation-dom0 RPM updates (#1054)
* Make our VMs internal, hiding their applications from the menu (#857, #1098)
* Set all VMs `default_dispvm` to None except sd-app and verify that (#1068, #1084)
* Move to Fedora 40 base system template (#1078)
* Support viewing `*.webp` images (#614)
* Set menu items for sd-devices and sd-whonix (#1112)
* Ensure and verify files in built RPM have their mtime clamped (#1114)

* Provisioning:
  * Set vm-config features for sd-app, sd-proxy, sd-whonix (#1001)
  * Enable/disable systemd timers via systemctl --user (#974)
  * Package some dom0 files in RPM instead of provisioning via Salt (#1030)
  * Provision deb822-style apt sources list (#1005)
  * Remove configuration templating for sd-app (#1037)
  * Rely on systemd services for securedrop-log's provisioning (#840)
  * Configure environment-specific services in dom0 via systemd (#1038, #1056)
  * Move all Salt provisioning files into `/srv/salt/securedrop_salt` (#1048)
  * Remove MIME overrides from Salt and make sd-proxy disposable (#1043)
  * Configure sd-whonix by a package and QubesDB (#1051)

* Testing:
  * Update sd-devices test to check for udisks2, not cryptsetup (#954)
  * Skip tests that check packages are up to date in CI (#984)
  * Add sd-viewer test that verifies mime symlink (#1018)
  * Add functional RPC tests (#1027)
  * Test desired state of Linux Security Module configuration (#1082)
  * Improve sd-gpg test (#1085)
  * Verify grsec kernel and paxctld is running in all VMs (#1092)
  * Add checks for expected VMs under `@tag:sd-workstation` (#1095)

* Internal and development:
  * Add feature, bug report and architectural proposal templates (#962, #963)
  * Update apt-test.freedom.press signing key (#972)
  * Push nightlies to securedrop-yum-test (#955)
  * Enable GitHub's merge queue (#985)
  * Remove unused copy-rpm-repo-pubkey.sh script from repo (#997)
  * Rename desktop entry after freedesktop specifications (#974)
  * Switch to poetry, split up `make install-deps` (#1007, #1014)
  * Clean up shebangs so they don't need mangling (#1012)
  * Rename all Python files to end in .py (#1019)
  * Don't hide output during `make clone`'s `make build-rpm` step (#1021)
  * Stop using assert in validate_config.py (#1025, #1064)
  * Add ruff, remove flake8, black, isort, bandit (#1028)
  * Remove `--keep-template-rpm` flag (#1067)
  * Fix update_version.sh (#1074)
  * Update README to include information about new repository structure (#1072)
  * Update lookup path for Notify.py update script (#1108)
