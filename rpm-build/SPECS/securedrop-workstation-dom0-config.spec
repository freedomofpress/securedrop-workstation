Name:           securedrop-workstation-dom0-config
Version:        2.0.0~rc3
Release:        1%{?dist}
Summary:        SecureDrop Workstation

# For reproducible builds:
#
#   * Ensure that SOURCE_DATE_EPOCH env is honored and inherited from the
#     last changelog entry, and enforced for package content mtimes
%define source_date_epoch_from_changelog 1
%define use_source_date_epoch_as_buildtime 1
%define clamp_mtime_to_source_date_epoch 1
#   * By default, changelog entries for the last two years of the current time
#     (_not_ SOURCE_DATE_EPOCH) are included, everything else is discarded.
#     For easy reproducibility we'll keep everything
%define _changelog_trimtime 0
%define _changelog_trimage 0
#   * _buildhost varies based on environment, we build with containers but
#     ensure this is the same regardless
%global _buildhost %{name}
#   * optflags is for multi-arch support: otherwise rpmbuild sets 'OPTFLAGS: -O2 -g -march=i386 -mtune=i686'
%global optflags -O2 -g
# To ensure forward-compatibility of RPMs regardless of updates to the system
# Python, we disable the creation of bytecode at build time via the build
# root policy.
%undefine py_auto_byte_compile

License:        AGPL-3.0-or-later
URL:            https://github.com/freedomofpress/securedrop-workstation

BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  systemd-rpm-macros

# This package installs all standard VMs in Qubes
Requires:   qubes-mgmt-salt-dom0-virtual-machines
Requires:   securedrop-workstation-keyring
Requires:   grub2-xen-pvh
Requires:   qubes-gpg-split-dom0
Requires:   securedrop-dom0-manager = %{version}-%{release}

%description
This package contains VM configuration files for the Qubes-based
SecureDrop Workstation project. The package should be installed
in dom0, or AdminVM, context, in order to manage updates to the VM
configuration over time.

%package -n securedrop-admin-dom0-config
Summary:        SecureDrop Admin
Requires:       qubes-mgmt-salt-dom0-virtual-machines
Requires:       grub2-xen-pvh
Requires:       securedrop-dom0-manager = %{version}-%{release}
%description -n securedrop-admin-dom0-config
This package contains VM configuration files for the Qubes-based
SecureDrop Admin project. The package should be installed
in dom0, or AdminVM, context, in order to manage updates to the VM
configuration over time.

%package -n securedrop-dom0-manager
Summary:        SecureDrop Manager
Requires:       python3-dnf
Requires:       python3-pyqt6
%description -n securedrop-dom0-manager
Shared management, updating and launching code for the SecureDrop
Journalist and Admin Workstations.

%build
# Nothing to build; rpmbuild is invoked with --build-in-place
#
# set explicit perms on these (%%doc / %%license don't do it)
chmod 0644 README.md LICENSE


