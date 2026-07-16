# Xiaomi BE7000 OpenWrt fork — design

Date: 2026-07-16

## 1. Objective

Create a reproducible, reviewable OpenWrt fork for the Xiaomi BE7000 without changing or rebooting the only production router during the first iteration.

The fork will be based on current `openwrt/openwrt` `main`. The experimental `kravasuper/openwrt` branch and PR `openwrt/openwrt#20604` are sources of individual patches and evidence, not trusted firmware bases.

The first iteration produces build artifacts and verification reports only. It does not authorize UART attachment, TFTP boot, NAND writes, `sysupgrade`, MIBIB edits, bootloader updates, or changes to the production router.

## 2. Repository layout and remotes

The repository will be cloned to:

```text
/Users/gentslava/Developer/openwrt
```

Git remotes:

- `origin`: the user's GitHub fork of `openwrt/openwrt`;
- `upstream`: `https://github.com/openwrt/openwrt.git`;
- `kravasuper`: `https://github.com/kravasuper/openwrt.git`.

Development happens on a dedicated `codex/be7000-port` branch. The fork's `main` remains a clean mirror of upstream.

## 3. Source strategy

BE7000 support will be split into reviewable commits with narrow responsibilities:

1. board DTS, GPIO, LEDs, MAC and network mapping;
2. NAND and UBI description;
3. QCA8084/XPCS/clock and Ethernet initialization;
4. integrated IPQ9574 ath11k support and firmware packaging;
5. external QCN9224 ath12k firmware, board data and PCIe initialization;
6. deterministic ath12k-before-ath11k initialization if still required;
7. image profile and compressed ZSTD initramfs;
8. upgrade validation and recovery guards.

Changes from experimental branches are cherry-picked only when they are independently understood. Otherwise they are reimplemented against current upstream interfaces with a source reference in the commit message.

## 4. Build outputs

The build runs in a pinned Linux environment rather than directly on macOS. It produces:

- compressed `initramfs-uImage.itb` for future RAM-only TFTP testing;
- `sysupgrade.bin` as a diagnostic artifact, clearly marked unsafe for installation;
- package and kernel manifests;
- `sha256` checksums;
- upstream and patch commit identifiers;
- DTS and image metadata inspection reports;
- build logs sufficient to reproduce the artifacts.

No artifact is called a release until the hardware gates in this document pass.

## 5. Known production-router state

The production router currently runs QWRT R25.11.11 / QSDK 12.5 with kernel 5.4.213.

Read-only inspection established:

- board name `xiaomi,be7000`;
- 128 MiB NAND;
- a single 80 MiB `rootfs` MTD partition and a separate 28 MiB `overlay` partition;
- redundant early boot components and `BOOTCONFIG`/`BOOTCONFIG1`;
- no visible second firmware partition such as `rootfs_1`;
- boot flags remain in `APPSBLENV`, but the installed `fw_printenv` configuration reports `Bad CRC`;
- the running Wi-Fi firmware identifies the external radio as QCN9224;
- the current Qualcomm NSS/PPE/ECM acceleration and both radios are operational.

Consequences:

- a reserve firmware slot must not be assumed;
- the four-power-cycle fallback described for some stock/DD-WRT layouts must not be assumed;
- a custom `sysupgrade` on the current layout would overwrite the only visible root filesystem;
- changing MIBIB to create slots is outside the safe scope without a proven hardware recovery path.

## 6. UART model

The BE7000 debug UART uses 1.8 V logic and 115200 8N1.

UART is a console, not a NAND programmer. With an intact U-Boot it can:

- capture early boot logs;
- interrupt autoboot;
- load an initramfs over TFTP into RAM;
- select a known-good boot target;
- start a recovery initramfs that can rewrite a damaged root UBI.

UART cannot recover erased or corrupted SBL, MIBIB, U-Boot/APPSBL, or sufficiently damaged NAND metadata by itself. Those failures require an external NAND programmer, JTAG/ISP access, or board replacement.

The photographed USB–TTL adapter exposes 3.3/5 V selection and is not approved for direct connection. Future serial work requires either a genuine 1.8 V USB–UART interface or a verified 1.8 V bidirectional level translator. The router must be powered by its own supply; UART VCC must never be connected.

Any first UART use is passive receive-only: common ground and router TX to adapter RX. Adapter TX remains disconnected until voltage levels, pinout and passive logs are verified.

## 7. Recovery hierarchy

Recovery is classified by the earliest layer that still works.

### R0 — build or configuration failure off-device

Examples: compilation error, invalid DTS schema, oversized image, missing firmware, invalid image metadata.

Recovery: fix the source or build configuration. The router is unaffected.

### R1 — temporary initramfs failure

Examples: kernel panic, Ethernet absent, Wi-Fi absent, incorrect driver order, device tree hang after a RAM-only TFTP boot.

Required intact layer: U-Boot and NAND remain untouched.

Recovery: power-cycle the router and boot the existing QWRT. Capture the UART log and fix the build. No NAND recovery is needed.

### R2 — user-space or configuration failure after a future installed build

Examples: LuCI unavailable, DHCP/DNS broken, invalid network configuration, Wi-Fi configuration prevents access.

Required intact layer: kernel, root filesystem and at least one local recovery interface.

Recovery order:

1. local Ethernet and failsafe mode;
2. serial Linux console;
3. U-Boot TFTP boot of a known-good recovery initramfs;
4. restore configuration or write a previously validated root image.

### R3 — kernel, UBI or root filesystem failure

Examples: kernel will not boot, `ubi_rootfs` cannot attach, wrong root volume layout, an interrupted rootfs write.

Required intact layer: U-Boot, Ethernet in U-Boot and serial console.

