# Xiaomi BE7000 Initramfs-Only OpenWrt Port Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a reproducible, source-audited OpenWrt `main` initramfs for Xiaomi BE7000 while emitting no image that can be flashed to the only production router.

**Architecture:** Start from the locked upstream commit, reduce PR `#20604` to a board/DTS skeleton, and make the BE7000 profile emit exactly one FIT containing a gzip-compressed kernel with an embedded ZSTD initramfs. Add device-specific kernel barriers that expose SMEM NAND partitions read-only and reject every UBI attach, then port wired networking and each radio from primary or independently verified sources. Build twice from committed source in fresh pinned Linux volumes, offline after downloads, and stop before UART, TFTP, reboot, or NAND access.

**Tech Stack:** OpenWrt `main`, Linux 6.18, Qualcomm IPQ9554/IPQ9574, QCA8084/QXGMII, ath11k, ath12k, U-Boot FIT, POSIX shell, Docker/BuildKit, Debian Trixie snapshot, GitHub Actions.

---

## Locked facts and non-negotiable boundary

| Item | Locked value or conclusion |
|---|---|
| Upstream base | `9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf` |
| PR skeleton | `3cfe47ed294c18498dbb70e903e8910350b8a1d3` from [openwrt/openwrt#20604](https://github.com/openwrt/openwrt/pull/20604) |
| Experimental cross-check | `790d036a178c0f695c2f60d490d194091b35e595` from `kravasuper/xiaomi_be7000` |
| Production software | QWRT R25.11.11, QSDK 12.5, Linux 5.4.213 |
| Production NAND | 128 MiB; one visible 80 MiB `rootfs`, 28 MiB `overlay`, no visible `rootfs_1` |
| SoC terminology | Retail device reports IPQ9554; Linux reuses the IPQ9574 family support and DTS base; BE7000 has no PCS1/UNIPHY1 |
| External radio terminology | QWRT calls it QCN9224; Linux PCI `17cb:1109` uses the ath12k `QCN9274/hw2.0` namespace |
| External BDF candidate | commit `f6128066e7496aa0fb4beb32355c26b95d2d2381`, blob `89523b1950c93ea4d41a38498fb781d630d94e51`, 227040 bytes, SHA-256 `82f365f1b873436adc1d05bbc66255348b6d01ae177c08c3165bb886608f50f4` |
| UART evidence | Community evidence says 1.8 V, 115200 8N1; it remains unverified on this unit |
| Build container | `debian:trixie-slim@sha256:020c0d20b9880058cbe785a9db107156c3c75c2ac944a6aa7ab59f2add76a7bd` |
| Debian snapshot | `20260713T000000Z` |
| First output | Exactly `openwrt-qualcommbe-ipq95xx-xiaomi_be7000-initramfs-uImage.itb`; no sysupgrade, factory, UBI, rootfs, installer, or release |
| Size | 24 MiB is only a provisional reporting threshold; Gate B must prove U-Boot load, relocation, and decompression ranges |

The following are excluded from every task:

- no connection to UART, reboot of `home.router`, TFTP boot, NAND/UBI write, `sysupgrade`, MIBIB edit, environment edit, or router setting change;
- no `rootfs_1`, `Device/UbiFit`, `sysupgrade.bin`, `factory.bin`, `factory.ubi`, `nand_do_upgrade`, `ubiformat`, `fw_setenv`, boot-success writer, NFC package, or production calibration dump;
- no wholesale merge from `kravasuper`, no QSDK/NSS subtree, and no full DD-WRT DTS copy;
- no claim that LAN, WAN, Wi-Fi, 160 MHz, recovery, or installation works until the corresponding spare-router gate passes;
- no firmware release or BDF redistribution until its license/provenance is resolved.

## File responsibility map

| Path | Responsibility |
|---|---|
| `docs/be7000/source-lock.md` | Immutable source, firmware, feed, license, and decision ledger |
| `docs/be7000/build-verification.md` | Exact build and reproducibility results; hardware fields remain `not tested` |
| `tools/be7000/verify-source.sh` | Static source/profile/forbidden-capability gate |
| `tools/be7000/verify-artifacts.sh` | FIT/FDT/output-count/SBOM/manifest gate |
| `tools/be7000/build.sh` | Host orchestration and fresh-volume lifecycle |
| `tools/be7000/in-container-build.sh` | Pinned fetch and offline compile phases |
| `tools/be7000/Dockerfile` | Immutable arm64 Linux build environment |
| `configs/xiaomi_be7000_initramfs_defconfig` | Minimal deterministic initramfs configuration |
| `feeds.conf.be7000` | Immutable feed commits |
| `target/linux/qualcommbe/dts/ipq9574-be7000.dts` | Board hardware description only |
| `target/linux/qualcommbe/image/ipq95xx.mk` | Initramfs-only device profile |
| `target/linux/qualcommbe/patches-6.18/0800-*` | Diagnostic NAND read-only and UBI attach barriers |
| `target/linux/qualcommbe/patches-6.18/07xx-*` | Individually reviewed WCSS/remoteproc dependencies |
| `package/kernel/mac80211/patches/ath11k/95x-*` | Complete relevant Linux v2 ath11k series, adapted to OpenWrt |
| `package/firmware/{ath11k-firmware,ipq-wifi}/Makefile` | Pinned radio firmware/BDF packaging |

## Task 1: Lock evidence and make unsafe source states fail first

**Files:**

- Create: `docs/be7000/source-lock.md`
- Create: `tools/be7000/verify-source.sh`
- Modify: `.gitignore`

- [ ] **Step 1: Prove the local Git objects exist**

Run:

```bash
git status --short --branch
git cat-file -e 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf^{commit}
git cat-file -e 3cfe47ed294c18498dbb70e903e8910350b8a1d3^{commit}
git cat-file -e 790d036a178c0f695c2f60d490d194091b35e595^{commit}
git merge-base --is-ancestor 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf HEAD
git remote get-url origin
git remote get-url upstream
git remote get-url kravasuper
```

Expected: branch `codex/be7000-port`; all object/ancestry checks exit 0. Do not require a mutable remote ref to still point at a locked object.

- [ ] **Step 2: Write the evidence ledger**

Record the exact table above plus these primary-source series:

```text
ath11k IPQ9574 v2 cover:
https://lore.kernel.org/ath11k/20260109044457.3074510-1-mr.nuke.me@gmail.com/

IPQ9574 remoteproc v2 cover:
https://lore.kernel.org/linux-remoteproc/20260109043352.3072933-1-mr.nuke.me@gmail.com/

Qualcomm SMEM partition binding:
https://www.kernel.org/doc/Documentation/devicetree/bindings/mtd/partitions/qcom,smem-part.yaml

DD-WRT r65639 DTS cross-check only:
https://svn.dd-wrt.com/export/65639/src/linux/universal/linux-6.12-nss/arch/arm64/boot/dts/qcom/ipq9574-be7000.dts
```

For every mail in both Linux series, record Message-ID, downloaded patch SHA-256, upstream status, dependencies, local patch path, and deviations. Record that the WCSS series is review-stage and cannot be treated as merged upstream evidence. Record BDF license as `NOASSERTION` until redistribution rights are proven.

- [ ] **Step 3: Add a deliberately failing source guard**

Implement `tools/be7000/verify-source.sh` with `set -eu`, `--preflight`, and `--full`. Use this core structure:

```sh
#!/bin/sh
set -eu

die() { printf 'BE7000 source gate: %s\n' "$*" >&2; exit 1; }
require_object() { git cat-file -e "$1^{commit}" 2>/dev/null || die "missing object $1"; }
forbid_tree() {
    git grep -n -E "$1" -- "$2" >"${TMPDIR:-/tmp}/be7000-forbidden" 2>/dev/null &&
        die "forbidden capability '$1' found under $2"
    return 0
}

require_object 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf
require_object 3cfe47ed294c18498dbb70e903e8910350b8a1d3
require_object 790d036a178c0f695c2f60d490d194091b35e595
git merge-base --is-ancestor 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf HEAD ||
    die 'HEAD is not based on the locked upstream commit'

[ "${1:---preflight}" = --preflight ] && exit 0
[ "${1:-}" = --full ] || die 'usage: verify-source.sh --preflight|--full'
```

Full mode must require the DTS/profile/two NAND barrier patches, require `IMAGES :=`, and reject BE7000 changes containing:

```text
rootfs_1|Device/UbiFit|sysupgrade\.bin|factory\.(bin|ubi)|nand_do_upgrade
ubiformat|fw_setenv|fw_printenv|mtd write|bootargs.*rootfs|linux,ubi
```

It must also reject the kravasuper IOMMU allocator patch name/content, `CONFIG_QCOM_Q6V5_MPD=y`, changes to `include/target.mk`, and BE7000-specific QCA8084 clock/LED/EEE patches until a captured failure justifies each one.

- [ ] **Step 4: Verify the red state**

```bash
sh -n tools/be7000/verify-source.sh
tools/be7000/verify-source.sh --preflight
! tools/be7000/verify-source.sh --full
```

Expected: syntax and preflight pass; full mode fails because the board/profile/barriers do not exist yet.

- [ ] **Step 5: Ignore generated state and commit**

Add only these generated paths:

```gitignore
/artifacts/be7000/
/.be7000-build-state/
```

Then run:

```bash
git add .gitignore docs/be7000/source-lock.md tools/be7000/verify-source.sh
git diff --cached --check
git commit -m "docs: lock BE7000 source and safety invariants"
```

## Task 2: Import the board skeleton with zero flashable outputs

**Files:**

- Create: `target/linux/qualcommbe/dts/ipq9574-be7000.dts`
- Modify: `target/linux/qualcommbe/image/ipq95xx.mk`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/01_leds`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/02_network`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh`
- Create: `tools/be7000/test-upgrade-refusal.sh`

- [ ] **Step 1: Import only the PR's five-file skeleton**

```bash
git cherry-pick --no-commit 3cfe47ed294c18498dbb70e903e8910350b8a1d3
git diff --name-only
git restore --source=HEAD -- target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh
git diff --check
```

Expected before the restore: only the DTS, profile, two board helpers, and platform script. The PR's NAND upgrade path must not survive the restore.

- [ ] **Step 2: Replace the profile with initramfs-only semantics**

The entire device stanza must be:

```make
define Device/xiaomi_be7000
	$(call Device/FitImage)
	DEVICE_VENDOR := Xiaomi
	DEVICE_MODEL := BE7000
	# Provisional until Gate B identifies the exact U-Boot FIT configuration.
	DEVICE_DTS_CONFIG := config@al02-c6
	SOC := ipq9574
	IMAGES :=
	DEVICE_PACKAGES := -mtd -ubi-utils -uboot-envtools
endef
TARGET_DEVICES += xiaomi_be7000
```

Do not add `Device/UbiFit`, `KERNEL_IN_UBI`, `IMAGE_SIZE`, `KERNEL_SIZE`, `KERNEL_INSTALL`, or any `IMAGE/...` recipe.

- [ ] **Step 3: Add non-forceable defense-in-depth**

Add BE7000 cases while leaving every existing board unchanged:

```sh
platform_check_image() {
	case "$(board_name)" in
	xiaomi,be7000)
		echo "Xiaomi BE7000 diagnostic builds are initramfs-only; installation is impossible." >&2
		return 74
		;;
	esac
	return 0
}
```

At the start of `platform_do_upgrade()` add:

```sh
	case "$(board_name)" in
	xiaomi,be7000)
		echo "Xiaomi BE7000 diagnostic builds cannot upgrade NAND." >&2
		exit 74
		;;
	esac