%install
install -m 755 -d %{buildroot}%{python3_sitelib}/securedrop_manage
install -m 755 -d %{buildroot}%{python3_sitelib}/sdw_notify
install -m 755 -d %{buildroot}%{python3_sitelib}/sdw_updater
install -m 755 -d %{buildroot}%{python3_sitelib}/sdw_util
install -m 644 securedrop_manage/*.py %{buildroot}%{python3_sitelib}/securedrop_manage/
install -m 644 sdw_notify/*.py %{buildroot}%{python3_sitelib}/sdw_notify/
install -m 644 sdw_updater/*.py %{buildroot}%{python3_sitelib}/sdw_updater/
install -m 644 sdw_util/*.py %{buildroot}%{python3_sitelib}/sdw_util/

install -m 755 -d %{buildroot}/srv/salt/
cp -a securedrop_salt %{buildroot}/srv/salt/
chmod -R u=rwX,go=rX %{buildroot}/srv/salt/securedrop_salt

install -m 755 -d %{buildroot}%{_bindir}
install -m 755 -d %{buildroot}%{_datadir}/%{name}
install -m 755 -d %{buildroot}/opt/securedrop
install -m 755 -d %{buildroot}/usr/bin/securedrop
install -m 755 files/update-xfce-settings %{buildroot}/usr/bin/securedrop/
install -m 755 files/securedrop-manage.py %{buildroot}%{_bindir}/securedrop-manage
# keep `sdw-admin` working for journalist workstations
ln -s securedrop-manage %{buildroot}%{_bindir}/sdw-admin
install -m 755 files/sdw-upgrade.py %{buildroot}%{_bindir}/sdw-upgrade
install -m 644 files/config.json.example %{buildroot}%{_datadir}/%{name}/

install -m 755 -d %{buildroot}%{_bindir}
install -m 755 -d %{buildroot}%{_datadir}/applications/
install -m 755 -d %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/
install -m 755 -d %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/
install -m 755 -d %{buildroot}%{_sharedstatedir}/%{name}/
install -m 755 -d %{buildroot}%{_userunitdir}/
install -m 755 -d %{buildroot}%{_unitdir}
install -m 755 -d %{buildroot}%{_userpresetdir}/
install -m 644 files/press.freedom.SecureDropUpdater.desktop %{buildroot}/%{_datadir}/applications/
install -m 644 files/press.freedom.SecureDropUpdater.desktop %{buildroot}/srv/salt/securedrop_salt/press.freedom.SecureDropUpdater.desktop
install -m 644 files/securedrop-128x128.png %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/securedrop.png
install -m 644 files/securedrop-scalable.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/securedrop.svg
install -m 755 files/sdw-updater.py %{buildroot}%{_bindir}/sdw-updater
install -m 755 files/sdw-notify.py %{buildroot}%{_bindir}/sdw-notify
install -m 755 files/sdw-login.py %{buildroot}%{_bindir}/sdw-login
install -m 644 files/sdw-notify.service %{buildroot}%{_userunitdir}/
install -m 644 files/sdw-notify.timer %{buildroot}%{_userunitdir}/
install -m 755 files/securedrop-submission-key.py %{buildroot}%{_bindir}/securedrop-submission-key
install -m 644 files/securedrop-logind-override-disable.service %{buildroot}%{_unitdir}/
install -m 644 files/94-securedrop-dom0-manager-user.preset %{buildroot}%{_userpresetdir}/
install -m 644 files/95-securedrop-systemd-user.preset %{buildroot}%{_userpresetdir}/

install -m 755 -d %{buildroot}/etc/qubes/policy.d/
install -m 644 files/31-securedrop-journalist.policy %{buildroot}/etc/qubes/policy.d/
install -m 644 files/32-securedrop-journalist.policy %{buildroot}/etc/qubes/policy.d/
install -m 644 files/36-securedrop-journalist.policy %{buildroot}/etc/qubes/policy.d/
# Transitional denies keyed on sd-workstation, kept at their 1.9.x paths so the
# upgrade replaces them in place; see files/32-securedrop-workstation.policy
install -m 644 files/32-securedrop-workstation.policy %{buildroot}/etc/qubes/policy.d/
install -m 644 files/36-securedrop-workstation.policy %{buildroot}/etc/qubes/policy.d/

# USB attachment handling
install -m 755 files/securedrop-usb-attach.py %{buildroot}/usr/bin/securedrop-usb-attach
install -m 644 files/securedrop-usb-attach.service %{buildroot}%{_userunitdir}/

# Install qrexec service for journalist secret keys
install -m 755 -d %{buildroot}/etc/qubes-rpc/
install -m 755 files/securedrop.GetSecretKeys.py %{buildroot}/etc/qubes-rpc/securedrop.GetSecretKeys

install -m 755 -d %{buildroot}/usr/share/securedrop/icons
install -m 644 files/securedrop-128x128.png %{buildroot}/usr/share/securedrop/icons/sd-logo.png

install -m 755 -d %{buildroot}/usr/share/securedrop/products
install -m 644 files/products/*.json %{buildroot}/usr/share/securedrop/products/

install -m 755 -d %{buildroot}/etc/systemd/logind.conf.d/
install -m 644 files/10-securedrop-logind_override.conf %{buildroot}/etc/systemd/logind.conf.d/
install -m 644 files/securedrop-user-xfce-settings.service %{buildroot}%{_userunitdir}/
install -m 644 files/securedrop-user-xfce-icon-size.service %{buildroot}%{_userunitdir}/

# Shared salt configuration
cp -a securedrop_shared %{buildroot}/srv/salt/securedrop_shared
chmod -R u=rwX,go=rX %{buildroot}/srv/salt/securedrop_shared

# Admin salt configuration
cp -a admin_salt %{buildroot}/srv/salt/admin_salt
chmod -R u=rwX,go=rX %{buildroot}/srv/salt/admin_salt

# Install shared apt source templates into admin_salt so the admin package
# can reference them via salt://admin_salt/ without depending on the
# workstation package at runtime.
install -m 644 securedrop_salt/apt_freedom_press.sources.j2 %{buildroot}/srv/salt/admin_salt/
install -m 644 securedrop_salt/apt-test_freedom_press.sources.j2 %{buildroot}/srv/salt/admin_salt/

install -m 755 -d %{buildroot}/etc/qubes/policy.d/
install -m 644 files/31-securedrop-admin.policy %{buildroot}/etc/qubes/policy.d/
install -m 644 files/32-securedrop-admin.policy %{buildroot}/etc/qubes/policy.d/
install -m 644 files/36-securedrop-admin.policy %{buildroot}/etc/qubes/policy.d/

# Admin application launchers, shown in the dom0 application menu
install -m 644 files/admin-applications/*.desktop %{buildroot}%{_datadir}/applications/
install -m 755 -d %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/
install -m 644 files/admin-applications/torbrowser.png %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/

%files
%attr(755, root, root) %{_bindir}/sdw-upgrade
%{_bindir}/sdw-admin
%attr(755, root, root) %{_bindir}/securedrop-usb-attach

%{_datadir}/%{name}/config.json.example
%dir /srv/salt/securedrop_salt
/srv/salt/securedrop_salt/*
# Copied into place by securedrop-manage at provisioning time
%ghost %attr(0644, root, root) /srv/salt/securedrop_salt/config.json
%attr(755, root, root) %{_bindir}/securedrop-submission-key
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropUpdater.desktop
%{_userunitdir}/securedrop-user-xfce-settings.service
%{_userunitdir}/securedrop-user-xfce-icon-size.service
%{_userunitdir}/securedrop-usb-attach.service
%{_unitdir}/securedrop-logind-override-disable.service
%{_userpresetdir}/95-securedrop-systemd-user.preset

%attr(664, root, root) /etc/qubes/policy.d/31-securedrop-journalist.policy
%attr(664, root, root) /etc/qubes/policy.d/32-securedrop-journalist.policy
%attr(664, root, root) /etc/qubes/policy.d/36-securedrop-journalist.policy
%attr(664, root, root) /etc/qubes/policy.d/32-securedrop-workstation.policy
%attr(664, root, root) /etc/qubes/policy.d/36-securedrop-workstation.policy

# qrexec service for journalist secret keys
%attr(755, root, root) /etc/qubes-rpc/securedrop.GetSecretKeys

# Override systemd-logind settings on staging and prod systems
/etc/systemd/logind.conf.d/10-securedrop-logind_override.conf

#TODO: this is the same 128x128 icon "securedrop.png" in the datadir
/usr/share/securedrop/icons/sd-logo.png

%dir /usr/share/securedrop/products
/usr/share/securedrop/products/journalist-workstation.json

%attr(755, root, root) /usr/bin/securedrop/update-xfce-settings

%doc README.md
%license LICENSE

%files -n securedrop-admin-dom0-config
%dir /srv/salt/admin_salt
/srv/salt/admin_salt/*
%ghost %attr(0644, root, root) /srv/salt/admin_salt/config.json
%attr(664, root, root) /etc/qubes/policy.d/31-securedrop-admin.policy
%attr(664, root, root) /etc/qubes/policy.d/32-securedrop-admin.policy
%attr(664, root, root) /etc/qubes/policy.d/36-securedrop-admin.policy
%dir /usr/share/securedrop/products
/usr/share/securedrop/products/admin-workstation.json
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropAdminKeePassXC.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropAdminTorBrowser.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropSshApp.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropSshMon.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropAdminFirewallBrowser.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropAdminTerminal.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropAdminFiles.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropAdminUsbFiles.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropAdminDisks.desktop
%attr(644, root, root) %{_datadir}/applications/press.freedom.SecureDropDom0Terminal.desktop
%{_datadir}/icons/hicolor/128x128/apps/torbrowser.png

%doc README.md
%license LICENSE

%files -n securedrop-dom0-manager
%attr(755, root, root) %{_bindir}/securedrop-manage
%attr(755, root, root) %{_bindir}/sdw-login
%attr(755, root, root) %{_bindir}/sdw-notify
%attr(755, root, root) %{_bindir}/sdw-updater
%{python3_sitelib}/securedrop_manage/*.py
%{python3_sitelib}/sdw_notify/*.py
%{python3_sitelib}/sdw_updater/*.py
%{python3_sitelib}/sdw_util/*.py
%{_userunitdir}/sdw-notify.service
%{_userunitdir}/sdw-notify.timer
%{_userpresetdir}/94-securedrop-dom0-manager-user.preset
%{_datadir}/icons/hicolor/128x128/apps/securedrop.png
%{_datadir}/icons/hicolor/scalable/apps/securedrop.svg
%doc README.md
%license LICENSE
/srv/salt/securedrop_shared/*

%post
# Purge Submission Key from salt config
rm -f /srv/salt/securedrop_salt/sd-journalist.sec

# Update Salt Configuration
qubesctl saltutil.clear_cache -l quiet --out quiet > /dev/null || true
qubesctl saltutil.sync_all refresh=true -l quiet --out quiet > /dev/null || true
qubesctl top.enable securedrop_salt.sd-workstation > /dev/null ||:

# Enable service that conditionally removes our systemd-logind customizations
# on dev machines only.
# It's clumsy, but overrides to systemd services can't be conditionally applied.
# Changes take place after systemd restart.
systemctl enable securedrop-logind-override-disable.service ||:

# Customize xfce power settings and icon size.
# Power settings changes conditionally disabled in dev environments.
%systemd_user_post securedrop-user-xfce-icon-size.service
%systemd_user_post securedrop-user-xfce-settings.service

# Enable USB (auto) attachment
%systemd_user_post securedrop-usb-attach.service
# Re-apply preset on every upgrade (admin overriding is not an issue here)
if [ $1 -ge 2 ]; then
    systemctl --no-reload --global preset securedrop-usb-attach.service || :
fi


%preun
# If we're uninstalling (vs upgrading)
if [ $1 -eq 0 ]; then
    qubesctl top.disable securedrop_salt.sd-workstation ||:
    %systemd_preun securedrop-logind-override-disable.service
    %systemd_user_preun securedrop-user-xfce-icon-size.service
    %systemd_user_preun securedrop-user-xfce-settings.service
    %systemd_user_preun securedrop-usb-attach.service
fi

# This trigger allows us to conditionally run code based on the
# version we are upgrading from. The version conditional should
# be bumped whenever there is some change in the release that
# requires a full `sdw-admin --apply` run.
%triggerun -- %{name} < 2.0.0
mkdir -p /tmp/sdw-migrations
touch /tmp/sdw-migrations/admin-workstation

%post -n securedrop-admin-dom0-config
qubesctl top.enable admin_salt.sd-admin > /dev/null ||:

%post -n securedrop-dom0-manager
# Enable notification timer
%systemd_user_post sdw-notify.timer

%preun -n securedrop-dom0-manager
# If we're uninstalling (vs upgrading)
if [ $1 -eq 0 ]; then
    %systemd_user_preun sdw-notify.timer
fi

%preun -n securedrop-admin-dom0-config
# If we're uninstalling (vs upgrading)
if [ $1 -eq 0 ]; then
    qubesctl top.disable admin_salt.sd-admin ||:
fi

%changelog
* Mon Dec 21 2026 SecureDrop Team <securedrop@freedom.press> - 2.0.0~rc3-1
- See changelog.md

* Wed Dec 16 2026 SecureDrop Team <securedrop@freedom.press> - 2.0.0~rc2-1
- See changelog.md

* Thu Dec 03 2026 SecureDrop Team <securedrop@freedom.press> - 2.0.0~rc1-1
- See changelog.md

* Tue Dec 01 2026 SecureDrop Team <securedrop@freedom.press> - 1.9.2
- See changelog.md

* Tue Nov 17 2026 SecureDrop Team <securedrop@freedom.press> - 1.9.1
- See changelog.md

* Tue Sep 01 2026 SecureDrop Team <securedrop@freedom.press> - 1.9.0
- See changelog.md

* Thu Jul 16 2026 SecureDrop Team <securedrop@freedom.press> - 1.8.0
- See changelog.md

* Thu May 28 2026 SecureDrop Team <securedrop@freedom.press> - 1.7.1
- See changelog.md

* Thu May 28 2026 SecureDrop Team <securedrop@freedom.press> - 1.6.2
- See changelog.md

* Thu May 21 2026 SecureDrop Team <securedrop@freedom.press> - 1.6.1
- See changelog.md

* Wed May 13 2026 SecureDrop Team <securedrop@freedom.press> - 1.7.0
- See changelog.md

* Tue Apr 28 2026 SecureDrop Team <securedrop@freedom.press> - 1.6.0
- See changelog.md

* Thu Apr 02 2026 SecureDrop Team <securedrop@freedom.press> - 1.5.2
- See changelog.md

* Wed Dec 10 2025 SecureDrop Team <securedrop@freedom.press> - 1.5.1
- See changelog.md

* Thu Oct 16 2025 SecureDrop Team <securedrop@freedom.press> - 1.5.0
- See changelog.md

* Wed Sep 10 2025 SecureDrop Team <securedrop@freedom.press> - 1.4.0
- See changelog.md

* Tue Aug 05 2025 SecureDrop Team <securedrop@freedom.press> - 1.3.0
- See changelog.md

* Mon Jul 14 2025 SecureDrop Team <securedrop@freedom.press> - 1.2.1
- See changelog.md

* Tue May 13 2025 SecureDrop Team <securedrop@freedom.press> - 1.2.0
- See changelog.md

* Tue Apr 15 2025 SecureDrop Team <securedrop@freedom.press> - 1.1.2
- See changelog.md

* Thu Feb 27 2025 SecureDrop Team <securedrop@freedom.press> - 1.1.1
- See changelog.md

* Wed Feb 26 2025 SecureDrop Team <securedrop@freedom.press> - 1.1.0
- See changelog.md

* Mon Feb 10 2025 SecureDrop Team <securedrop@freedom.press> - 1.0.2
- See changelog.md

* Thu Jul 11 2024 SecureDrop Team <securedrop@freedom.press> - 1.0.0
- See changelog.md

* Tue Jul 2 2024 SecureDrop Team <securedrop@freedom.press> - 0.11.1
- Update the SecureDrop release signing key
- Automate signing key update in RPM database via systemd unit
- Ensure correct mtime clamping for reproducible RPMs

* Wed May 1 2024 SecureDrop Team <securedrop@freedom.press> - 0.11.0
- Use Fedora 39 base template

* Wed Feb 7 2024 SecureDrop Team <securedrop@freedom.press> - 0.10.0
- Use Whonix-17 template for sd-whonix

* Thu Nov 23 2023 SecureDrop Team <securedrop@freedom.press> - 0.9.0
- Use Fedora 38 base template

* Mon Jun 26 2023 SecureDrop Team <securedrop@freedom.press> - 0.8.1
- Update the SecureDrop release signing key

* Wed Apr 5 2023 SecureDrop Team <securedrop@freedom.press> - 0.8.0
- Use Fedora 37 base template

* Mon Nov 28 2022 SecureDrop Team <securedrop@freedom.press> - 0.7.1
- Support for nightly builds of the client

* Tue Jul 5 2022 SecureDrop Team <securedrop@freedom.press> - 0.7.0
- Fix support for Qubes 4.1

* Wed Jun 8 2022 SecureDrop Team <securedrop@freedom.press> - 0.6.3
- Add support for Qubes 4.1

* Thu Jun 2 2022 SecureDrop Team <securedrop@freedom.press> - 0.6.2
- Use Fedora 35 base template (Qubes 4.0)

* Wed Jun 1 2022 SecureDrop Team <securedrop@freedom.press> - 0.6.1
- Use Fedora 35 base template (Qubes 4.0)

* Thu Apr 7 2022 SecureDrop Team <securedrop@freedom.press> - 0.6.0
- Check for network connection before running preflight updater (#743)
- Add option to launch updater from sdw-notify script (#740)

* Mon Nov 15 2021 SecureDrop Team <securedrop@freedom.press> - 0.5.7
- Replace Fedora 33 with Fedora 34 as a default template

* Wed Oct 27 2021 SecureDrop Team <securedrop@freedom.press> - 0.5.6
- Migrate Whonix templates 15 -> 16 (Buster to Bullseye)
- Fix support for Debian Buster-based TemplateVMs during first install

* Wed Jun 9 2021 SecureDrop Team <securedrop@freedom.press> - 0.5.5
- Fix mimetype handling in DispVMs via hostname selection

* Tue Jun 1 2021 SecureDrop Team <securedrop@freedom.press> - 0.5.4
- Rotate SecureDrop Release Signing key for dom0 updates
- Replace Fedora 32 with Fedora 33 as a default template
- Upgrade sys-net, sys-firewall and sys-usb to Fedora 33
- Increase logs and show user-facing error when updater provisioning fails
- Fix session handling for power management settings

* Wed Mar 10 2021 SecureDrop Team <securedrop@freedom.press> - 0.5.3
- Prevents sd-viewer from launching disposable VMs
- Provisions default mailcap rules to enforce Fail Closed behavior

* Fri Nov 20 2020 SecureDrop Team <securedrop@freedom.press> - 0.5.2
- Fixes updater, ensuring dom0 packages are updated

* Thu Nov 19 2020 SecureDrop Team <securedrop@freedom.press> - 0.5.1
- Migrates Fedora 31 templates to Fedora 32

* Mon Nov 09 2020 SecureDrop Team <securedrop@freedom.press> - 0.5.0
- Consolidates templates into small and large
- Modifies updater UI to rerun full state if required
- Fixing log collection for first-time installs

* Tue Jul 07 2020 SecureDrop Team <securedrop@freedom.press> - 0.4.0
- Consolidates updates from two stages into one
- Makes the updater UI more compact

* Tue Jun 16 2020 SecureDrop Team <securedrop@freedom.press> - 0.3.1
- Updates SecureDrop Release Signing public key with new expiry

* Thu May 28 2020 SecureDrop Team <securedrop@freedom.press> - 0.3.0
- Upgrades sys-net, sys-firewall and sys-usb to Fedora31 TemplateVMs
- Removes package updates from sd-log AppVM config
- Permit whitelisting VMs for copy/paste & copying logs via tags
- Safely shut down sys-usb; tweak logging
- Clear Salt cache and synchronize Salt before installing/uninstalling
- Logs more VM state info in updater

* Mon Mar 30 2020 SecureDrop Team <securedrop@freedom.press> - 0.2.4
- Adjusts VM reboot order, to stabilize updater behavior

* Wed Mar 11 2020 SecureDrop Team <securedrop@freedom.press> - 0.2.3
- Aggregate logs for both TemplateVMs and AppVMs
- Add securedrop-admin --uninstall
- Optimize Fedora Template updates
- Convert sd-proxy to SDW base template

* Tue Mar 03 2020 SecureDrop Team <securedrop@freedom.press> - 0.2.2
- Start preflight updater on boot
- Poweroff workstation on lid close
- Default mimetype handling
- Disable log forwarding in sd-log

* Tue Feb 25 2020 SecureDrop Team <securedrop@freedom.press> - 0.2.1
- Fixes logging and launcher configuration due to omitted file in manifest

* Mon Feb 24 2020 SecureDrop Team <securedrop@freedom.press> - 0.2.0
- Update version to 0.2.0 in preparation for beta release
- Includes log forwarding from AppVMs to sd-log

* Tue Feb 18 2020 SecureDrop Team <securedrop@freedom.press> - 0.1.5
- Removes legacy cron job updater, replaced by preflight udpater

* Fri Feb 14 2020 SecureDrop Team <securedrop@freedom.press> - 0.1.4
- Modifies updater to allow for a configurable interval between checks

* Tue Feb 11 2020 SecureDrop Team <securedrop@freedom.press> - 0.1.3
- Adds sdw-notify script
- Sets executable bits within package specification
- Disable build root policy for bytecode generation in package spec

* Mon Feb 03 2020 Mickael E. <mickae@freedom.press> - 0.1.2
- Provides dev/staging/prod split logic.

* Fri Jan 10 2020 redshiftzero <jen@freedom.press> - 0.1.1
- First alpha release.

* Fri Oct 26 2018 Kushal Das <kushal@freedom.press> - 0.0.1-1
- First release
