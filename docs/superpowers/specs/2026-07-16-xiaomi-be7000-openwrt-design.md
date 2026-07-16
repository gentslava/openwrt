# Xiaomi BE7000 OpenWrt fork — design

Date: 2026-07-16

## 1. Objective

Create a deterministic, reviewable OpenWrt fork for the Xiaomi BE7000 without changing or rebooting the only production router during the first iteration. Reproducibility is claimed only after two independent clean builds produce byte-identical subjects.

The fork will be based on current `openwrt/openwrt` `main`. PR `openwrt/openwrt#20604`, the experimental `kravasuper/openwrt` branch, Linux mailing-list series and public DD-WRT sources are evidence or patch quarries, not trusted firmware bases.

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

1. board DTS, GPIO, MAC and provisional network mapping;
2. runtime SMEM/NAND discovery and a BE7000-specific read-only MTD probe mode;
3. minimal QCA8084/QXGMII Ethernet topology without speculative clock, LED or EEE workarounds;
4. the complete relevant Linux v2 IPQ9574 WCSS/ath11k series, including bindings, adapted to OpenWrt's 6.18 backports;
5. integrated-radio firmware packaging and revision-specific calibration validation;
6. external radio support using the current ath12k driver first, followed only by overrides justified by captured QMI/UART failures;
7. an initramfs-only device profile and pinned Linux build pipeline;
8. DTS/schema, provenance, SBOM and two-build reproducibility verification.

Changes from experimental branches are cherry-picked only when they are independently understood and scoped to this board. Otherwise they are reimplemented against current upstream interfaces with authorship, license and source references preserved. In particular, the kravasuper ath11k IOMMU patch is not imported: it mixes OpenWrt's compatibility revert with Linux 6.18 error-pointer semantics. Ath12k fixed-memory, board-ID, radio-count, DBR and QRTR overrides are separate hypotheses, not one baseline patch set.

## 4. Build outputs

The build runs in a pinned Linux environment rather than directly on macOS. The first iteration produces:

- exactly one `openwrt-qualcommbe-ipq95xx-xiaomi_be7000-initramfs-uImage.itb` for a future spare-router RAM test;
- the package manifest, `profiles.json` and CycloneDX SBOM;
- `sha256` checksums;
- upstream and patch commit identifiers;
- DTS and image metadata inspection reports;
- build logs and material provenance sufficient to repeat the build.

The BE7000 profile sets `IMAGES :=`. The artifact gate rejects every BE7000 `sysupgrade`, factory, UBI or rootfs image. A warning file is not treated as a safety control; the flashable capability is absent.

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
- UBI on `rootfs` contains `kernel`, `rootfs` and `rootfs_data` volumes;
- QWRT identifies the external radio/firmware namespace as `QCN9224_PCI2`, while Linux ath12k evidence enumerates PCI `17cb:1109` as `QCN9274 hw2.0`; retail chip naming is recorded separately rather than conflated with the driver identity;
- the current Qualcomm NSS/PPE/ECM acceleration and both radios are operational.

Consequences:

- a reserve firmware slot must not be assumed;
- the four-power-cycle fallback described for some stock/DD-WRT layouts must not be assumed;
- a custom `sysupgrade` on the current layout would overwrite the only visible root filesystem;
- changing MIBIB to create slots is outside the safe scope without a proven hardware recovery path.

## 6. UART model

Community evidence for the BE7000 debug UART is 1.8 V logic and 115200 8N1. The voltage has not been measured on the production unit and is not treated as a vendor-guaranteed specification.

UART is a console, not a NAND programmer. With an intact U-Boot it can:

- capture early boot logs;
- interrupt autoboot;
- load an initramfs over TFTP into RAM;
- select a known-good boot target;
- start a recovery initramfs that can rewrite a damaged root UBI.

UART cannot recover erased or corrupted SBL, MIBIB, U-Boot/APPSBL, or sufficiently damaged NAND metadata by itself. Those failures require an external NAND programmer, JTAG/ISP access, or board replacement.

The photographed USB–TTL adapter exposes 3.3/5 V selection and is not approved for direct connection. Future serial work requires either a genuine fixed 1.8 V USB–UART interface or a verified fixed-direction dual-supply level translator. The router must be powered by its own supply; UART VCC must never be connected.

Any first UART use is passive receive-only after measuring router TX idle voltage with a high-impedance meter or scope and checking the receiver's VIH specification. Common ground is connected first, router TX goes to adapter RX, and adapter TX remains disconnected until voltage levels, pinout and passive logs are verified.

## 7. Recovery hierarchy

Recovery is classified by the earliest layer that still works.

### R0 — build or configuration failure off-device

Examples: compilation error, invalid DTS schema, oversized image, missing firmware, invalid image metadata.

Recovery: fix the source or build configuration. The router is unaffected.