```

`return 1` is forbidden: validator status 1 remains forceable, and `do_stage2` ignores a normal function return.

- [ ] **Step 4: Test both refusal paths**

Create a fixture that supplies `board_name() { echo xiaomi,be7000; }`, sources `platform.sh` with stubbed includes, verifies `platform_check_image` returns 74, and launches `platform_do_upgrade` in a subshell that exits 74. Run:

```bash
sh -n target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh
sh -n tools/be7000/test-upgrade-refusal.sh
tools/be7000/test-upgrade-refusal.sh
```

Expected: both tests pass; replacing `return 74` or `exit 74` with `return 1` makes the fixture fail.

- [ ] **Step 5: Commit the skeleton**

```bash
! tools/be7000/verify-source.sh --full
git diff --check
git add target/linux/qualcommbe tools/be7000/test-upgrade-refusal.sh
git commit -m "qualcommbe: add initramfs-only Xiaomi BE7000 skeleton"
```

Expected: full guard still fails only for missing diagnostic NAND barriers and later hardware components.

## Task 3: Add the reproducible Linux builder before porting drivers

**Files:**

- Create: `feeds.conf.be7000`
- Create: `configs/xiaomi_be7000_initramfs_defconfig`
- Create: `tools/be7000/Dockerfile`
- Create: `tools/be7000/build.sh`
- Create: `tools/be7000/in-container-build.sh`
- Create: `tools/be7000/verify-artifacts.sh`
- Modify: `docs/be7000/source-lock.md`

- [ ] **Step 1: Pin feeds**

Create `feeds.conf.be7000`:

```text
src-git packages https://git.openwrt.org/feed/packages.git^ebb7c18a5d50fee8e79b0ee3e604da1e7339914b
src-git luci https://git.openwrt.org/project/luci.git^25b3d5b9908687dceabe7804b4003ce345323ced
src-git routing https://git.openwrt.org/feed/routing.git^c7872431105f69894201dc522b7560e47d1e8ba9
src-git telephony https://git.openwrt.org/feed/telephony.git^5d68d53c160a325ea9d03fce393e051573bcc736
src-git video https://git.openwrt.org/feed/video.git^a951381b6c58b9b1eb087f09c9a20cff4ffe8063
```

Verify each with `git ls-remote` once and record the object type and fetched commit in `source-lock.md`.

- [ ] **Step 2: Add a deterministic diagnostic defconfig**

```text
CONFIG_TARGET_qualcommbe=y
CONFIG_TARGET_qualcommbe_ipq95xx=y
CONFIG_TARGET_qualcommbe_ipq95xx_DEVICE_xiaomi_be7000=y
CONFIG_TARGET_ROOTFS_INITRAMFS=y
CONFIG_TARGET_INITRAMFS_COMPRESSION_ZSTD=y
# CONFIG_TARGET_ROOTFS_SQUASHFS is not set
# CONFIG_TARGET_ROOTFS_UBIFS is not set
# CONFIG_USE_APK is not set
# CONFIG_SIGNED_PACKAGES is not set
# CONFIG_SIGNATURE_CHECK is not set
CONFIG_JSON_OVERVIEW_IMAGE_INFO=y
CONFIG_JSON_CYCLONEDX_SBOM=y
CONFIG_REPRODUCIBLE_DEBUG_INFO=y
CONFIG_BUILD_LOG=y
```

Do not enable ccache, `CONFIG_ALL`, ImageBuilder, SDK, or release signing.

- [ ] **Step 3: Build the pinned arm64 container**

The Dockerfile must use the locked digest and snapshot, install arm64 OpenWrt prerequisites plus `b4`, `device-tree-compiler`, `diffoscope`, `jq`, `rsync`, `shellcheck`, `u-boot-tools`, and `zstd`, set `TZ=UTC`/`LC_ALL=C.UTF-8`, and create an unprivileged `builder` user. Do not install `gcc-multilib` on arm64.

```bash
docker build --platform linux/arm64 --pull=false \
  -t openwrt-be7000-builder:trixie-20260713 \
  -f tools/be7000/Dockerfile tools/be7000
