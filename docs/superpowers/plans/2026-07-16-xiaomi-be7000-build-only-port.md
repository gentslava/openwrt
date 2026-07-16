# Xiaomi BE7000 Build-Only OpenWrt Port Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce reproducible OpenWrt `main` artifacts for Xiaomi BE7000 while making it structurally impossible to install them on the only production router during this iteration.

**Architecture:** Keep `openwrt/openwrt` `main` as the base, use PR `#20604` only for the five-file board skeleton, and port individually reviewed Ethernet/Wi-Fi patches from `kravasuper/xiaomi_be7000`. Build inside a pinned Debian container, generate a ZSTD initramfs plus a diagnostic sysupgrade image, run source and artifact guards, and stop before all hardware actions.

**Tech Stack:** OpenWrt `main`, Linux 6.18, Qualcomm IPQ9574/IPQ9554, ath11k, ath12k, QCA8084, U-Boot FIT, POSIX shell, Docker Desktop, Debian Trixie snapshot, Git/GitHub.

---

## Locked evidence and safety boundary

| Item | Locked value / conclusion |
|---|---|
| Upstream base | `9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf` |
| PR skeleton | `3cfe47ed294c18498dbb70e903e8910350b8a1d3` from [openwrt/openwrt#20604](https://github.com/openwrt/openwrt/pull/20604) |
| Experimental source | `790d036a178c0f695c2f60d490d194091b35e595` on `kravasuper/xiaomi_be7000` |
| PR state on 2026-07-16 | Open draft; build checks pass, formalities fail; PR claims only NAND and serial; both Wi-Fi nodes are disabled in its DTS |
| Production flash inventory | One visible 80 MiB `rootfs` plus 28 MiB `overlay`; no visible `rootfs_1` |
| External radio | Production QWRT identifies QCN9224; upstream ath12k firmware path is `QCN9274/hw2.0` |
| Recovery | 1.8 V UART plus intact U-Boot can support TFTP initramfs recovery, but UART cannot repair a damaged early boot chain or MIBIB |
| Build OS | `debian:trixie-slim@sha256:020c0d20b9880058cbe785a9db107156c3c75c2ac944a6aa7ab59f2add76a7bd` |
| Debian snapshot | `20260713T000000Z` for Debian and Debian Security |
| QCN9224 BDF source | Commit `f6128066e7496aa0fb4beb32355c26b95d2d2381`, blob `89523b1950c93ea4d41a38498fb781d630d94e51`, SHA-256 `82f365f1b873436adc1d05bbc66255348b6d01ae177c08c3165bb886608f50f4` |
| Initramfs size policy | Fail static verification above 24 MiB; this is a conservative project gate, not a proven U-Boot limit |

Explicit exclusions for every task in this plan:

- Do not connect UART, reboot `home.router`, TFTP boot, run `sysupgrade`, write NAND, edit MIBIB, change boot variables, or change router configuration.
- Do not merge `kravasuper/xiaomi_be7000` or change `main`; port only the named files/hunks to `codex/be7000-port`.
- Do not add `rootfs_1`, `ubiformat`, `nand_do_upgrade`, `fw_setenv`, `fw_printenv`, `Device/UbiFit`, `factory.ubi`, boot-success writers, NFC packages, automatic Wi-Fi defaults, packet-steering/SMP tuning, or global `CPU_TYPE:=cortex-a73`.
- Do not publish ART, calibration dumps, MAC addresses, NAND backups, secrets, or any binary copied from the production router.
- Do not claim working LAN, WAN, 2.4 GHz, 5 GHz, 160 MHz, recovery, or installability without the spare-router gates in the design document.

## Task 1: Lock provenance and add source safety guards

**Files:**

- Create: `docs/be7000/source-lock.md`
- Create: `tools/be7000/verify-source.sh`
- Modify: `.gitignore`

- [ ] **Step 1: Confirm the branch and exact source objects**

Run:

```bash
git status --short --branch
git rev-parse upstream/main upstream/pr-20604 kravasuper/xiaomi_be7000
git merge-base --is-ancestor 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf HEAD
git remote get-url origin
git remote get-url upstream
git remote get-url kravasuper
```

Expected: branch `codex/be7000-port`; the three object IDs match the table; the ancestry command exits 0; remotes resolve to `gentslava/openwrt`, `openwrt/openwrt`, and `kravasuper/openwrt` respectively.

- [ ] **Step 2: Write the provenance ledger**

Record in `docs/be7000/source-lock.md`:

- all three Git object IDs and URLs;
- the BDF URL, Git blob ID, byte length `227040`, and SHA-256;
- the Debian image digest and snapshot date;
- the five feed commits from Task 7;
- a table mapping every imported patch to its original ref and whether it is copied unchanged or manually rebased;
- a statement that binaries in `bin/` and `artifacts/be7000/` are outputs, not releases.

- [ ] **Step 3: Add a failing full-policy guard before the board exists**

Implement `tools/be7000/verify-source.sh` with `set -eu`. It must support:

```text
verify-source.sh --preflight
verify-source.sh --full
```

`--preflight` verifies locked refs/remotes and confirms the current branch descends from the locked upstream base. `--full` additionally:

- requires the BE7000 DTS, image profile, both caldata scripts, integrated/external radio patches, and explicit platform upgrade refusal;
- rejects newly added lines containing these patterns within BE7000 device/build/upgrade changes: `rootfs_1`, `ubiformat`, `nand_do_upgrade`, `fw_setenv`, `fw_printenv`, `factory.ubi`, `Device/UbiFit`, `mtd write`, and `bootargs.*rootfs`; existing unrelated lines and documentation are outside this scan;
- rejects modifications to `include/target.mk` and any NFC or automatic Wi-Fi-default files in the BE7000 diff;
- verifies the BDF URL contains the pinned commit and its `HASH:=` is the locked SHA-256;
- prints each failed invariant to stderr and returns non-zero.

Run:

```bash
sh -n tools/be7000/verify-source.sh
tools/be7000/verify-source.sh --preflight
tools/be7000/verify-source.sh --full
```

Expected: syntax and preflight pass; full mode fails with explicit missing-BE7000-component messages.

- [ ] **Step 4: Ignore generated output**

Add `/artifacts/be7000/` and `/.be7000-build-state/` to `.gitignore`. Do not ignore tracked reports under `docs/be7000/`.

- [ ] **Step 5: Commit**

```bash
git add .gitignore docs/be7000/source-lock.md tools/be7000/verify-source.sh
git diff --cached --check
git commit -m "docs: lock BE7000 sources and safety policy"
```

Expected: one documentation/guard commit; the worktree is clean.

## Task 2: Import the minimal board skeleton and make upgrade fail closed

**Files:**

- Create: `target/linux/qualcommbe/dts/ipq9574-be7000.dts`
- Modify: `target/linux/qualcommbe/image/ipq95xx.mk`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/01_leds`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/02_network`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh`

- [ ] **Step 1: Import PR #20604 without committing it**

```bash
git cherry-pick --no-commit 3cfe47ed294c18498dbb70e903e8910350b8a1d3
git diff --stat
git diff --check
```

Expected: exactly the five PR paths above are changed. Resolve drift against current `main`; do not accept any extra file.

- [ ] **Step 2: Reduce the image profile to build-only semantics**

In `target/linux/qualcommbe/image/ipq95xx.mk`, keep a `Device/xiaomi_be7000` profile with:

```make
$(call Device/FitImage)
DEVICE_VENDOR := Xiaomi
DEVICE_MODEL := BE7000
DEVICE_DTS_CONFIG := config@al02-c6
SOC := ipq9574
DEVICE_PACKAGES := -uboot-envtools
```

Keep only the normal `sysupgrade-tar | append-metadata` diagnostic output inherited from `Device/Default`. Remove any UBI factory image, install recipe, rootfs partition selection, and boot-environment dependency.

- [ ] **Step 3: Add an explicit installation refusal**

In `platform_check_image()` add a `xiaomi,be7000` case that prints:

```text
Xiaomi BE7000 images from this branch are build-only; installation is disabled.
```

and returns 1. Add the same board case at the top of `platform_do_upgrade()` so a forced path also returns 1 before any generic upgrade helper. Leave behavior for existing boards unchanged.

Do not copy the PR's `nand_do_upgrade` call. Do not add `fw_*env` to ramfs copy lists.

- [ ] **Step 4: Normalize board helpers**

Use `label-mac-device` only after the ART MAC mapping is added in Task 3. For now keep network setup limited to deterministic interface grouping and use upstream LED function/color naming. Verify `01_leds` remains executable.

- [ ] **Step 5: Exercise the negative guard**

```bash
sh -n target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh
sh -n target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/01_leds
sh -n target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/02_network
tools/be7000/verify-source.sh --full
```

Expected: shell syntax passes. Full mode still fails only for the Wi-Fi/caldata components not yet implemented; it must pass the upgrade-refusal and forbidden-pattern checks.

- [ ] **Step 6: Commit**

```bash
git add target/linux/qualcommbe
git diff --cached --check
git commit -m "qualcommbe: add fail-closed Xiaomi BE7000 skeleton"
```

## Task 3: Port Ethernet, LEDs, partitions, and factory MAC wiring

**Files:**

- Modify: `target/linux/qualcommbe/dts/ipq9574-be7000.dts`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/01_leds`
- Modify: `target/linux/qualcommbe/ipq95xx/base-files/etc/board.d/02_network`
- Create: `target/linux/qualcommbe/patches-6.18/0362-clk-qcom-nsscc-qca8k-keep-QCA8084-AHB-clocks-on.patch`
- Create: `target/linux/qualcommbe/patches-6.18/0701-net-phy-qca808x-enable-qca8084-leds.patch`
- Create: `target/linux/qualcommbe/patches-6.18/0707-net-phy-qca808x-disable-EEE-on-QCA8084-QXGMII.patch`

- [ ] **Step 1: Port only the selected QCA8084 fixes**

Use these files from `kravasuper/xiaomi_be7000` as source:

```text
target/linux/qualcommbe/patches-6.18/0356-clk-qcom-nsscc-qca8k-keep-QCA8084-AHB-clocks-on.patch
target/linux/qualcommbe/patches-6.18/0701-net-phy-qca808x-enable-qca8084-leds.patch
target/linux/qualcommbe/patches-6.18/0707-net-phy-qca808x-disable-EEE-on-QCA8084-QXGMII.patch
```

Rebase the first patch as `0362-...` because current upstream already owns patch number 0356. Copy 0701 and 0707 only after confirming their context against kernel 6.18. Do not port kravasuper's modified `0342` NAPI budgets or the removed XPCS lookup experiment.

- [ ] **Step 2: Port the board's wired topology**

From the experimental final DTS, manually port only:

- QCA8084/QXGMII nodes and clocks needed by this board;
- MDIO/PHY mapping and Ethernet aliases;
- WAN on physical port 1 and LAN on physical ports 2, 3, and 4;
- status LEDs and keys;
- NAND/UBI layout description that matches the already inventoried 128 MiB hardware without inventing `rootfs_1`;
- ART nvmem cells and per-interface MAC references.

Keep `bootargs` free of a rootfs partition override. Preserve the production calibration partition as read-only in DTS.

- [ ] **Step 3: Make board.d mapping explicit**

In `02_network`, emit one WAN interface and the three LAN interfaces matching the DTS labels. Set the label MAC only from an ART nvmem-backed interface; never hardcode or derive a published MAC address.

- [ ] **Step 4: Run source-only patch and DTS invariants**

The pinned Linux builder is introduced in Task 7, so do not attempt a native macOS OpenWrt build here. Inspect the imported patches and DTS before committing:

```bash
git diff --check
test -f target/linux/qualcommbe/patches-6.18/0362-clk-qcom-nsscc-qca8k-keep-QCA8084-AHB-clocks-on.patch
test -f target/linux/qualcommbe/patches-6.18/0701-net-phy-qca808x-enable-qca8084-leds.patch
test -f target/linux/qualcommbe/patches-6.18/0707-net-phy-qca808x-disable-EEE-on-QCA8084-QXGMII.patch
! git diff 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf -- include/target.mk | grep -q .
! grep -Eq 'rootfs_1|bootargs.*rootfs' target/linux/qualcommbe/dts/ipq9574-be7000.dts
```

Expected: patch order is explicit, the global target CPU file is untouched, and the DTS has no forbidden root override. Actual patch application and DTS compilation are mandatory in Task 8's clean container build.

- [ ] **Step 5: Re-run guards and commit**

```bash
tools/be7000/verify-source.sh --full
git diff --check
git add target/linux/qualcommbe
git commit -m "qualcommbe: wire BE7000 Ethernet and factory data"
```

Expected: full guard still fails only for missing radio support.

## Task 4: Add integrated IPQ9574 ath11k support

**Files:**

- Create: `package/kernel/mac80211/patches/ath11k/950-wifi-ath11k-add-ipq9574-support.patch`
- Create: `package/kernel/mac80211/patches/ath11k/951-wifi-ath11k-use-iommu-paging-domain-allocator.patch`
- Create: `package/kernel/mac80211/patches/ath11k/952-wifi-ath11k-drop-pcie-pme-capability-for-ipq9574.patch`
- Create: `target/linux/qualcommbe/patches-6.18/0702-dt-bindings-clk-qcom-ipq9574-add-wcss-q6-clocks.patch`
- Create: `target/linux/qualcommbe/patches-6.18/0703-clk-qcom-gcc-ipq9574-add-wcss-q6-clocks.patch`
- Create: `target/linux/qualcommbe/patches-6.18/0704-remoteproc-qcom-q6v5-wcss-add-ipq9574-support.patch`
- Modify: `package/firmware/ath11k-firmware/Makefile`
- Modify: `package/kernel/mac80211/ath.mk`
- Modify: `package/kernel/linux/modules/netsupport.mk`
- Modify: `target/linux/qualcommbe/config-6.18`
- Create: `target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath11k-caldata`

- [ ] **Step 1: Import the six isolated driver/kernel patches**

Restore the exact named files from `kravasuper/xiaomi_be7000`, then inspect every hunk against current upstream. The accepted functionality is limited to IPQ9574 WCSS clocks/remoteproc, the IPQ9574 ath11k hardware definition, IOMMU paging allocation, and the IPQ9574 PME quirk.

```bash
git diff --check
make target/linux/prepare QUILT=1 V=s
```

Expected: the full kernel patch series applies without offset/reject files.

- [ ] **Step 2: Add pinned IPQ9574 firmware packaging**

Port only the IPQ9574 package stanza from kravasuper. Lock the firmware source to:

```text
commit: 2044a5b7e0da88a34c728a62e7f262b67c141739
mirror hash: 281e3361ab20d3bcff78498dafaa3db9abce5440ea6bb20c83042812afd453e5
package: ath11k-firmware-ipq9574
firmware path: IPQ9574/hw1.0
```

Do not replace firmware sources for existing devices.

- [ ] **Step 3: Add dependencies and calibration extraction**

- Allow `kmod-ath11k-ahb` on `TARGET_qualcommbe` in `ath.mk`.
- Allow `kmod-qrtr-smd` on `TARGET_qualcommbe` in `netsupport.mk`.
- Add the required `CONFIG_QCOM_Q6V5_MPD=y` and `CONFIG_QRTR_SMD=m` target symbols without deleting current upstream symbols.
- Add `11-ath11k-caldata` with a board-name case for `xiaomi,be7000`, extracting exactly `0x20000` bytes from ART offset `0x1000` into the IPQ9574 firmware location.
- Keep the script no-op for every other board and shellcheck-compatible POSIX shell.

- [ ] **Step 4: Validate integrated-radio source wiring**

```bash
git diff --check
grep -F 'CONFIG_QCOM_Q6V5_MPD=y' target/linux/qualcommbe/config-6.18
grep -F 'CONFIG_QRTR_SMD=m' target/linux/qualcommbe/config-6.18
grep -F 'IPQ9574/hw1.0' package/firmware/ath11k-firmware/Makefile
grep -F '2044a5b7e0da88a34c728a62e7f262b67c141739' package/firmware/ath11k-firmware/Makefile
```

Expected: required kernel symbols and pinned firmware package are present. Patch application and compilation are mandatory in Task 8.

- [ ] **Step 5: Commit**

```bash
sh -n target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath11k-caldata
tools/be7000/verify-source.sh --full
git diff --check
git add package/firmware/ath11k-firmware package/kernel/mac80211 package/kernel/linux/modules/netsupport.mk target/linux/qualcommbe
git commit -m "wifi: add IPQ9574 ath11k support for BE7000"
```

Expected: full guard now reports only missing external-radio/BDF or final-DTS items.

## Task 5: Add external QCN9224 support with pinned board data

**Files:**

- Create: `package/kernel/mac80211/patches/ath12k/301-wifi-ath12k-allow-dt-board-id-override.patch`
- Create: `package/kernel/mac80211/patches/ath12k/302-wifi-ath12k-allow-dt-num-radios-override.patch`
- Create: `package/kernel/mac80211/patches/ath12k/303-wifi-ath12k-ignore-unsupported-direct-buffer-modules.patch`
- Create: `package/kernel/mac80211/patches/ath12k/304-wifi-ath12k-force-unique-qcn9274-qrtr-instance.patch`
- Create: `package/kernel/mac80211/patches/ath12k/305-wifi-ath12k-use-dt-mac-address.patch`
- Create: `package/kernel/mac80211/patches/ath12k/306-wifi-ath12k-use-fixed-memory-region-for-pci.patch`
- Create: `package/kernel/mac80211/patches/ath12k/307-wifi-ath12k-avoid-duplicate-soc-debugfs-files.patch`
- Modify: `package/firmware/ipq-wifi/Makefile`
- Create: `target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath12k-caldata`

- [ ] **Step 1: Import and rebase the seven ath12k patches**

Restore only the named patches from `kravasuper/xiaomi_be7000`. Review that they implement the documented board-ID override, radio-count override, unsupported DBR skip, unique QRTR instance, DT MAC address, fixed PCI memory region, and duplicate debugfs fix. Reject unrelated debug or global behavior changes.

- [ ] **Step 2: Download the BDF as a separate pinned asset**

In `package/firmware/ipq-wifi/Makefile`, retain the official `PKG_SOURCE_URL` and add a separate OpenWrt `Download/xiaomi_be7000_qcn9224_bdf` block:

```make
FILE:=board-xiaomi_be7000.qcn9274
URL:=https://raw.githubusercontent.com/kravasuper/firmware_qca-wireless/f6128066e7496aa0fb4beb32355c26b95d2d2381
HASH:=82f365f1b873436adc1d05bbc66255348b6d01ae177c08c3165bb886608f50f4
```

Copy the downloaded file into `$(PKG_BUILD_DIR)` during `Build/Prepare`. Add `xiaomi_be7000` to `ALLWIFIBOARDS` and generate `ipq-wifi-xiaomi_be7000`. Keep the `.qcn9274` suffix because the driver installs this QCN9224 board file into `ath12k/QCN9274/hw2.0`.

- [ ] **Step 3: Verify BDF provenance independently**

```bash
curl -fL \
  -o /tmp/board-xiaomi_be7000.qcn9274 \
  https://raw.githubusercontent.com/kravasuper/firmware_qca-wireless/f6128066e7496aa0fb4beb32355c26b95d2d2381/board-xiaomi_be7000.qcn9274
test "$(wc -c < /tmp/board-xiaomi_be7000.qcn9274 | tr -d ' ')" -eq 227040
test "$(shasum -a 256 /tmp/board-xiaomi_be7000.qcn9274 | awk '{print $1}')" = 82f365f1b873436adc1d05bbc66255348b6d01ae177c08c3165bb886608f50f4
```

Expected: both tests exit 0. Task 8 separately proves that OpenWrt's downloader obtains the same bytes under the filename declared by the `Download` block; never weaken the hash check.

- [ ] **Step 4: Add external-radio calibration extraction**

Add `11-ath12k-caldata` for `xiaomi,be7000`, extracting exactly `0x2d000` bytes from ART offset `0x65000` for the stock single-phy radio. Do not add a second-phy calibration path without matching hardware evidence.

- [ ] **Step 5: Compile and commit**

```bash
sh -n target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware/11-ath12k-caldata
grep -F 'f6128066e7496aa0fb4beb32355c26b95d2d2381' package/firmware/ipq-wifi/Makefile
grep -F '82f365f1b873436adc1d05bbc66255348b6d01ae177c08c3165bb886608f50f4' package/firmware/ipq-wifi/Makefile
tools/be7000/verify-source.sh --full
git diff --check
git add package/firmware/ipq-wifi package/kernel/mac80211/patches/ath12k target/linux/qualcommbe/ipq95xx/base-files/etc/hotplug.d/firmware
git commit -m "wifi: add pinned QCN9224 board data support"
```

## Task 6: Enable both radios in DTS and finish the safe device profile

**Files:**

- Modify: `target/linux/qualcommbe/dts/ipq9574-be7000.dts`
- Modify: `target/linux/qualcommbe/image/ipq95xx.mk`
- Modify: `docs/be7000/source-lock.md`

- [ ] **Step 1: Port only the final radio-related DTS nodes**

From `kravasuper/xiaomi_be7000:target/linux/qualcommbe/dts/ipq9574-be7000.dts`, manually port:

- reserved memory required by IPQ9574 WCSS and the external PCI radio;
- the integrated `qcom,ipq9574-wifi` node with ART calibration and MAC references;
- the enabled PCIe node for the external QCN9224 using the driver's `qcn9274` compatible ID;
- `qcom,board-id = <0x02>`, one-radio override, fixed memory region, calibration, and MAC properties supported by the imported patches.

Do not port `bootargs-append`, `rootfs_1`, NFC, boot-success, or factory installation nodes.

- [ ] **Step 2: Finish package selection**

Set the BE7000 `DEVICE_PACKAGES` to the minimal diagnostic set:

```make
-uboot-envtools kmod-ath11k-ahb ath11k-firmware-ipq9574 \
kmod-ath12k ath12k-firmware-qcn9274 ipq-wifi-xiaomi_be7000 \
kmod-qrtr-smd ethtool-full iperf3
```

Keep `DEVICE_DTS_CONFIG := config@al02-c6`. Do not enable LuCI, NFC, extra filesystems, VPN packages, acceleration experiments, or automated wireless configuration in this hardware-validation image.

- [ ] **Step 3: Do not guess radio load ordering**

Record in `docs/be7000/source-lock.md` that upstream comments report weak ath11k signal when ath11k initializes before ath12k, with a claimed improvement from ath12k-first plus about five seconds delay. Do not add a sleep or forced order in this build-only iteration: the exact need and timing must be measured at Gate C with repeated UART logs.

- [ ] **Step 4: Run the complete source guard and profile invariants**

```bash
tools/be7000/verify-source.sh --full
grep -F 'DEVICE_DTS_CONFIG := config@al02-c6' target/linux/qualcommbe/image/ipq95xx.mk
grep -F 'qcom,ipq9574-wifi' target/linux/qualcommbe/dts/ipq9574-be7000.dts
grep -F 'qcom,board-id = <0x02>' target/linux/qualcommbe/dts/ipq9574-be7000.dts
! grep -Eq 'rootfs_1|bootargs.*rootfs|nfc' target/linux/qualcommbe/dts/ipq9574-be7000.dts
```

Expected: full guard passes for the first time and both radio definitions are present without install or NFC additions. DTS and driver compilation are mandatory in Task 8.

- [ ] **Step 5: Commit**

```bash
git diff --check
git add target/linux/qualcommbe docs/be7000/source-lock.md
git commit -m "qualcommbe: enable BE7000 radios without install path"
```

## Task 7: Add the reproducible Linux build pipeline

**Files:**

- Create: `feeds.conf.be7000`
- Create: `configs/xiaomi_be7000_defconfig`
- Create: `tools/be7000/Dockerfile`
- Create: `tools/be7000/build.sh`
- Create: `tools/be7000/in-container-build.sh`
- Create: `tools/be7000/verify-artifacts.sh`
- Modify: `docs/be7000/source-lock.md`

- [ ] **Step 1: Pin every feed**

Create `feeds.conf.be7000` using OpenWrt's `URL^commit` syntax:

```text
src-git packages https://git.openwrt.org/feed/packages.git^ebb7c18a5d50fee8e79b0ee3e604da1e7339914b
src-git luci https://git.openwrt.org/project/luci.git^25b3d5b9908687dceabe7804b4003ce345323ced
src-git routing https://git.openwrt.org/feed/routing.git^c7872431105f69894201dc522b7560e47d1e8ba9
src-git telephony https://git.openwrt.org/feed/telephony.git^5d68d53c160a325ea9d03fce393e051573bcc736
src-git video https://git.openwrt.org/feed/video.git^a951381b6c58b9b1eb087f09c9a20cff4ffe8063
```

- [ ] **Step 2: Add the minimal tracked defconfig**

`configs/xiaomi_be7000_defconfig` must select:

```text
CONFIG_TARGET_qualcommbe=y
CONFIG_TARGET_qualcommbe_ipq95xx=y
CONFIG_TARGET_qualcommbe_ipq95xx_DEVICE_xiaomi_be7000=y
CONFIG_TARGET_ROOTFS_INITRAMFS=y
CONFIG_TARGET_INITRAMFS_COMPRESSION_ZSTD=y
CONFIG_DEVEL=y
CONFIG_BUILD_LOG=y
```

Do not select `CONFIG_ALL`, `CONFIG_ALL_KMODS`, `CONFIG_ALL_NONSHARED`, or SDK/ImageBuilder outputs. Package selections belong in the device profile unless a config-only dependency is proven.

- [ ] **Step 3: Build a pinned toolchain image**

`tools/be7000/Dockerfile` must:

- use the exact Debian digest from the evidence table;
- rewrite Debian and Debian Security sources to snapshot `20260713T000000Z` and disable `Check-Valid-Until` only for that frozen snapshot;
- install current OpenWrt build prerequisites plus `ccache`, `device-tree-compiler`, `u-boot-tools`, `jq`, `rsync`, `zstd`, `file`, and CA certificates;
- set locale to `C.UTF-8` and timezone to UTC;
- contain no source code or secrets.

Build it:

```bash
docker build --platform linux/arm64 -t openwrt-be7000-builder:trixie-20260713 -f tools/be7000/Dockerfile .
```

Expected: the final image is Linux arm64 and `dumpimage`, `dtc`, `git`, compilers, Python, `rsync`, and `zstd` are present.

- [ ] **Step 4: Implement an unprivileged, case-sensitive build workspace**

`tools/be7000/build.sh` must:

1. require a clean Git worktree unless `ALLOW_DIRTY=1` is explicit;
2. run `tools/be7000/verify-source.sh --full` before Docker;
3. create named Docker volumes for the Linux build tree and ccache, avoiding a macOS case-insensitive build directory;
4. use a short root-owned sync phase to `rsync` the repository into the volume and set ownership;
5. run `in-container-build.sh` as a non-root numeric user;
6. export only final images/reports to `artifacts/be7000/`, then restore host ownership;
7. never mount SSH agents, tokens, `$HOME`, `/dev`, or router backups.

`in-container-build.sh` must:

1. copy `feeds.conf.be7000` to generated `feeds.conf`;
2. run `./scripts/feeds update -a` and `./scripts/feeds install -a`;
3. copy the tracked defconfig to `.config`, then run `make defconfig`;
4. save the expanded `.config` into the report directory;
5. run `make download -j8`, then `make -j"$(nproc)"`, retrying a failure once with `make -j1 V=s` while preserving both logs;
6. call `verify-artifacts.sh` before export.

Use `SOURCE_DATE_EPOCH` from the locked upstream base commit and pass it explicitly into the build container.

- [ ] **Step 5: Add artifact verification**

`tools/be7000/verify-artifacts.sh` must fail unless it finds exactly one BE7000:

- `initramfs-uImage.itb`;
- `sysupgrade.bin`;
- kernel/package manifest and profile JSON;
- expanded config and build logs.

It must:

- enforce the 24 MiB initramfs policy gate;
- run `dumpimage -l` and require `config@al02-c6` plus the BE7000 DTB;
- validate the sysupgrade tar and OpenWrt metadata without executing upgrade code;
- assert the sysupgrade contains no `rootfs_1`, bootloader, MIBIB, ART, TRAINING, LICENSE, or bdata target;
- write `SHA256SUMS`, `source-refs.txt`, `feeds-lock.txt`, `fit-report.txt`, and `sysupgrade-report.txt`;
- create `DO-NOT-FLASH.txt` stating that installation is disabled and hardware is unverified.

- [ ] **Step 6: Test script failure paths before a full build**

```bash
sh -n tools/be7000/build.sh tools/be7000/in-container-build.sh tools/be7000/verify-artifacts.sh
tools/be7000/verify-artifacts.sh /tmp/nonexistent-be7000-artifacts
```

Expected: syntax passes; verifier exits non-zero with a precise missing-artifact error.

- [ ] **Step 7: Commit**

```bash
git add feeds.conf.be7000 configs/xiaomi_be7000_defconfig tools/be7000 docs/be7000/source-lock.md
git diff --cached --check
git commit -m "build: add reproducible BE7000 container pipeline"
```

## Task 8: Produce and inspect the first build-only artifacts

**Files:**

- Generated and ignored: `artifacts/be7000/**`
- Create: `docs/be7000/build-verification.md`

- [ ] **Step 1: Run the clean build**

```bash
git status --porcelain
tools/be7000/build.sh
```

Expected: the first command is empty. The build completes in the Linux volume, the artifact verifier passes, and files appear only under ignored `artifacts/be7000/` plus OpenWrt's normal ignored build paths.

- [ ] **Step 2: Inspect reports independently**

```bash
tools/be7000/verify-source.sh --full
tools/be7000/verify-artifacts.sh artifacts/be7000
shasum -a 256 -c artifacts/be7000/SHA256SUMS
grep -F 'config@al02-c6' artifacts/be7000/fit-report.txt
grep -F 'installation is disabled' artifacts/be7000/DO-NOT-FLASH.txt
git status --short
```

Expected: all checks pass; Git shows no generated binaries.

- [ ] **Step 3: Record exact results without making hardware claims**

Write `docs/be7000/build-verification.md` with:

- source, feed, Docker image, and artifact SHA-256 values;
- image sizes and the 24 MiB policy result;
- successful DTS/kernel/package/FIT/metadata checks;
- warnings or compiler diagnostics retained in logs;
- explicit `not tested on hardware` results for LAN, WAN, radios, thermals, watchdog, TFTP, recovery, and installation;
- the next gate: acquire a spare BE7000 and genuine 1.8 V UART hardware.

- [ ] **Step 4: Commit the report**

```bash
git add docs/be7000/build-verification.md
git diff --cached --check
git commit -m "docs: record BE7000 build-only verification"
```

## Task 9: Final audit, push, and stop at the hardware gate

**Files:**

- Modify: `docs/superpowers/specs/2026-07-16-xiaomi-be7000-openwrt-design.md`
- Create: `docs/be7000/README.md`

- [ ] **Step 1: Add a concise operator entry point**

`docs/be7000/README.md` must link the design, this plan, source lock, and build report. It must give only build/verification commands and explicitly omit flashing commands.

- [ ] **Step 2: Reconcile design and implementation**

Update the design only for proven build-time facts. Preserve the Gate B/C/D requirements and the prohibition on touching the production router.

- [ ] **Step 3: Run the final audit**

```bash
tools/be7000/verify-source.sh --full
tools/be7000/verify-artifacts.sh artifacts/be7000
git diff --check
git log --oneline --decorate 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf..HEAD
git diff --name-status 9e43544bc6ecea0e472ee6cc1bdf1e44ff199cdf..HEAD
git status --short --branch
```

Expected:

- all source and artifact guards pass;
- no forbidden install/slot/environment/NFC/tuning path is present;
- commits remain narrow and reviewable;
- the worktree is clean;
- no hardware or external infrastructure state has changed.

- [ ] **Step 4: Commit and push the review branch**

```bash
git add docs/be7000/README.md docs/superpowers/specs/2026-07-16-xiaomi-be7000-openwrt-design.md
git diff --cached --check
git commit -m "docs: hand off BE7000 build-only port"
git push origin codex/be7000-port
```

Expected: branch is pushed to `gentslava/openwrt`; no PR is opened and no firmware is published as a release unless the user separately requests it.

## Stop condition

Implementation ends after Task 9. The next action is not a production-router experiment. It is either:

1. obtain a spare BE7000, a genuine 1.8 V UART, complete per-device backups, and rehearse U-Boot/TFTP recovery; or
2. continue source-only rebase/review work while waiting for spare hardware.

Any request to boot or install an image is a new, explicit operation requiring a fresh recovery audit and user authorization.
