#!/usr/bin/env bash
# Disposable virtio VM only: fail if the reviewed loadable-module surface grows.
set -euo pipefail
[[ $# -eq 0 || ( $# -eq 1 && ( $1 == --builtout || $1 == --disabled ) ) ]] || {
  echo "Usage: $0 [--builtout|--disabled]" >&2; exit 2
}
builtout=0
disabled=0
if [[ $# -eq 1 ]]; then
  [[ $1 != --builtout ]] || builtout=1
  [[ $1 != --disabled ]] || disabled=1
fi
[[ $EUID -eq 0 ]] || { echo 'Run as root in the VM' >&2; exit 2; }
[[ $(getenforce) == Enforcing ]] || { echo 'SELinux is not enforcing' >&2; exit 1; }
release=$(uname -r)
if (( disabled )); then
  zcat /proc/config.gz | grep -x '# CONFIG_MODULES is not set' >/dev/null || {
    echo 'Kernel module loader is still enabled' >&2; exit 1
  }
  [[ ! -s /proc/modules ]] || { echo 'A module appears in /proc/modules' >&2; exit 1; }
  [[ -d /lib/modules/$release &&
     -z $(find "/lib/modules/$release" -type f -name '*.ko*' -print -quit) ]] || {
    echo 'Disabled-loader release has an unexpected module tree' >&2; exit 1
  }
  ! zcat /proc/config.gz | grep -E '^CONFIG_[A-Za-z0-9_]+=m$' || {
    echo 'Disabled-loader kernel still has an =m option' >&2; exit 1
  }
  echo 'Verified CONFIG_MODULES=n, no installed .ko files, and no loaded modules.'
  exit 0
fi
policy=/etc/modprobe.d/99-hostile-vm.conf
[[ -f $policy && ! -L $policy && $(stat -c %u "$policy") == 0 ]] &&
  (( (8#$(stat -c %a "$policy") & 8#22) == 0 )) || {
  echo 'VM module policy is missing or writable by non-root' >&2; exit 1
}
zcat /proc/config.gz | grep -x 'CONFIG_MODULE_SIG_FORCE=y' >/dev/null || {
  echo 'Signed-module enforcement is disabled' >&2; exit 1
}
[[ $(lsmod | wc -l) -eq 1 ]] || { echo 'An unexpected module is loaded' >&2; exit 1; }
expected=(ip_tunnel nf_log_syslog nf_reject_ipv4 nf_reject_ipv6 sit tunnel4
          x86_pkg_temp_thermal xt_LOG xt_MASQUERADE xt_addrtype xt_mark)
[[ -d /lib/modules/$release ]] || { echo 'Running release has no module metadata directory' >&2; exit 1; }
mapfile -t installed < <(find "/lib/modules/$release" -type f -name '*.ko' -printf '%f\n' |
  sed 's/\.ko$//' | LC_ALL=C sort)
mapfile -t expected_sorted < <(printf '%s\n' "${expected[@]}" | LC_ALL=C sort)
if (( builtout )); then
  [[ ${#installed[@]} -eq 0 && -z $(find "/lib/modules/$release" -type f -name '*.ko*' -print -quit) ]] || {
    echo 'Minimal kernel still has loadable modules' >&2; exit 1
  }
  ! zcat /proc/config.gz | grep -E '^CONFIG_[A-Za-z0-9_]+=m$' || {
    echo 'Minimal running kernel still permits built modules' >&2; exit 1
  }
else
  [[ "${installed[*]}" == "${expected_sorted[*]}" ]] || {
    echo "Installed module inventory changed for $release; review the VM policy" >&2; exit 1
  }
fi
for module in "${expected[@]}"; do
  grep -qx "blacklist $module" "$policy" || { echo "Missing blacklist: $module" >&2; exit 1; }
  grep -qx "blacklist $module" <(modprobe -c) || {
    echo "modprobe did not activate blacklist: $module" >&2; exit 1
  }
done
if (( ! builtout )); then
  for alias in ipt_LOG ip6t_LOG; do
    [[ -z $(modprobe -b -n -v "$alias") ]] || {
      echo "Blacklisted $alias still resolves to a load operation" >&2; exit 1
    }
  done
fi
[[ $(lsmod | wc -l) -eq 1 ]] || { echo 'A module loaded during verification' >&2; exit 1; }
if (( builtout )); then
  echo 'Verified no loadable modules in running VM kernel or module tree; none loaded.'
else
  printf 'Verified %s installed module names blacklisted for alias autoload; none loaded.\n' "${#expected[@]}"
fi