docker image inspect openwrt-be7000-builder:trixie-20260713 --format '{{.Id}}'
```

Record the resulting image ID in `source-lock.md`; a mutable tag alone is not an input lock.

- [ ] **Step 4: Implement canonical-source and two-phase builds**

`build.sh` accepts `fetch|compile|all` and a run ID. It must:

1. require a clean Git index/worktree;
2. set `SOURCE_COMMIT=$(git rev-parse HEAD)` and `SOURCE_EPOCH=$(git show -s --format=%ct "$SOURCE_COMMIT")`, create a tar only from `git archive "$SOURCE_COMMIT"`, and pass both values as immutable container inputs;
3. create a new build volume for each run and never mount host source as the build directory;
4. mount only the canonical tar, `dl` cache for fetch, output directory, and no credentials/devices;
5. run the fetch phase with network and the compile phase with `--network=none`;
6. omit ccache entirely for attested runs.

Inside the extracted archive there is deliberately no `.git`. `in-container-build.sh` must execute:

```sh
: "${SOURCE_COMMIT:?SOURCE_COMMIT is required}"
: "${SOURCE_EPOCH:?SOURCE_EPOCH is required}"
printf '%s\n' "$SOURCE_COMMIT" > source.commit
printf '%s\n' "$SOURCE_EPOCH" > version.date
test "$(./scripts/get_source_date_epoch.sh)" = "$SOURCE_EPOCH"
test "$(make --no-print-directory val.SOURCE_DATE_EPOCH)" = "$SOURCE_EPOCH"
cp feeds.conf.be7000 feeds.conf
./scripts/feeds update -a
./scripts/feeds install -a
cp configs/xiaomi_be7000_initramfs_defconfig .config
make defconfig
make download -j8
```

The offline phase runs `make -j"$(nproc)" ${BE7000_MAKE_TARGETS:-world}`; on failure it records the log and repeats once with `make -j1 V=s ${BE7000_MAKE_TARGETS:-world}`, still with networking disabled. Intermediate tasks may set explicit targets, but attested runs use the default full build.

- [ ] **Step 5: Start artifact verification in a red state**

`verify-artifacts.sh DIR` must fail unless there is exactly one BE7000 FIT and zero names matching:

```text
xiaomi_be7000.*(sysupgrade|factory|rootfs|\.ubi)
```

It must also require the exact manifest, `profiles.json`, and CycloneDX output names, run `dumpimage -l`, extract the FIT FDT, and assert with `fdtget` that compatible contains `xiaomi,be7000`. It must reject `rootfs_1`, `linux,ubi`, and rootfs/UBI boot arguments in the decompiled FDT. It reports FIT size relative to 24 MiB without claiming that 24 MiB is U-Boot's limit.

```bash
sh -n tools/be7000/build.sh tools/be7000/in-container-build.sh tools/be7000/verify-artifacts.sh
! tools/be7000/verify-artifacts.sh /tmp/no-be7000-output
```

Expected: shell syntax passes; the empty-output test fails precisely.

- [ ] **Step 6: Commit the builder**

```bash
git add feeds.conf.be7000 configs/xiaomi_be7000_initramfs_defconfig tools/be7000 docs/be7000/source-lock.md
git diff --cached --check
git commit -m "build: add pinned BE7000 initramfs builder"
```

## Task 4: Make NAND observable but non-writable, then wire Ethernet

**Files:**

- Create: `target/linux/qualcommbe/patches-6.18/0800-mtd-qcomsmem-force-be7000-partitions-read-only.patch`
- Create: `target/linux/qualcommbe/patches-6.18/0801-ubi-reject-attach-on-be7000-diagnostic-build.patch`
- Modify: `target/linux/qualcommbe/dts/ipq9574-be7000.dts`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/01_leds`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/02_network`
- Create: `tools/be7000/check-dtb.sh`

- [ ] **Step 1: Add a BE7000-only MTD parser barrier**

Patch Linux 6.18 `drivers/mtd/parsers/qcomsmempart.c`: include `<linux/of.h>`, compute `const bool force_ro = of_machine_is_compatible("xiaomi,be7000");`, and after the stock attribute assignment apply:

```c
parts[j].mask_flags = pentry->attr;
if (force_ro)
	parts[j].mask_flags |= MTD_WRITEABLE;
