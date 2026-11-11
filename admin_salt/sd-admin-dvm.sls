# -*- coding: utf-8 -*-
# vim: set syntax=yaml ts=2 sw=2 sts=2 et :

##
# sd-admin-dvm
# ========
#
# Networkless disposable template. sd-admin-usb-attach (dom0) attaches
# each new USB device to a fresh disposable based on it.
#
# N.B. this qube must NOT have the "sd-admin-usb" tag: sd-admin is allowed
# to run commands in qubes with that tag, and the disposable template's
# home directory persists into all of its disposables.
##

include:
  - admin_salt.sd-admin-template

sd-admin-dvm:
  qvm.vm:
    - name: sd-admin-dvm
    - present:
      - label: red
      - template: sd-admin-debian-13
    - prefs:
      - template: sd-admin-debian-13
      - netvm: ""
      - autostart: false
      - default_dispvm: ""
      - template_for_dispvms: True
      - virt-mode: pvh
      - kernel: "pvgrub2-pvh"
    - features:
      - enable:
        - service.paxctld
    - tags:
      - add:
        - sd-workstation
        - sd-admin
    - require:
      - qvm: sd-admin-debian-13