Recovery:

1. interrupt U-Boot over 1.8 V UART;
2. TFTP-load a pinned known-good recovery initramfs into RAM;
3. inspect MTD/UBI before writing;
4. restore only the root UBI/partition from a verified backup or known-good image;
5. reboot and verify QWRT/OpenWrt health.

No automated recovery script may write MIBIB, bootloader, ART, LICENSE, TRAINING or bdata.

### R4 — boot environment or slot-selection failure

Examples: invalid APPSBLENV CRC, wrong boot flags, inconsistent `BOOTCONFIG` data.

Required intact layer: U-Boot console.

Recovery: inspect variables in U-Boot itself, compare them with captured pre-change state, then repair only the proven environment or restore the matching environment/bootconfig backup. Userspace `fw_printenv` output is not trusted until its layout and CRC scheme are fixed.

### R5 — early boot-chain or partition-table failure

Examples: corrupted MIBIB, SBL, QSEE, DEVCFG, RPM, APPSBL/U-Boot, or NAND damage before U-Boot starts.

UART is insufficient. Recovery requires an external programmer/JTAG/ISP procedure and a complete per-device raw backup. This risk is why the project forbids touching early boot partitions and MIBIB during normal development or upgrade.

## 8. Backup prerequisites

Before the first hardware boot or write test on any BE7000, collect and store off-device:

- full `/proc/mtd`, UBI and boot command-line inventory;
- raw dumps of every MTD partition, plus a bad-block map and OOB data where the available tooling permits it;
- individual verified copies of MIBIB, both BOOTCONFIG partitions, APPSBLENV, both boot-chain copies, ART, TRAINING, LICENSE, bdata, rootfs and overlay;
- SHA-256 manifest and device/hardware revision notes;
- current U-Boot environment captured from the bootloader console;
- known-good QWRT/factory recovery images and their checksums;
- a tested TFTP server and pinned recovery initramfs.

Backups may contain calibration data, MAC addresses, identifiers and credentials. They stay encrypted outside Git and are never published with the firmware fork.

A backup is not considered valid until its size matches the MTD inventory, checksums are recorded, and it can be parsed or mounted where applicable. A restore procedure is not considered valid until rehearsed on a spare router.

## 9. Upgrade safety requirements

The future installer or `sysupgrade` implementation must fail closed. It must:

- require the exact `xiaomi,be7000` board identity;
- validate the expected MTD/UBI layout and reject unknown revisions;
- pass OpenWrt image metadata and size validation;
- support a non-writing validation mode;
- never write bootloader, MIBIB, ART, TRAINING, LICENSE or bdata;
- refuse installation when no tested rollback target exists;
- record the exact source/build/checksum being installed;
- preserve configuration only after an explicit compatibility test;
- mark boot success only after LAN, root filesystem and watchdog health checks pass.

True A/B installation is a later design. It requires a verified dual-rootfs partition layout, bootloader-controlled slot selection and a tested rollback path. It will not be simulated on the current single-rootfs QWRT layout by repartitioning the production router.

## 10. Test gates

### Gate A — source and build

- clean reproducible build from pinned commits;
- no untracked binary firmware without provenance;
- DTS compilation and applicable schema checks pass;
- compressed initramfs fits the known U-Boot load constraints;
- image metadata and checksums are generated;
- patch series is reviewable and rebaseable.

### Gate B — spare-router preparation

- exact hardware revision recorded;
- complete verified NAND backup exists;
- genuine 1.8 V passive UART capture works;
- U-Boot console access and TFTP are verified;
- the vendor/QWRT recovery path is rehearsed without altering boot partitions;
- U-Boot can fetch a checksum-verified file from the TFTP server;
- a pinned recovery initramfs is retained once the first RAM-only build completes Gate C successfully.

### Gate C — RAM-only hardware validation

- ten cold boots without NAND writes;
- all physical ports pass traffic at supported 100/1000/2500 rates;
- WAN DHCP and IPv6 work;
- no FCS/CRC errors under sustained load;
- 2.4 GHz and 5 GHz radios initialize repeatedly;
- QCN9224 board data and calibration load correctly;
- WPA2/WPA3, 160 MHz and representative clients work;
- thermal, reboot and watchdog behavior are acceptable;
- routing/NAT performance is compared with QWRT NSS/PPE/ECM.

### Gate D — installed-image validation on a spare router

- recovery from a deliberately broken configuration succeeds;
- recovery from an invalid root UBI succeeds through U-Boot/TFTP;
- rollback target survives an interrupted upgrade test;
- three upgrade/downgrade cycles succeed;
- at least seven days of stability testing pass.

Only after Gate D may an installed image be considered for the production router. Production migration remains a separate, explicit user-approved operation.

## 11. First-iteration scope

Included:

- fork and remotes;
- dedicated development branch;
- current-upstream patch analysis and porting;
- pinned Linux build environment;
- reproducible initramfs and diagnostic sysupgrade artifacts;
- static verification, manifests and documentation;
- read-only production hardware inventory already collected.

Excluded:

- opening or attaching UART to the production router;
- rebooting or changing the production router;
- TFTP boot on production hardware;
- any NAND write;
- MIBIB/bootloader modification;
- claiming working Ethernet or Wi-Fi without spare-router evidence;
- publishing device-specific calibration or backup data.

## 12. Success criteria

The first iteration succeeds when a fresh Linux builder can reproduce the BE7000 initramfs and diagnostic sysupgrade artifacts from documented commits, all static gates pass, recovery prerequisites are documented, and no state on the production router has changed.

The project then pauses at the hardware gate until a spare BE7000 is available or the user separately approves a passive 1.8 V UART/recovery rehearsal.