```

Do not change partition names, offsets, lengths, SMEM/MIBIB parsing, or other machines. `CONFIG_MTD_PARTITIONED_MASTER` must remain unset, as it already is in OpenWrt's 6.18 generic config.

- [ ] **Step 2: Reject every UBI attach path on this diagnostic machine**

Patch Linux 6.18 `drivers/mtd/ubi/build.c` at the start of `ubi_attach_mtd_dev()`:

```c
if (of_machine_is_compatible("xiaomi,be7000")) {
	pr_err("ubi: attach disabled on Xiaomi BE7000 diagnostic initramfs\n");
	return -EPERM;
}
```

This blocks command-line, DT-notifier, and userspace-control attachment. It is a diagnostic safety patch, not an upstreamable production design.

- [ ] **Step 3: Port only proven wired-board facts**

Use the PR DTS, production inventory, and the DD-WRT DTS only as cross-checks. Keep runtime `qcom,smem-part` partition discovery; do not hardcode a second rootfs. Add the QCA8084/QXGMII topology, GPIOs, aliases, keys, and nvmem MAC cells only where two sources agree.

Enforce these IPQ9554 invariants in `check-dtb.sh`:

```text
compatible includes xiaomi,be7000
no enabled PCS1 node
no enabled UNIPHY1 node
one WAN and three LAN labels
no rootfs_1
no linux,ubi compatible
no rootfs or ubi bootarg
ART/calibration source remains read-only
```

Do not import the experimental QCA8084 clock-force, LED, or EEE patches. Those become separate future fixes only after a repeatable Gate C fault.

- [ ] **Step 4: Commit the NAND-safe wired candidate**

```bash
git add target/linux/qualcommbe tools/be7000/check-dtb.sh
git diff --cached --check
git commit -m "qualcommbe: add read-only BE7000 wired baseline"
```

- [ ] **Step 5: Compile the committed kernel/DTS checkpoint**

```bash
tools/be7000/build.sh fetch ethernet
BE7000_MAKE_TARGETS=target/linux/compile tools/be7000/build.sh compile ethernet
tools/be7000/check-dtb.sh artifacts/be7000/ethernet
! tools/be7000/verify-source.sh --full
```

Expected: the committed kernel patch series applies, DTS compiles, MTD/UBI barriers are present, and the full gate fails only for radio/final components. Fix a compile failure in a new narrow commit before advancing.

## Task 5: Port the integrated IPQ9574 WCSS/ath11k series coherently

**Files:**

- Create: `target/linux/qualcommbe/patches-6.18/07xx-*.patch`
- Create: `package/kernel/mac80211/patches/ath11k/95x-*.patch`
- Modify: `package/firmware/ath11k-firmware/Makefile`
- Modify: `package/kernel/mac80211/ath.mk`
- Modify: `package/kernel/linux/modules/netsupport.mk`
- Modify: `target/linux/qualcommbe/config-6.18`
- Create: `target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath11k-caldata`
- Modify: `docs/be7000/source-lock.md`

- [ ] **Step 1: Materialize and hash the complete primary-source series**

In a disposable directory run `b4 am` for the ath11k v2 0/2 cover and remoteproc v2 0/9 cover listed in Task 1. Follow the explicit dependency links from the ath11k cover. Record every Message-ID and raw patch SHA-256 before editing.

Expected: the ledger can account for bindings, WCSS clocks/power/remoteproc, and ath11k hardware support. If any dependency is missing or the original series still produces unresolved `dtbs_check` warnings, stop this task and document the exact warning; do not fill the gap from a bulk vendor tree.

- [ ] **Step 2: Adapt the series to OpenWrt 6.18 without the unsafe IOMMU patch**

Preserve authorship and `Link:` trailers. Use OpenWrt's existing `150-ath_iommu_paging_domain_revert.patch` API consistently. Never import `951-wifi-ath11k-use-iommu-paging-domain-allocator.patch`: Linux 6.18 returns `ERR_PTR`, while that patch tests only NULL.

Do not require `CONFIG_QCOM_Q6V5_MPD=y`. Retain the target's existing `CONFIG_QCOM_Q6V5_WCSS=y`; add `CONFIG_QRTR_SMD=m` only if the compiled remoteproc graph and module dependency prove it is required.

- [ ] **Step 3: Pin the integrated firmware independently**

Package only `IPQ9574/hw1.0` from:

```text
commit: 2044a5b7e0da88a34c728a62e7f262b67c141739
mirror hash: 281e3361ab20d3bcff78498dafaa3db9abce5440ea6bb20c83042812afd453e5
package: ath11k-firmware-ipq9574
```

Verify the immutable commit exists and inspect its license before adding it to the image.

- [ ] **Step 4: Gate calibration by hardware identity**

The candidate integrated ART extraction is `0x20000` bytes from offset `0x1000`. Implement it only after `source-lock.md` records matching production QWRT/ART evidence, exact PCB/SKU, ART partition hash/size, and `cpu_type`. The hotplug script must fail closed for an unknown hardware revision and must never contain calibration bytes in Git.

- [ ] **Step 5: Commit the coherent integrated-radio candidate**

```bash
sh -n target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath11k-caldata
! git grep -n '951-wifi-ath11k-use-iommu\|CONFIG_QCOM_Q6V5_MPD=y' -- \
  package/kernel/mac80211 target/linux/qualcommbe
