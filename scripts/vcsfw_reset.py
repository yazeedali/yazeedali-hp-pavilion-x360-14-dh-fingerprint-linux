#!/usr/bin/env python3
"""Factory-reset a Synaptics/Validity 06cb:00cb fingerprint sensor.

Sequence, taken from python-validity (sensor.factory_reset) and from the
libfprint MR 626 history (validity_pair.c before commit 6d87d3ac):

    init.bin  ->  reset.bin  ->  0x10 + 0x61 zero bytes  ->  reboot (05 02 00)

The data files installed by libfprint-validity-data carry a 32-byte
HMAC-SHA256 trailer (validity_data.c: data_len = length - 32); the trailer
is stripped before anything is sent, exactly as the driver does.

Default mode is a DRY RUN: it checks the files and finds the device and
sends NOTHING. Pass --execute to actually erase the sensor flash.

This script has been syntax-checked only. It has NOT been run against
hardware by its author.
"""
import hashlib
import os
import struct
import sys

import usb.core
import usb.util

DATA_DIR = "/usr/share/libfprint/validity/06cb_00cb/"
HMAC_LEN = 32
EP_OUT, EP_IN = 0x01, 0x81
EXECUTE = "--execute" in sys.argv


def load(name, payload_size):
    raw = open(DATA_DIR + name, "rb").read()
    if len(raw) != payload_size + HMAC_LEN:
        sys.exit("%s: expected %d bytes (payload %d + %d HMAC), got %d"
                 % (name, payload_size + HMAC_LEN, payload_size, HMAC_LEN, len(raw)))
    return raw[:-HMAC_LEN]


init = load("init.bin", 581)
reset = load("reset.bin", 11973)
erase = b"\x10" + b"\x00" * 0x61
reboot = bytes([0x05, 0x02, 0x00])

for label, blob in (("init", init), ("reset", reset), ("erase", erase), ("reboot", reboot)):
    print("%-7s %6d bytes  sha256 %s" % (label, len(blob), hashlib.sha256(blob).hexdigest()[:16]))

dev = usb.core.find(idVendor=0x06CB, idProduct=0x00CB)
if dev is None:
    sys.exit("06cb:00cb not found")
print("device found: bus %d address %d" % (dev.bus, dev.address))

if not EXECUTE:
    print("DRY RUN OK. Nothing was sent to the sensor.")
    print("Re-run with --execute only after you have reviewed this script.")
    sys.exit(0)

if os.geteuid() != 0:
    sys.exit("run as root (sudo)")
answer = input("This ERASES the sensor flash (stored fingerprints and pairing). Type ERASE to continue: ")
if answer != "ERASE":
    sys.exit("aborted, nothing was sent")

try:
    if dev.is_kernel_driver_active(0):
        dev.detach_kernel_driver(0)
except (usb.core.USBError, NotImplementedError):
    pass
usb.util.claim_interface(dev, 0)


def cmd(name, data, must_succeed=True, timeout=30000):
    dev.write(EP_OUT, data, timeout=timeout)
    rsp = bytes(dev.read(EP_IN, 100 * 1024, timeout=timeout))
    status = struct.unpack("<H", rsp[:2])[0] if len(rsp) >= 2 else None
    print("%s: status=%s response=%d bytes" % (name, "none" if status is None else hex(status), len(rsp)))
    if must_succeed and status != 0:
        sys.exit("%s failed -- STOPPING. Nothing further was sent. Send this output to Claude." % name)
    return rsp


cmd("init", init, must_succeed=False)   # python-validity does not assert on init
cmd("reset_blob", reset)
cmd("erase 0x10", erase)

print("sending reboot (the device is expected to drop off the bus)")
try:
    dev.write(EP_OUT, reboot, timeout=5000)
except usb.core.USBError as e:
    print("reboot write ended with: %s (expected)" % e)

print("done. Wait ~10 seconds, check `lsusb | grep 06cb`, then run enroll from the libfprint build dir.")