### R1 — temporary initramfs failure

Examples: kernel panic, Ethernet absent, Wi-Fi absent, incorrect driver order, device tree hang after a RAM-only TFTP boot.

Required intact layer: U-Boot and NAND remain untouched. A RAM boot counts as R1 only when the kernel enforces read-only MTD, partitioned-master write access is disabled, UBI is not attached, and no MTD/UBI filesystem is mounted.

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

Examples: a proven invalid APPSBLENV CRC, wrong boot flags, inconsistent `BOOTCONFIG` data. A userspace `Bad CRC` message may also mean that the tool has the wrong environment layout or that U-Boot is using compiled defaults; it is evidence to investigate, not proof of corruption and not permission to repair anything.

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

A backup is not considered valid until its size matches the MTD inventory, checksums are recorded, raw/OOB/bad-block and logical UBI captures are distinguished, NAND geometry/ECC and tool versions are recorded, and each format can be parsed where applicable. A restore procedure is not considered valid until rehearsed on the same spare router; per-device ART/calibration is never transplanted to another unit.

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

In OpenWrt's current validator, `platform_check_image` must return `74` to make an invalid image non-forceable; `return 1` can be bypassed with `sysupgrade -F`. A BE7000 `platform_do_upgrade` defense must terminate the stage2 shell (`exit 74`) because the caller ignores a normal function return. These are defense-in-depth only: they cannot protect the first transition performed by QWRT's existing upgrade code, which is why the first iteration emits no flashable image.

True A/B installation is a later design. It requires a verified dual-rootfs partition layout, bootloader-controlled slot selection and a tested rollback path. It will not be simulated on the current single-rootfs QWRT layout by repartitioning the production router.

## 10. Test gates

### Gate A — source and build

- two byte-identical clean builds from pinned commits in independent empty Linux volumes, without shared ccache;
- package signing is disabled for the diagnostic build or a fixed external signing key is declared as an immutable input;
- downloads occur in a networked phase and compilation/verification succeeds with container networking disabled;
- no untracked binary firmware without provenance;
- DTS compilation, `dtbs_check` and applicable bindings pass;
- the FIT contains a gzip-compressed kernel with a ZSTD-compressed embedded initramfs;
- exactly one BE7000 initramfs FIT and zero flashable BE7000 images are emitted;
- compressed size is reported against a provisional project policy; actual U-Boot load/decompression constraints remain unproven until Gate B;
- image metadata and checksums are generated;
- `profiles.json`, package manifest, CycloneDX SBOM and material provenance are generated;
- patch series is reviewable and rebaseable.

### Gate B — spare-router preparation

- exact SKU/PCB evidence, `cpu_type`, stock compatible, NAND ID/geometry, PHY addresses and port topology recorded;
- complete verified NAND backup exists;
- genuine 1.8 V passive UART capture works;
- U-Boot console access and TFTP are verified;
- the vendor/QWRT recovery path is rehearsed without altering boot partitions;
- U-Boot can fetch a checksum-verified file from the TFTP server;
- `bdinfo`, `loadaddr`, `bootm_low`, `bootm_size`, relocation and decompression ranges prove the image has no memory overlap;
- a pinned recovery initramfs is retained once the first RAM-only build completes Gate C successfully.

### Gate C — RAM-only hardware validation

- ten cold boots without NAND writes;
- all exposed MTD devices report read-only, `MTD_PARTITIONED_MASTER` is disabled, no UBI device is attached, and no MTD/UBI filesystem is mounted;
- all physical ports pass traffic at supported 100/1000/2500 rates;
- WAN DHCP and IPv6 work;
- no FCS/CRC errors under sustained load;
- 2.4 GHz and 5 GHz radios initialize repeatedly;
- the external PCI identity, board ID, firmware/BDF lookup and both revision-specific calibration ranges load correctly;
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
- deterministic initramfs-only output followed by two-build reproducibility proof;
- static verification, manifests and documentation;
- read-only production hardware inventory already collected.

Excluded:

- opening or attaching UART to the production router;
- rebooting or changing the production router;
- TFTP boot on production hardware;
- any NAND write;
- MIBIB/bootloader modification;
- claiming working Ethernet or Wi-Fi without spare-router evidence;
- generating or publishing any BE7000 sysupgrade, factory, UBI or rootfs image in the first iteration;
- publishing device-specific calibration or backup data.

## 12. Success criteria

The first iteration succeeds when two fresh Linux build roots produce byte-identical BE7000 initramfs, manifest, profile and SBOM subjects from documented inputs; all static gates pass; no flashable BE7000 image exists; recovery prerequisites are documented; and no state on the production router has changed.

The project then pauses at the hardware gate until a spare BE7000 and verified fixed 1.8 V UART hardware are available for a passive-console and recovery rehearsal.