git diff --check
git add package/firmware/ath11k-firmware package/kernel/mac80211 package/kernel/linux/modules/netsupport.mk target/linux/qualcommbe docs/be7000/source-lock.md
git commit -m "wifi: port reviewed IPQ9574 WCSS and ath11k support"
```

- [ ] **Step 6: Compile the right package boundaries from that commit**

```bash
tools/be7000/build.sh fetch ath11k
BE7000_MAKE_TARGETS='target/linux/compile package/kernel/mac80211/compile' \
  tools/be7000/build.sh compile ath11k
```

Expected: both targets compile with networking disabled. `make target/linux/prepare` alone is not an ath11k test. Fix a failure in a new narrow commit and rerun from a fresh volume.

## Task 6: Add the external radio from the current driver outward

**Files:**

- Modify: `package/firmware/ipq-wifi/Makefile`
- Create: `target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath12k-caldata`
- Modify: `target/linux/qualcommbe/dts/ipq9574-be7000.dts`
- Create: `docs/be7000/ath12k-evidence.md`

- [ ] **Step 1: Package the pinned BDF with the standard ath12k driver**

Add exactly:

```make
define Download/xiaomi_be7000_qcn9224_bdf
  FILE:=board-xiaomi_be7000.qcn9274
  URL:=https://raw.githubusercontent.com/kravasuper/firmware_qca-wireless/f6128066e7496aa0fb4beb32355c26b95d2d2381
  HASH:=82f365f1b873436adc1d05bbc66255348b6d01ae177c08c3165bb886608f50f4
