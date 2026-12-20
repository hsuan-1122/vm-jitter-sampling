#!/usr/bin/env bash
# Read-only hardware / system inspection for the VM jitter project.
# Makes no changes. Needs no sudo.
# Usage: scripts/check_hw.sh [output_file]   (default: results/hw_check_<timestamp>.txt)
set -u
cd "$(dirname "$0")/.."
OUT=${1:-results/hw_check_$(date +%Y%m%d_%H%M%S).txt}
mkdir -p "$(dirname "$OUT")"
C=/sys/devices/system/cpu

{
echo "### date: $(date -Is)"
echo "### kernel"; uname -a; cat /proc/cmdline
journalctl -k -b --no-pager 2>/dev/null | grep -m1 'Dynamic Preempt'
grep -E 'CONFIG_PREEMPT(_RT|_DYNAMIC)?[= ]|CONFIG_NO_HZ_FULL|CONFIG_RCU_NOCB_CPU=|CONFIG_HZ=|CONFIG_ARCH_SUPPORTS_RT|CONFIG_CPU_ISOLATION' /boot/config-"$(uname -r)"
echo "### lscpu"; lscpu
echo "### per-CPU topology"; lscpu -e=CPU,CORE,SOCKET,NODE,CACHE,MAXMHZ,MINMHZ,ONLINE
echo "### core types"
for f in /sys/devices/cpu_core/cpus /sys/devices/cpu_atom/cpus; do [ -e "$f" ] && echo "$f: $(cat "$f")"; done
for c in $(ls -d $C/cpu[0-9]* | sed 's/.*cpu//' | sort -n); do
  echo "cpu$c siblings=$(cat $C/cpu$c/topology/thread_siblings_list) cluster=$(cat $C/cpu$c/topology/cluster_cpus_list 2>/dev/null) maxkhz=$(cat $C/cpu$c/cpufreq/cpuinfo_max_freq 2>/dev/null)"
done
echo "### SMT: control=$(cat $C/smt/control) active=$(cat $C/smt/active)"
echo "### isolated=[$(cat $C/isolated)] nohz_full=[$(cat $C/nohz_full 2>/dev/null)]"
echo "### memory"; free -h; grep -i huge /proc/meminfo
echo "### KVM"; ls -l /dev/kvm; lsmod | grep -E '^kvm'
for p in nested ept enable_apicv; do echo "kvm_intel.$p=$(cat /sys/module/kvm_intel/parameters/$p 2>/dev/null)"; done
echo "### IOMMU"; ls /sys/class/iommu 2>/dev/null
echo "### cpufreq"
echo "driver=$(cat $C/cpu0/cpufreq/scaling_driver) governor=$(cat $C/cpu0/cpufreq/scaling_governor) epp=$(cat $C/cpu0/cpufreq/energy_performance_preference 2>/dev/null)"
echo "intel_pstate status=$(cat $C/intel_pstate/status 2>/dev/null) no_turbo=$(cat $C/intel_pstate/no_turbo 2>/dev/null)"
echo "### cpuidle driver=$(cat $C/cpuidle/current_driver)"
for s in $C/cpu0/cpuidle/state*; do echo "$(cat $s/name) latency=$(cat $s/latency)us disable=$(cat $s/disable)"; done
echo "### power services"; tuned-adm active 2>/dev/null
for s in tuned power-profiles-daemon irqbalance libvirtd virtqemud; do echo "$s: $(systemctl is-active $s 2>/dev/null)"; done
echo "### AC / battery"; for p in /sys/class/power_supply/*; do echo "$(basename $p): online=$(cat $p/online 2>/dev/null) status=$(cat $p/status 2>/dev/null)"; done
echo "### thermal"; for z in /sys/class/thermal/thermal_zone*; do echo "$(cat $z/type): $(( $(cat $z/temp) / 1000 ))C"; done
echo "### device IRQs with effective affinity"
for d in /proc/irq/[0-9]*; do
  n=$(basename $d); names=$(ls $d | grep -vE 'affinity|node|spurious|smp' | tr '\n' ' ')
  [ -n "$names" ] && echo "irq$n eff=$(cat $d/effective_affinity_list 2>/dev/null) $names"
done
echo "### IRQ default affinity=$(cat /proc/irq/default_smp_affinity)"
echo "### packages"; rpm -q qemu-kvm libvirt-daemon-kvm virt-install rt-tests stress-ng tuned numactl hwloc 2>&1
echo "### Secure Boot"; mokutil --sb-state 2>&1
echo "### disk"; df -h / /var/lib/libvirt 2>/dev/null
echo "### DMI"; cat /sys/class/dmi/id/sys_vendor /sys/class/dmi/id/product_name /sys/class/dmi/id/bios_version 2>/dev/null
} > "$OUT" 2>&1
echo "wrote $OUT"
