# HP Pavilion x360 14-dh (06cb:00cb) fingerprint reader on Linux

A field guide for getting the Synaptics/Validity fingerprint reader `06cb:00cb` working on Linux, written from one successful setup. **This is not a driver.** It documents how to combine existing work:

- the libfprint `validity` driver from [merge request !626](https://gitlab.freedesktop.org/libfprint/libfprint/-/merge_requests/626) (by Gary T. Giesen), not yet merged upstream,
- the [libfprint-validity-data](https://gitlab.freedesktop.org/ggiesen/libfprint-validity-data) package that goes with it,
- the factory-reset sequence from [python-validity](https://github.com/uunicorn/python-validity) (MIT), reimplemented here as a small script.

My test report on the merge request: https://gitlab.freedesktop.org/libfprint/libfprint/-/merge_requests/626#note_3820880

## Status: tested on ONE machine

| | |
|---|---|
| Laptop | HP Pavilion x360 Convertible 14-dh1xxx |
| USB ID | `06cb:00cb` (Synaptics fingerprint scanner) |
| OS | Linux Mint 22.x (Ubuntu 24.04 "noble" base) |
| libfprint | built from MR !626 at commit `fa2892d9` (1.94.100) |
| fprintd | Ubuntu's `fprintd` 1.94.3 |

Worked: enrollment, verification, `sudo` via `pam_fprintd`. In a short test, `fprintd-verify` matched 5 times out of 6.
**Not tested:** suspend/resume, lock screen, login greeter, other laptops with the same ID (`06cb:00d2`, `06cb:00b7` are listed by the driver but not tested here).

## Read this first

- **Step 6 erases the sensor's flash** (stored fingerprints and pairing keys). It is needed when the sensor was paired by another OS (usually Windows). It was run once, successfully, on one device. Use it at your own risk.
- The driver is unmerged and may change. Pin the commit you build.
- Do **not** redistribute HP's files. This guide tells you how to download them yourself.

## Steps

All commands are for Ubuntu/Mint noble. Adapt for your distro.

### 1. Check your hardware

```bash
lsusb | grep 06cb:00cb
```

### 2. Build dependencies

```bash
sudo apt install git build-essential meson ninja-build pkg-config \
  libglib2.0-dev libgusb-dev libgudev-1.0-dev libpixman-1-dev \
  libnss3-dev libcairo2-dev libgirepository1.0-dev libssl-dev \
  python3 make p7zip-full python3-usb
```

### 3. Build libfprint from MR !626 (no install yet)

```bash
git clone https://gitlab.freedesktop.org/libfprint/libfprint.git
cd libfprint
git fetch origin merge-requests/626/head:mr626
git checkout fa2892d9      # the commit tested here; newer ones may work
meson setup build -Ddoc=false -Dgtk-examples=false
ninja -C build
```

### 4. Install the data package

```bash
git clone https://gitlab.freedesktop.org/ggiesen/libfprint-validity-data.git
cd libfprint-validity-data
make generate && make verify
sudo make install        # installs to /usr/share/libfprint/validity/
```

### 5. Get the firmware from HP (do not redistribute it)

The driver expects `6_07f_hp_mis_qm.xpfwext`, whose source is documented in the driver as HP SoftPaq **sp138431**:

```bash
wget https://ftp.hp.com/pub/softpaq/sp138001-138500/sp138431.exe
7z x sp138431.exe -osp138431
sha256sum sp138431/base/6_07f_hp_mis_qm.xpfwext
# expected: 908e093f00cdd0d8a5c90925981c8e0822d5953810d77311dc8094ed25469c8e
sudo install -m 644 sp138431/base/6_07f_hp_mis_qm.xpfwext /usr/share/libfprint/validity/
```

Other HP SoftPaqs also contain a file with this name but with different content (different hashes). They were not tested.

### 6. First run, and the "different host identity" problem

Keep your finger **off** the sensor until the program asks for it. Run from the libfprint build directory:

```bash
sudo env G_MESSAGES_DEBUG=all ./build/examples/enroll 2>&1 | tee run1.log
```

- If the sensor is **empty/reset**, the driver pairs it, then you need to re-run the command: one run ends with "Device rebooting after pairing", the next with "Device rebooting after firmware upload", and the next one asks for your finger.
- If it fails with **"The sensor is paired to a different host identity"**, the sensor still holds pairing data from another system (e.g. Windows). The driver deliberately does not reset it. Then (and only then):

```bash
sudo python3 scripts/vcsfw_reset.py            # dry run, sends nothing
sudo python3 scripts/vcsfw_reset.py --execute  # asks you to type ERASE
```

Then run the `enroll` example again as above. `vcsfw_reset.py` reads `init.bin` and `reset.bin` from `/usr/share/libfprint/validity/06cb_00cb/`, strips their 32-byte HMAC trailer, and sends: init, reset blob, command `0x10`, reboot.

### 7. Use it with the system (fprintd)

Install the built library into `/usr/local` so the distro package is untouched:

```bash
cd libfprint
meson setup build-local --prefix=/usr/local --libdir=lib/x86_64-linux-gnu \
  -Ddoc=false -Dgtk-examples=false -Dudev_rules=disabled -Dudev_hwdb=disabled
ninja -C build-local
sudo ninja -C build-local install
sudo ldconfig
sudo apt install fprintd libpam-fprintd
ldd /usr/libexec/fprintd | grep fprint   # must point to /usr/local/lib/x86_64-linux-gnu/
fprintd-enroll
fprintd-verify
```

### 8. Enable it for sudo (keep a root shell open while testing)

```bash
sudo pam-auth-update     # tick "Fingerprint authentication"
sudo -k; sudo true
```

Linux Mint 22.2+ also ships **Fingwit**, which may be the better way to enable it for the lock screen and login.

## Gotchas

- **Keep one enrollment per finger.** If the sensor holds two templates for the same finger (for example one from the `enroll` example run as root and one from `fprintd`), `fprintd-verify` can fail randomly with `chip matched user_dbid=… which is not the print being verified`. Wipe with `sudo ./build/examples/clear-storage` (erases everything on the sensor), then enroll once with `fprintd-enroll`.
- The key used to pair the sensor is derived from your laptop's DMI product name and serial. If those change (board replacement, some BIOS changes) or you pair from another OS, the driver will refuse to open the sensor again.
- Windows fingerprints stored on the sensor are lost by the reset. Windows may need to re-enroll.
- After a login keyring or encrypted home is involved, a password is still needed. A fingerprint cannot unlock disk encryption.
- `/usr/local` copy of libfprint is not updated by apt. Remove it when the driver reaches your distro.

## Rolling back

```bash
sudo rm -f /usr/local/lib/x86_64-linux-gnu/libfprint-2.so*
sudo ldconfig
sudo pam-auth-update     # untick fingerprint
cd libfprint-validity-data && sudo make uninstall
```

## Privacy

Do not post your laptop's serial number or full `dmidecode` output in issues. Logs from this driver are verbose; read them before sharing.

## Credits

- Gary T. Giesen: libfprint validity driver (MR !626) and libfprint-validity-data.
- uunicorn and contributors: python-validity, on which the driver and the reset sequence are based.
- The libfprint and fprintd projects.

HP firmware and SoftPaqs belong to HP and are not included here.

## License

The scripts and text in this repository are MIT licensed. See `LICENSE`.