endef
$(eval $(call Download,xiaomi_be7000_qcn9224_bdf))

define Build/Prepare
	$(call Build/Prepare/Default)
	$(CP) $(DL_DIR)/board-xiaomi_be7000.qcn9274 \
		$(PKG_BUILD_DIR)/board-xiaomi_be7000.qcn9274
endef
```

Add `xiaomi_be7000` to `ALLWIFIBOARDS` and generate `ipq-wifi-xiaomi_be7000`. Keep the `.qcn9274` suffix because Linux installs it to `ath12k/QCN9274/hw2.0`. The SBOM entry remains `NOASSERTION`, and artifacts containing it are not publicly published.

- [ ] **Step 2: Add only evidence-backed DTS and calibration data**

Enable the standard PCI `17cb:1109` path and standard QCN9274 firmware package first. The candidate calibration is `0x2d000` bytes from ART offset `0x65000`; apply the same SKU/ART/cpu_type/fail-closed requirements as Task 5.

Do not add custom board-ID, radio-count, DBR, QRTR-instance, DT-MAC, fixed-memory, or duplicate-debugfs patches in this baseline.

- [ ] **Step 3: Record an explicit decision for patches 301–307**

Create a table with one row per experimental patch and these admission tests:

| Patch class | Required evidence before import |
|---|---|
| board-ID / number of radios | QMI/UART log shows the stock value is rejected |
| unsupported DBR module | repeatable DBR initialization failure with module identifier |
| QRTR instance | collision shown in QRTR service inventory |
| DT MAC | standard nvmem/firmware MAC path demonstrably fails |
| fixed PCI memory | reserved-memory allocation failure; patch must be BE7000-compatible-gated or use a reviewed binding |
| duplicate debugfs | current OpenWrt source lacks the upstream fix and reproduces the duplicate |

Each admitted fix receives its own commit and compile test. Do not import the seven patches as a bundle.

- [ ] **Step 4: Commit the current-driver candidate**

```bash
sh -n target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath12k-caldata
git diff --check
git add package/firmware/ipq-wifi target/linux/qualcommbe docs/be7000/ath12k-evidence.md
git commit -m "wifi: add pinned BE7000 external-radio board data"
```

- [ ] **Step 5: Compile the current-driver baseline from that commit**

```bash
tools/be7000/build.sh fetch ath12k
BE7000_MAKE_TARGETS='package/firmware/ipq-wifi/compile package/kernel/mac80211/compile' \
  tools/be7000/build.sh compile ath12k
