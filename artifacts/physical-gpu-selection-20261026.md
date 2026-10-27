# Exact GPU and KVM vendor selection gate · 2026-10-26 UTC

## Gate change

[`verify-physical-kernel-config.py`](../scripts/verify-physical-kernel-config.py)
now rejects any unselected in-tree GPU backend among AMDGPU, i915, Xe and
Nouveau. A hybrid build can select two or more with repeated `--gpu` options;
the gate then accepts those explicitly selected backends. `--host-kvm amd`
rejects Intel KVM, and `--host-kvm intel` rejects AMD KVM. The
`--physical-only` path explicitly rejects the Virtio DRM display driver as
well as the other guest Virtio switches. The existing real PAMD5B config
still passes. Regression tests inject an unselected i915 module, an Intel KVM
backend and a Virtio display into actual resolved AMD configs and check that
the relevant gate rejects each; explicitly selecting both AMDGPU and i915
passes the hybrid-selection check.

## Isolated Gentoo 7.3 Kconfig previews

The encrypted Btrfs VM stayed booted from A with two vCPUs, host affinity
CPUs 4–5 and nice 10. No VM was stopped and no physical host kernel was
changed. The PAMD5B build tree's `.config` SHA-256 stayed
`2d6d65098de8e51ab20d7abb171bd8d2c507857664469b78597c6be1467e123a`.
Private copies of that config were changed only at the four in-tree GPU
backend symbols, then resolved with the built Gentoo 7.3
`scripts/kconfig/conf --olddefconfig` and Clang/LLD/LLVM tools. The direct
Kconfig path did not reproduce all of `make`'s compiler and Rust probe
metadata; these are symbol-resolution previews, not build-ready exact kernel
configs.

| Requested GPU | Resolved selected backend | Other three | `=m` symbols | Private resolved SHA-256 |
| --- | --- | --- | ---: | --- |
| Intel i915 | `CONFIG_DRM_I915=m` | `n` | 7 | `3111dc02de0693a900b3ec93e3c64a27e0cd170eb273d1ba65b39acd20eb7257` |
| Intel Xe | `CONFIG_DRM_XE=m` | `n` | 12 | `b8d7bc60c0a7c4a1225be2c500e0c192dfdaaa64c6565007ad44c9cd6e5f57f5` |
| Nouveau | `CONFIG_DRM_NOUVEAU=m` | `n` | 12 | `2aa057dbbddf6259d57e39716ca46ddb834b05581b771cbe4538ffad452ee5cf` |

The resolved module-symbol inventories were:

```text
i915:    DRM_BUDDY DRM_DISPLAY_HELPER DRM_I915 DRM_TTM I2C_ALGOBIT INTEL_GTT R8169
Xe:      DRM_BUDDY DRM_DISPLAY_HELPER DRM_EXEC DRM_GPUSVM DRM_GPUVM DRM_SCHED
         DRM_SUBALLOC_HELPER DRM_TTM DRM_TTM_HELPER DRM_XE I2C_ALGOBIT R8169
Nouveau: DRM_DISPLAY_HELPER DRM_EXEC DRM_GPUVM DRM_NOUVEAU DRM_NOUVEAU_CH7006
         DRM_NOUVEAU_SIL164 DRM_SCHED DRM_TTM DRM_TTM_HELPER I2C_ALGOBIT
         MXM_WMI R8169
```

Each preview passed the common physical config gate with a temporary
allowlist generated from its own `=m` symbols. That **does not** constitute
an independent module review: the list was derived from the same config it
checked. It exposes extra symbols, such as Nouveau's CH7006 and SIL164
helpers, that need a device-specific decision before a real build. No module
tree was built, signed or loaded for these previews. The inherited AMD CPU,
AMD KVM, Realtek NIC and existing storage choices do not represent an Intel
CPU host. Intel GPU PCI IDs, display/firmware behavior, Nouveau card support,
proprietary NVIDIA userspace and physical boot remain untested.
