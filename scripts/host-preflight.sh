#!/usr/bin/env bash
# Read-only inventory for a future physical installation. Never formats disks.
set -euo pipefail
[[ $# -eq 0 ]] || { echo "Usage: $0" >&2; exit 2; }

echo '=== Boot and CPU ==='
if [[ -d /sys/firmware/efi ]]; then echo 'Firmware boot: UEFI'; else echo 'Firmware boot: legacy/unknown'; fi
awk -F: '/^model name[[:space:]]*:/ {sub(/^[[:space:]]+/, "", $2); print "CPU: " $2; exit}' /proc/cpuinfo
# The psABI levels are cumulative. Linux exposes SSE3 as pni and LZCNT as
# lzcnt or abm. AVX in /proc/cpuinfo normally implies usable OS XSAVE state,
# but this remains a hint rather than a CPUID/XGETBV firmware test.
awk -F: '
  function present(flag) { return index(" " flags " ", " " flag " ") != 0 }
  /^processor[[:space:]]*:/ { processor=$2; gsub(/[[:space:]]/, "", processor) }
  /^flags[[:space:]]*:/ {
    flags=$2; sub(/^[[:space:]]+/, "", flags); sub(/[[:space:]]+$/, "", flags)
    count++; missing=""
    split("cmov cx8 fpu fxsr mmx sse sse2 syscall cx16 lahf_lm popcnt pni sse4_1 sse4_2 ssse3 avx avx2 bmi1 bmi2 f16c fma movbe xsave", required, " ")
    for (i=1; i<=23; i++) if (!present(required[i])) missing=missing " " required[i]
    if (!present("lzcnt") && !present("abm")) missing=missing " lzcnt/abm"
    if (missing != "") {
      failed++
      printf "CPU %s lacks:%s\n", processor, missing
    }
  }
  END {
    if (count == 0) { print "x86-64-v3 feature hint: no CPU flags available"; exit 1 }
    if (failed == 0)
      printf "x86-64-v3 feature hint: all %d logical CPUs report required flags (verify XCR0/firmware)\n", count
    else
      printf "x86-64-v3 feature hint: %d/%d logical CPUs lack flags; use a lower -march\n", failed, count
  }
' /proc/cpuinfo
efi_bool() {
  local name="$1" file value
  file="$(find /sys/firmware/efi/efivars -maxdepth 1 -name "$name-*" -print -quit 2>/dev/null)"
  [[ -n "$file" && -r "$file" ]] || { printf '%s\n' unreadable; return; }
  value="$(od -An -tu1 -j4 -N1 "$file" | tr -d '[:space:]')"
  case "$value" in 0) echo off;; 1) echo on;; *) echo unknown;; esac
}
if [[ -d /sys/firmware/efi/efivars ]]; then
  printf 'UEFI SecureBoot=%s SetupMode=%s\n' "$(efi_bool SecureBoot)" "$(efi_bool SetupMode)"
fi

echo '=== PCI display, storage, network, and USB controllers ==='
if command -v lspci >/dev/null 2>&1; then
  lspci -nn | grep -Ei 'VGA|3D controller|Display controller|Non-Volatile memory|SATA|RAID|Ethernet|Network controller|USB controller' || true
else
  echo 'pciutils/lspci unavailable; numeric IDs and bound drivers follow from sysfs'
fi
echo '=== PCI IDs and currently bound host drivers (sysfs; no serials) ==='
for pci_device in /sys/bus/pci/devices/*; do
  [[ -f $pci_device/class && -r $pci_device/vendor && -r $pci_device/device ]] || continue
  pci_class=$(< "$pci_device/class")
  case $pci_class in
    0x01*|0x02*|0x03*|0x0c03*) ;;
    *) continue ;;
  esac
  pci_driver=unbound
  if [[ -L $pci_device/driver ]]; then
    pci_driver_path=$(readlink -f -- "$pci_device/driver" 2>/dev/null || true)
    [[ -z $pci_driver_path ]] || pci_driver=${pci_driver_path##*/}
  fi
  pci_modalias=unavailable
  [[ ! -r $pci_device/modalias ]] || pci_modalias=$(< "$pci_device/modalias")
  printf '%s class=%s id=%s:%s driver=%s modalias=%s\n' \
    "${pci_device##*/}" "$pci_class" "$(< "$pci_device/vendor")" \
    "$(< "$pci_device/device")" "$pci_driver" "$pci_modalias"
done

echo '=== Block devices (names, sizes, transport, model; no serials) ==='
lsblk -dn -o NAME,SIZE,TYPE,TRAN,MODEL
echo '=== Loaded host virtualization/network modules (built-ins not shown) ==='
if [[ -r /proc/modules ]]; then
  awk '$1 ~ /^(kvm|kvm_amd|kvm_intel|vhost|vhost_net|vhost_iotlb|tun|bridge|vfio|vfio_pci)$/ {print $1}' \
    /proc/modules | LC_ALL=C sort -u
fi
echo '=== Existing bridge interfaces (name and state only) ==='
if command -v ip >/dev/null 2>&1; then
  ip -br link show type bridge | awk '{print $1, $2}'
fi
echo '=== Currently mounted root ==='
findmnt -n -o SOURCE,FSTYPE /
echo 'Inventory only. The VM installer still refuses non-QEMU machines.'