```

Expected: OpenWrt's downloader verifies the BDF hash and both packages compile offline. Any runtime workaround remains excluded until Gate C evidence exists.

## Task 7: Finish DTS and prove the artifact is non-flashable

**Files:**

- Modify: `target/linux/qualcommbe/dts/ipq9574-be7000.dts`
- Modify: `target/linux/qualcommbe/image/ipq95xx.mk`
- Modify: `tools/be7000/verify-source.sh`
- Modify: `tools/be7000/verify-artifacts.sh`

- [ ] **Step 1: Complete the minimal diagnostic DTS**

Add only reserved-memory/radio nodes required by the compiled primary-source drivers. Keep `config@al02-c6` explicitly provisional. Do not force ath12k-first ordering or add a five-second sleep; Gate C UART/QMI timing must prove any ordering requirement.

The device packages may include:

```make
DEVICE_PACKAGES := -mtd -ubi-utils -uboot-envtools \
	kmod-ath11k-ahb ath11k-firmware-ipq9574 \
	kmod-ath12k ath12k-firmware-qcn9274 ipq-wifi-xiaomi_be7000 \
	ethtool-full iperf3
```

Keep `IMAGES :=` after all inherited macros.

- [ ] **Step 2: Require exact artifact names and extracted-FDT facts**

The verifier must require:

```text
openwrt-qualcommbe-ipq95xx-xiaomi_be7000-initramfs-uImage.itb
openwrt-qualcommbe-ipq95xx-xiaomi_be7000.manifest
profiles.json
openwrt-qualcommbe-ipq95xx-xiaomi_be7000.bom.cdx.json
```

It must fail on a second BE7000 FIT or any BE7000 sysupgrade/factory/UBI/rootfs output. Use `dumpimage` to locate and extract the FDT, then use `fdtget`/`dtc` rather than grepping FIT bytes. Require `config@al02-c6`, `xiaomi,be7000`, both NAND barriers in the built patch/config reports, no write tools in the package manifest, and no UBI/rootfs boot path.

- [ ] **Step 3: Commit the complete source candidate before a preflight build**

```bash
tools/be7000/verify-source.sh --full
git diff --check
git add target/linux/qualcommbe tools/be7000
git commit -m "qualcommbe: complete BE7000 diagnostic initramfs source"
```

Expected: the worktree is clean so `git archive HEAD` includes every source change and no uncommitted file can leak into the build.

- [ ] **Step 4: Produce a clean offline preflight build**

```bash
tools/be7000/build.sh fetch preflight
tools/be7000/build.sh compile preflight
tools/be7000/verify-source.sh --full
tools/be7000/verify-artifacts.sh artifacts/be7000/preflight
sha256sum -c artifacts/be7000/preflight/SHA256SUMS
```

The full build must compile the target kernel, mac80211 packages, and image with networking disabled. Run the kernel's `dtbs_check` for the exact BE7000 DTB and every modified binding from the same build tree. Zero unresolved new warnings are allowed; suppressions require an upstream reference and their own review.

If it fails, fix the source in a new narrow commit and repeat with a new preflight run ID. Do not call this build reproducible; Task 8 deliberately performs both attested builds from one later, clean commit.

## Task 8: Prove reproducibility and add non-publishing CI

**Files:**

- Create: `tools/be7000/compare-builds.sh`
- Create: `.github/workflows/be7000-static.yml`
- Create: `.github/workflows/be7000-build.yml`
- Create: `docs/be7000/build-verification.md`

- [ ] **Step 1: Add comparison logic and split non-publishing CI**

`compare-builds.sh run1 run2` must compare SHA-256 for the FIT, manifest, `profiles.json`, CycloneDX SBOM, expanded `.config`, and material-provenance file. On mismatch it must preserve both files and run `diffoscope` without declaring success.

`be7000-static.yml` runs shellcheck, source guard, profile-output guard, patch applicability, and DTS source checks on a standard GitHub runner.

`be7000-build.yml` runs on a self-hosted or documented larger arm64 runner with sufficient disk. It performs two fresh-volume builds and comparison. It uploads private diagnostic logs/checksums only; it must not create a release or publish the BDF-bearing FIT while license is `NOASSERTION`.

- [ ] **Step 2: Commit the attestation tooling before either build**

```bash
sh -n tools/be7000/compare-builds.sh
git add tools/be7000/compare-builds.sh .github/workflows/be7000-static.yml .github/workflows/be7000-build.yml
git diff --cached --check
git commit -m "build: add BE7000 reproducibility gates"
git status --porcelain
```

Expected: the final command is empty. Record this exact commit as the reproducibility source commit.

- [ ] **Step 3: Build twice from that one commit in independent volumes**

Use two new run IDs, build volumes, source extractions, and output directories; reuse only the content-addressed download cache.

```bash
tools/be7000/build.sh fetch run1
tools/be7000/build.sh compile run1
tools/be7000/build.sh fetch run2
tools/be7000/build.sh compile run2
```

Both compile phases must have `--network=none`, no ccache, and the same source commit, epoch, container ID, feed commits, configuration, and downloads.

- [ ] **Step 4: Compare byte-for-byte and write the factual report**

```bash
tools/be7000/compare-builds.sh artifacts/be7000/run1 artifacts/be7000/run2
tools/be7000/verify-artifacts.sh artifacts/be7000/run1
tools/be7000/verify-artifacts.sh artifacts/be7000/run2
```

Expected: all named subjects match. Reproducibility cannot be claimed from one build or from two builds sharing a writable source/build volume. Create `build-verification.md` with the exact source/feed/container IDs, hashes, sizes, schema/FIT results, retained warnings, and `not tested on hardware` for every hardware field.

- [ ] **Step 5: Commit the reproducibility report**

```bash
git add docs/be7000/build-verification.md
git diff --cached --check
git commit -m "docs: record reproducible BE7000 initramfs build"
```

## Task 9: Final source audit and stop at Gate B

**Files:**

- Create: `docs/be7000/README.md`
- Modify: `docs/superpowers/specs/2026-07-16-xiaomi-be7000-openwrt-design.md`
- Modify: `docs/be7000/build-verification.md`

- [ ] **Step 1: Write the operator entry point**

Link the design, plan, research audit, source lock, ath12k evidence, and build report. Include only build/verify commands. Do not include a flash command, `sysupgrade`, U-Boot write command, or production-router procedure.

- [ ] **Step 2: Run the final forbidden-capability and provenance audit**

```bash
tools/be7000/verify-source.sh --full
tools/be7000/verify-artifacts.sh artifacts/be7000/run1
tools/be7000/compare-builds.sh artifacts/be7000/run1 artifacts/be7000/run2
git diff --check
! git grep -n -E 'rootfs_1|Device/UbiFit|xiaomi_be7000.*sysupgrade|nand_do_upgrade|fw_setenv' -- \
  target/linux/qualcommbe/dts/ipq9574-be7000.dts \
  target/linux/qualcommbe/image/ipq95xx.mk \
  target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh
git log --oneline 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf..HEAD
git status --short --branch
```

Expected: the guards and two-build comparison pass; the grep returns no BE7000 capability hit; commits are narrow; generated artifacts remain ignored; no router state changed.

- [ ] **Step 3: Reconcile claims with evidence and commit**

Only build-time facts may be marked passed. Gate B remains blocked on a spare BE7000, verified fixed 1.8 V UART/level translator, raw+OOB+logical backups, U-Boot memory map, TFTP rehearsal, and recovery rehearsal.

```bash
git add docs/be7000/README.md docs/be7000/build-verification.md docs/superpowers/specs/2026-07-16-xiaomi-be7000-openwrt-design.md
git diff --cached --check
git commit -m "docs: hand off BE7000 initramfs research build"
git push origin codex/be7000-port
```

## Stop condition

Stop after Task 9. The next safe action is to acquire a spare BE7000 and genuine fixed 1.8 V UART hardware, validate backups and U-Boot/TFTP recovery, then perform a passive-console and RAM-only Gate B/C run. An installed `sysupgrade` with a preserved slot is not designed here because the production layout exposes no verified spare rootfs and OpenWrt NAND fallback would otherwise target the only visible `rootfs`.
