# -*- coding: utf-8 -*-
# vim: set syntax=yaml ts=2 sw=2 sts=2 et :

##
# Creates the 'sd-admin' AppVM to provide tooling for admin operations
# against SecureDrop Servers (as opposed to against SecureDrop Workstation).
#
# Currently it uses sys-firewall for networking; we'll need to test
# direct connections to the hardware firewall, as well as configure Torified access.
##

{% import_json "admin_salt/config.json" as d %}

include:
  - admin_salt.sd-admin-template

sd-admin:
  qvm.vm:
    - name: sd-admin
    - present:
      - label: red
      - template: sd-admin-debian-13
    - prefs:
      - template: sd-admin-debian-13
      - netvm: sys-firewall
      - autostart: false
      - default_dispvm: ""
      - virt-mode: pvh
      - kernel: "pvgrub2-pvh"
      - devices_denied: '*******'
    - tags:
      - add:
        - sd-workstation
        - sd-admin
    - features:
      - enable:
        - service.paxctld
      - set:
        - menu-items: >-
            org.gnome.Nautilus.desktop
            xfce4-terminal.desktop
            press.freedom.SecureDropJournalistInterface.desktop
            press.freedom.SecureDropSourceInterface.desktop
            press.freedom.SecureDropSshApp.desktop
            press.freedom.SecureDropSshMon.desktop
    - require:
      - qvm: sd-admin-debian-13

sd-admin-custom-persist:
  qvm.features:
    - name: sd-admin
    - enable:
      - service.custom-persist
    - set:
      - custom-persist.tor_data: dir:debian-tor:debian-tor:0700:/var/lib/tor
      - custom-persist.tor_config: dir:root:root:0700:/etc/tor
      - custom-persist.home: /home

# Open Qubes menu to Favorites page by default and add launchers
sd-admin-dom0-menu:
  qvm.features:
    - name: dom0
    - set:
      - menu-favorites: >-
          press.freedom.SecureDropAdminKeePassXC.desktop
          press.freedom.SecureDropJournalistInterface.desktop
          press.freedom.SecureDropSourceInterface.desktop
          press.freedom.SecureDropSshApp.desktop
          press.freedom.SecureDropSshMon.desktop
          press.freedom.SecureDropAdminFirewallBrowser.desktop
          press.freedom.SecureDropAdminTerminal.desktop
          press.freedom.SecureDropAdminFiles.desktop
          press.freedom.SecureDropAdminUsbFiles.desktop
          press.freedom.SecureDropAdminDisks.desktop
          press.freedom.SecureDropDom0Terminal.desktop
          qubes-backup.desktop
      - menu-initial-page: favorites_page

# The private volume size can optionally be set in config.json
sd-admin-private-volume-size:
  cmd.run:
    - name: >
        qvm-volume resize sd-admin:private {{ d.vmsizes.sd_admin }}GiB
    - require:
      - qvm: sd-admin
