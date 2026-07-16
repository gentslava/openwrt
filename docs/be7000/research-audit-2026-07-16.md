# Xiaomi BE7000 OpenWrt research audit

Date: 2026-07-16

## Executive verdict

The original build-only plan was **NO-GO**: it still emitted a forceable `sysupgrade`, treated one build as reproducible, imported an ath11k IOMMU patch with incompatible Linux 6.18 error semantics, and promoted seven global ath12k behavior changes without device logs.

The revised direction is **GO for source work and two reproducible initramfs-only builds**, but **NO-GO for any production-router boot or installation**. The first BE7000 profile must emit exactly one RAM-boot FIT and zero sysupgrade, factory, UBI, or rootfs images. Even RAM boot waits for a spare router, verified fixed 1.8 V serial hardware, a validated backup set, and a rehearsed U-Boot/TFTP path.

For the current production router, keep QWRT R25.11.11. There is no evidence-based reason to install R26.02.02: the archive was not independently inspected, a 4PDA report describes a failure to boot and rollback complications, and the current unit has no visible second rootfs slot.

## Audit method

Three independent read-only audits examined:

1. upstream/device support and patch provenance;
2. NAND, sysupgrade, UART, TFTP, and recovery safety;
3. deterministic build, artifact verification, SBOM, and CI design.

The findings were then checked against the current OpenWrt tree and a read-only inventory of `home.router`. No router setting, boot state, NAND data, or external service was changed.

## Decision matrix

| Option | Verdict | Reason |
|---|---|---|
| Keep QWRT R25.11.11 in production | **GO** | It currently boots and operates; the Wi-Fi/app incident was resolved by configuration, not firmware replacement |
| Upgrade production to QWRT R26.02.02 | **NO-GO** | Uninspected binary, reported boot/rollback failure, no verified benefit, no verified spare rootfs |
| Build our OpenWrt fork from current `main` | **GO** | Reviewable source, primary-source patches, deterministic pipeline, no router impact |
| Publish/flash a custom sysupgrade now | **NO-GO** | The only visible `rootfs` would be the fallback target; rollback is unproven |
| TFTP-boot initramfs on the production router | **NO-GO** | No replacement router and no rehearsed recovery path |
| TFTP-boot read-only initramfs on a spare BE7000 | **GO after Gates A/B** | NAND remains untouched if MTD is read-only, UBI attach is blocked, and U-Boot memory ranges are proven |

## Evidence matrix

| Statement | Class | Evidence and consequence |
|---|---|---|
| Production has one visible 80 MiB `rootfs` and 28 MiB `overlay` | Observed fact | Read-only `/proc/mtd` and UBI inventory from QWRT; do not assume `rootfs_1` or four-power-cycle rollback |
| `nand_do_upgrade` falls back to `rootfs` | Source fact | OpenWrt [`nand.sh`](https://github.com/openwrt/openwrt/blob/9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf/package/base-files/files/lib/upgrade/nand.sh); on this layout it can target the only visible rootfs |
| `platform_check_image` status 1 is forceable | Source fact | OpenWrt [`validate_firmware_image`](https://github.com/openwrt/openwrt/blob/9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf/package/base-files/files/usr/libexec/validate_firmware_image) makes only status 74 non-forceable |
| A normal return from `platform_do_upgrade` is ignored | Source fact | OpenWrt [`do_stage2`](https://github.com/openwrt/openwrt/blob/9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf/package/base-files/files/lib/upgrade/do_stage2) proceeds to config copy and reboot |
| PR #20604 is not complete device support | Upstream fact | [PR #20604](https://github.com/openwrt/openwrt/pull/20604) is draft and describes NAND/serial scope; current checks are not clean proof of kernel/device support |
| IPQ9574 integrated Wi-Fi support is still review-stage | Upstream fact | [ath11k v2 cover](https://lore.kernel.org/ath11k/20260109044457.3074510-1-mr.nuke.me@gmail.com/) and [remoteproc v2 cover](https://lore.kernel.org/linux-remoteproc/20260109043352.3072933-1-mr.nuke.me@gmail.com/) must be imported as complete dependency chains and adapted, not treated as merged |
| DD-WRT has a useful BE7000 DTS | Cross-check | [r65639 DTS](https://svn.dd-wrt.com/export/65639/src/linux/universal/linux-6.12-nss/arch/arm64/boot/dts/qcom/ipq9574-be7000.dts) confirms topology clues; QSDK/NSS nodes and vendor reverts are not an OpenWrt base |
| QWRT calls the external device QCN9224 while Linux calls the PCI hardware QCN9274 hw2.0 | Observed/source fact | Keep retail/QWRT and Linux driver namespaces separate; do not “correct” one into the other |
| 24 MiB is a safe U-Boot limit | Unverified hypothesis | Do not enforce as hardware truth. Gate B must collect `bdinfo`, `loadaddr`, `bootm_low`, `bootm_size`, relocation and decompression ranges; see [U-Boot bootm](https://docs.u-boot.org/en/latest/usage/cmd/bootm.html) |
| The photographed 3.3/5 V USB–TTL adapter is safe on BE7000 | Rejected hypothesis | Community evidence says 1.8 V; use genuine fixed 1.8 V UART or a verified dual-supply translator, never connect VCC |
| R26.02.02 is the best QWRT for production | Rejected hypothesis | The [4PDA discussion](https://4pda.to/forum/index.php?showtopic=1070166&st=7520) includes a failed-boot/rollback report; the linked archive was blocked from independent inspection |

## Critical corrections applied to the specification and plan

### 1. Remove the flashing capability, not just the flashing instruction

The device profile uses `IMAGES :=`. Artifact verification requires exactly:

```text
openwrt-qualcommbe-ipq95xx-xiaomi_be7000-initramfs-uImage.itb
```

and rejects every BE7000 filename containing sysupgrade, factory, UBI, or rootfs. A warning text is not a safety boundary.

Defense-in-depth remains useful for future work: `platform_check_image` returns 74 and `platform_do_upgrade` exits the stage-2 shell with 74. These functions live in the new image and cannot protect an initial flash performed by existing QWRT, so they are not the primary control.

### 2. Make diagnostic initramfs genuinely NAND-safe

An initramfs alone is not read-only. The revised plan adds two BE7000-specific Linux barriers:

- the Qualcomm SMEM partition parser ORs `MTD_WRITEABLE` into every partition's `mask_flags`, making all discovered MTD partitions read-only;
- `ubi_attach_mtd_dev()` returns `-EPERM` for `xiaomi,be7000`, blocking command-line, DT-notifier, and userspace UBI attachment.

`CONFIG_MTD_PARTITIONED_MASTER` remains disabled, write utilities are removed from the image, and Gate C verifies every MTD device is read-only with no UBI device or MTD/UBI mount.

### 3. Reject the incompatible ath11k IOMMU patch

The experimental `951-wifi-ath11k-use-iommu-paging-domain-allocator.patch` is not imported. OpenWrt currently carries an API compatibility revert while Linux 6.18's allocator reports failures with `ERR_PTR`; the experimental patch checks only NULL. Mixing the two can accept an error pointer as a valid domain.

The port instead consumes the complete relevant Linux v2 ath11k/remoteproc dependency chain, preserves authorship and Message-IDs, resolves schema warnings, and compiles both the target kernel and mac80211 package.

### 4. Stop treating seven ath12k workarounds as one feature

The baseline uses the current OpenWrt ath12k driver, standard PCI identity, pinned firmware, and pinned candidate BDF. Board-ID override, radio-count override, DBR skip, QRTR-instance override, DT-MAC override, fixed PCI memory, and duplicate-debugfs changes each require a matching Gate C QMI/UART failure and a separate commit.

The fixed-memory workaround is especially risky as a global behavioral change; if required, it must be BE7000-compatible-gated or represented by a reviewed binding.

### 5. Make reproducibility a measured property

OpenWrt's default APK signing can create random ECDSA keys. The diagnostic build disables APK, package signing, and signature checking. `version.date` is derived inside the canonical source tree from the exact source commit because OpenWrt's top-level make logic owns `SOURCE_DATE_EPOCH`.

Two builds use separate empty source/build volumes, no ccache, and offline compile phases. The FIT, manifest, `profiles.json`, CycloneDX SBOM, expanded config, and material provenance must be byte-identical. A mismatch is investigated with `diffoscope`; it is not waived as “close enough.”

### 6. Treat BDF/calibration as per-revision evidence

The candidate BDF is immutable by commit and SHA-256, but a hash does not establish board revision suitability or redistribution rights. Before hardware use, record SKU/PCB, `cpu_type`, ART size/hash, candidate ranges, firmware lookup, and fail closed on unknown revisions. The BDF is marked `NOASSERTION` in the SBOM and is not publicly distributed until licensing is resolved.

## Recovery conclusions

UART is only a console. With intact U-Boot it can capture logs, interrupt autoboot, TFTP-load a recovery initramfs, and initiate a controlled rootfs restore. It cannot repair erased SBL/MIBIB/APPSBL or a dead early boot chain by itself.

A valid recovery set requires more than `dd` files:

- raw partitions, OOB where tooling permits, bad-block map, NAND geometry/ECC, tool versions;
- logical UBI contents distinguished from raw NAND captures;
- per-device ART/calibration kept encrypted and never transplanted;
- recorded U-Boot environment from U-Boot itself;
- a restore rehearsal on the same spare router.

The production `fw_printenv` `Bad CRC` message is not proof that APPSBLENV is corrupt. It may mean a mismatched layout/CRC scheme or compiled U-Boot defaults; no repair is authorized from that message alone.

## Recommended path to the “top” solution

1. Keep production on QWRT R25.11.11.
2. Implement the revised source plan on `codex/be7000-port` and produce two identical initramfs-only builds.
3. Resolve every Linux series warning and BDF/calibration/license question before calling the source ready.
4. Obtain a spare BE7000 and genuine fixed 1.8 V UART hardware.
5. Complete raw/logical backups and rehearse U-Boot/TFTP recovery on that spare.
6. Pass ten cold RAM-only boots with all MTD read-only and no UBI attach, then validate Ethernet, both radios, thermals, watchdog, and performance.
7. Design an installed image only after the actual spare-router partition/bootloader behavior is proven. Do not synthesize an A/B layout by repartitioning the only production unit.

This is slower than flashing an experimental image, but it is the shortest evidence-based path to a maintainable upstream-oriented BE7000 port without gambling the only working router.
