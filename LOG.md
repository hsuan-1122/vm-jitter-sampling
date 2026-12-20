# LOG

## 2026-12-07 — 任務 1：硬體檢查與核心分配規劃（唯讀，未修改系統）

### 執行的指令
- `scripts/check_hw.sh`（唯讀、不需 sudo），完整輸出在 `results/hw_check_20261207_initial.txt`
- `dnf list --available 'kernel-rt*'`：查有沒有 PREEMPT_RT kernel

### 檢查結果
| 項目 | 結果 |
|---|---|
| 機器 | ASUS Zenbook 14 UX3405MA（筆電），BIOS UX3405MA.308 |
| CPU | Intel Core Ultra 5 125H（Meteor Lake，混合架構），18 個邏輯 CPU |
| 虛擬化 | VT-x ✔、EPT ✔、APICv ✔、nested=Y，`/dev/kvm` 存在，kvm_intel 已載入；IOMMU（dmar0/1）已開 |
| NUMA | 只有 1 個 node（0-17），不需要考慮 NUMA 擺放 |
| P-core | 4 顆實體核心，有 HT，**sibling 配對是 {0,5} {1,2} {3,4} {6,7}**（不是常見的 n / n+4 編號） |
| E-core | 8 顆，無 HT，CPU 8-15，分成兩個 L2 cluster：8-11、12-15，最高 3.6 GHz |
| LP E-core | CPU 16-17，在 SoC tile 上，不共用 L3，最高 2.5 GHz |
| 記憶體 | 14 GiB，swap 8 GiB，hugepages 0 |
| Kernel | 6.19.14-108.fc42，`PREEMPT_DYNAMIC`（目前是 **lazy**），HZ=1000，NO_HZ_FULL=y，RCU_NOCB_CPU=y，CPU_ISOLATION=y → **Step 3 只需要加開機參數，不用換 kernel** |
| PREEMPT_RT | 沒有設 `CONFIG_PREEMPT_RT`；ARCH_SUPPORTS_RT=y。**Fedora 42 套件庫裡沒有 kernel-rt** |
| Secure Boot | **已開啟**：自己編的 RT kernel 需要簽章（MOK），或者關掉 Secure Boot |
| 開機參數 | `... ro text`，沒有 isolcpus / nohz_full；GRUB 用 BLS，可以用 `grubby` 修改 |
| cpufreq | intel_pstate active，governor powersave，EPP=power，turbo 開啟 |
| cpuidle | intel_idle：POLL / C1E(1us) / C6(140us) / C10(310us)，全部啟用 |
| 電源相關服務 | **tuned 執行中（profile：powersave）**、irqbalance 執行中、power-profiles-daemon 未執行 |
| 電源 | 有接 AC；開機以來每顆 CPU 的 TRM（thermal event）約 70 次 |
| 裝置 IRQ | xhci_hcd → CPU3、i915 → CPU5、i2c 觸控板 → CPU6（剛好落在規劃的 RT 核心上） |
| 尚未安裝 | qemu-kvm、libvirt、virt-install、rt-tests、stress-ng、numactl、hwloc |
| 磁碟 | / 剩 45 GB |

### 核心分配規劃（也寫在 `configs/cpu_layout.env`）
**從 Step 1 開始才綁核心；Step 0 的 VM 和 stress-ng 都不綁，讓 host 自由排程。**

| 用途（Step 1 起） | CPU | 理由 |
|---|---|---|
| Host 雜務（OS、KDE、IRQ） | 0,5（P-core #0）+ 16,17（LP-E） | CPU0 是開機 CPU，最好留給雜務；LP-E 速度慢，但跑背景工作夠用 |
| Guest vCPU0（guest 內的雜務） | 3 | 獨占一顆 P-core，sibling 4 留空 |
| Guest vCPU1（即時，跑 cyclictest／取樣程式） | 6 | 獨占一顆 P-core，sibling 7 留空 |
| QEMU emulator + iothread（Step 2） | 1,2 | 專用的非即時 P-core，讓 Step 2 的效果不會跟 stress 混在一起 |
| stress-ng noisy neighbor | 8-15（8 個 worker） | E-core；仍和 P-core 共用 L3 與記憶體頻寬（這是 pinning 後真正剩下的干擾） |
| Step 1 對照組 | stress 也放在 6 | 和即時 vCPU 同一顆核心 |
| isolcpus / nohz_full / rcu_nocbs（Step 3） | 3,4,6,7 | 連留空的 sibling 一起隔離，也排除 SMT 的干擾 |

Guest：2 vCPU、4 GiB RAM。

### 設計考量與風險
1. **SMT**：即時 vCPU 的 HT sibling 留空，不整台關掉 SMT，這樣只有 RT 核心改變，host 其他部分不受影響。
2. **混合架構**：vCPU 全部放在 P-core，頻率和 IPC 才一致；不能讓 vCPU 在 P/E 之間漂移（Step 0 預設會漂移，這本身就是基準 jitter 的一部分）。
3. **共用 L3／封裝功耗**：stress 放在 E-core 仍會透過 L3、記憶體頻寬和功耗/溫度上限影響 P-core，Step 6（固定頻率）會反映出這點。
4. **tuned / irqbalance**：tuned（powersave）和 irqbalance 都在執行，會覆蓋手動設定的頻率和 IRQ。每一步都要維持相同的 tuned 狀態；Step 3 要把 IRQ 移出 3,4,6,7（用 `irqaffinity=` 或 irqbalance 的 banned CPU）。
5. **筆電**：量測時接 AC、開蓋、散熱條件固定；關掉 Chrome 之類的程式。每次量測記錄溫度。
6. **Step 5（PREEMPT_RT）**：Fedora 42 沒有官方 kernel-rt，所以 Step 5 改用下面「調整後的決定」裡的做法。
7. Step 0 基準時 kernel preempt 模式是 `lazy`，Step 5a 之前保持不變，並記錄下來。

### 系統變更
無。

---

## 2026-12-07 — 依組員討論調整規劃（仍未修改系統）

### 調整後的決定
1. **Step 0 不綁核心**：VM 沒有 `<cputune>`，stress-ng 不用 taskset，由 host 自由排程。Step 1 才把 vCPU 綁到 P-core（3、6），stress 綁到 8–15。
2. **PREEMPT_RT**：host 不換 kernel、不關 Secure Boot；guest 改用 **Debian 13 (trixie)**，Step 5b 安裝套件庫的 `linux-image-rt-amd64`。
   - 已確認 Debian 13 套件庫有 `linux-image-rt-amd64`（版本 6.12.118-1，查 packages.debian.org）。
   - 已確認 host kernel 支援 `preempt=full`：config 有 `CONFIG_PREEMPT_DYNAMIC=y`、`CONFIG_HAVE_PREEMPT_DYNAMIC_CALL=y`、`CONFIG_PREEMPT_LAZY=y`，開機 log 顯示 `Dynamic Preempt: lazy`。PREEMPT_DYNAMIC 的 kernel 開機時接受 `preempt=none|voluntary|full|lazy`。
   - 所以 Step 5 拆成 **5a**（host 加 `preempt=full`）和 **5b**（再加 guest RT kernel）。
   - Guest 基準 kernel 用 Debian 的 `linux-image-amd64`（generic 映像檔，不用 genericcloud 的 cloud kernel），這樣 5b 只差在 RT 與否。
3. **量測條件**：
   - tuned：Step 0–5 固定用 `balanced`（目前是 powersave，Step 0 開始前要切換）；Step 6 改成固定頻率並關閉深層 C-state。
   - irqbalance：Step 0–2 開著；Step 3 起關掉，手動把 IRQ 親和性設到 host 核心（0,5,16,17）。
   - 每個設定量 **5 次、每次 60 秒**（2026-12-07 由 3 次改為 5 次）；量測腳本每次量測前後都要記錄 CPU 溫度（x86_pkg_temp、TCPU）。

### 各步驟條件總表（累加）
（2026-12-07 更新：Step 4a 拆成 4a-1／4a-2；新增 Step 3b-1／3b-2（只改 guest）；每一列都量 5 次 × 60 秒；stress 參數全程固定，見 `configs/cpu_layout.env` 的 `STRESS_ARGS`）

| Step | vCPU 綁核（host） | stress 位置 | emulator/iothread | host 開機參數 | irqbalance | guest 取樣程式位置 | guest 開機參數 | guest timer slack | SCHED_FIFO | host preempt | guest kernel | tuned / 頻率 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 不綁 | 不綁 | 不綁 | 不變 | 開 | 不綁 | 不變 | 50 µs | 無 | lazy | linux-image-amd64 | balanced |
| 1 | 3, 6 | 8–15（對照組：6） | 不綁 | 不變 | 開 | 不綁 | 不變 | 50 µs | 無 | lazy | 同上 | balanced |
| 2 | 同上 | 8–15 | 1, 2 | 不變 | 開 | 不綁 | 不變 | 50 µs | 無 | lazy | 同上 | balanced |
| 3 | 同上 | 8–15 | 1, 2 | isolcpus/nohz_full/rcu_nocbs=3,4,6,7 | **關**，IRQ → 0,5,16,17 | 不綁 | 不變 | 50 µs | 無 | lazy | 同上 | balanced |
| 3b-1 | 同上 | 同上 | 同上 | 同上 | 關 | **`taskset -c 1`（vCPU1）** | 不變 | 50 µs | 無 | lazy | 同上 | balanced |
| 3b-2 | 同上 | 同上 | 同上 | 同上 | 關 | vCPU1 | **nohz_full=1 isolcpus=domain,managed_irq,1 rcu_nocbs=1** | 50 µs | 無 | lazy | 同上 | balanced |
| 4a-1 | 同上 | 同上 | 同上 | 同上 | 關 | vCPU1 | 同 3b-2 | **1 ns**（包裝程式） | 無 | lazy | 同上 | balanced |
| 4a-2 | 同上 | 同上 | 同上 | 同上 | 關 | vCPU1 | 同 3b-2 | 1 ns | **guest 層** | lazy | 同上 | balanced |
| 4b | 同上 | 同上 | 同上 | 同上 | 關 | vCPU1 | 同 3b-2 | 1 ns | host vCPU thread + guest | lazy | 同上 | balanced |
| 5a | 同上 | 同上 | 同上 | + `preempt=full` | 關 | vCPU1 | 同 3b-2 | 1 ns | 同 4b | **full** | 同上 | balanced |
| 5b | 同上 | 同上 | 同上 | 同上 | 關 | vCPU1 | 同 3b-2 | 1 ns | 同 4b | full | **linux-image-rt-amd64** | balanced |
| 6 | 同上 | 同上 | 同上 | 同上 | 關 | vCPU1 | 同 3b-2 | 1 ns | 同 4b | full | rt | **固定頻率 + 關深層 C-state** |

備註：Step 6 時 tuned 要停用或改成自訂 profile，避免蓋掉手動設定的頻率，到時再確認。

### 第 2 項準備（腳本已寫好，尚未執行，等確認）
- `scripts/install_host.sh`：備份 /etc/group、/etc/gshadow → dnf 安裝 qemu-kvm libvirt virt-install rt-tests stress-ng numactl hwloc xorriso → 啟用 libvirt modular daemon socket → 把使用者加進 libvirt 群組 → 啟動 default 網路
- `scripts/create_guest.sh`：下載 Debian 13 generic qcow2 並用 SHA512SUMS 驗證 → 複製到 /var/lib/libvirt/images/rt-guest.qcow2、擴到 20G → cloud-init（使用者 rt、SSH key、rt-tests、關掉 apt 自動更新）→ virt-install（2 vCPU、4 GiB、host-passthrough、不綁核心）→ 存 Step 0 domain XML 到 configs/domain/
- `scripts/destroy_guest.sh`：還原 create_guest.sh

---

## 2026-12-07 — 第 2 項 A：host 安裝（已完成，由使用者在自己的終端機執行）

- 指令：`./scripts/install_host.sh 2>&1 | tee results/install_host_20261207.log`
- 備份：`/etc/group.bak-20261207`、`/etc/gshadow.bak-20261207`
- **dnf 交易編號 24**（共動到 596 個套件：`libvirt` 這個 meta 套件連帶裝了所有 driver，包含 vbox 等用不到的）；log 裡沒有錯誤
- libvirt 的 modular daemon socket 已啟用；default 網路已啟動並設為 autostart
- 重開機後確認：`id` 有 `libvirt` 群組；`virsh -c qemu:///system net-list` 可直接執行（不用 sudo）
- 還原：`sudo dnf history undo 24`；`sudo gpasswd -d momo libvirt`

## 2026-12-07 — 讀取 partB/，準備第 2 項 B（尚未執行）

- SSH 金鑰：`~/.ssh/id_ed25519.pub` 已存在（ED25519，SHA256:a1Rmao…aFY），不用建立
- `partB/` 有兩個 zip，是**兩套不同的工具**（解壓到 scratchpad 閱讀，沒有執行）：

| | `B_measurement_toolkit.zip` | `b-signal-lab.zip` |
|---|---|---|
| 取樣程式 | `sampler.c`（`cc -O2 ... -lm`） | `src/sample.c`（`make`，gcc `-Werror`） |
| 執行包裝 | `collect.py` | `capture.py` |
| CSV 欄位 | `target_time_ns,actual_time_ns,...` | `scheduled_ns,actual_ns,...` |
| 錯過期限時 | 全部補取樣（catch-up，保留所有預定時間點） | 跳過已錯過的時間點並記錄 skipped |
| 預設參數 | 1 kHz、37 Hz、30 s、每條件 5 次 | 1 kHz、100 Hz、60 s、每條件 5 次 |
| Python 套件 | numpy>=1.26,<3、matplotlib>=3.8,<4（硬體模式另需 pyftdi） | numpy>=1.24、matplotlib>=3.7 |

  兩套都需要：C compiler + libc 標頭、make、Python 3.10+、numpy、matplotlib。兩套都**不會**自己做 mlockall、綁核或 SCHED_FIFO（由 A 用 taskset/chrt 控制）。
- Debian 13 套件版本符合需求：python3 3.13.5、python3-numpy 2.2.4、python3-matplotlib 3.10.1、build-essential 12.12
- 修改：
  - `configs/guest/user-data.tmpl`：套件加上 `build-essential python3 python3-numpy python3-matplotlib unzip`（用 apt 套件，不用 pip/venv）
  - 新增 `scripts/push_partB.sh`：從 DHCP lease 找 guest IP → 等 SSH 和 cloud-init 完成 → 把 `partB/*.zip` 原封不動 scp 進 guest 的 `~/partB/` 再解壓 → 把 zip 的 sha256 記到 `results/`。SSH host key 存在獨立的 `~/.ssh/known_hosts.rt-guest`
  - `scripts/create_guest.sh`：最後一步呼叫 `scripts/push_partB.sh`
  - `scripts/destroy_guest.sh`：多刪除 `~/.ssh/known_hosts.rt-guest`
- 未裝：pyftdi（只有硬體 ADC 模式要用，之後做 USB passthrough 時再處理）

## 2026-12-07 — 量測次數、工具選擇、overrun 檢查

- **量測次數**：每個條件 5 次 × 60 秒，1 kHz（`configs/cpu_layout.env`：`RUNS_PER_STEP=5`、`RUN_SECONDS=60`）。上面條件總表的每一列都照這個量。
- **工具暫定用 `B_measurement_toolkit`**（補取樣政策）：第 n 筆的 `target_time_ns = nT`，時間誤差 τn = tn − nT 直接對應 jitter→SNR 理論。最終選哪套待和組員確認。
- **overrun 有沒有記錄？只有一部分：**
  - `sampler.c` 本身**不計算** overrun，metadata 也沒有這個欄位；它只記錄每一筆的醒來時間。
  - `analyze.py` 有 `wake_after_next_deadline_count` / `_fraction`：τn ≥ T（醒來時已經過了下一個預定時刻）的**樣本數**。
  - 這個數字算的是樣本，不是事件。補取樣政策下，一次 5 ms 的停頓會讓連續好幾筆（被延遲的那筆加上後面的補取樣）都 ≥ T，所以一次事件會被算成好幾筆。
  - **之後在分析時從時間戳記另外算**（不改 B 的程式，寫在 A 這邊的分析腳本）：
    - overrun 事件數：τn ≥ T 且 τn−1 < T 的次數
    - 每次事件錯過的期限數：⌊τn / T⌋ 的峰值
    - 最長連續補取樣長度
    - 寫入 `results/` 的 summary

## 2026-12-07 — 第 2 項 B：建立 guest（已完成）+ 10 秒短測試

### 建立 guest
- 使用者在自己的終端機執行 `./scripts/create_guest.sh 2>&1 | tee results/create_guest_20261207.log`
- 映像檔 SHA512 驗證成功；VM `rt-guest` 執行中，IP 192.168.122.178（DHCP）
- Step 0 domain XML：`configs/domain/rt-guest_step0.xml`
- Guest：Debian 13，kernel 6.12.118+deb13-amd64，2 vCPU，3.8 GiB 可用，clocksource=kvm-clock，Python 3.13.5，gcc 14.2，numpy 2.2.4，matplotlib 3.10.1，cyclictest 2.60；apt-daily 兩個 timer 已停用
- partB 已複製到 guest 的 `~/partB/`；zip 的 sha256：toolkit `9f477751…`、signal-lab `be8fcc8c…`

### 短測試（工具驗證，**不是 Step 0**）
- 條件：vCPU 不綁核、**沒有 stress**、host tuned 還是 powersave（還沒切 balanced）、irqbalance 開著
- 編譯：`cc -O2 -std=c11 -Wall -Wextra -Wpedantic sampler.c -lm -o sampler` → 沒有警告
- 單元測試：5/5 通過
- 指令：`collect.py --out runs/vm_smoke_10s --label vm_smoke_unpinned_nostress --rate 1000 --seconds 10 --tone 37`，然後 `analyze.py runs/vm_smoke_10s`
- host 溫度：量測前 45°C，量測後 46°C（x86_pkg_temp）
- 結果複製回 `results/vm_smoke_10s/`（metadata、samples.csv、analysis/summary.json、timing.png/svg、signal_fft.png/svg）

| 指標 | 值 |
|---|---|
| 樣本數 | 10000（實際取樣率 1000.003 Hz） |
| 平均延遲 | 85.5 µs |
| centered jitter RMS | 21.2 µs |
| p50 / p95 / p99 / 最大 | 82.9 / 106.2 / 177.0 / 490.9 µs |
| 最小延遲 | 41.6 µs |
| 相鄰間隔誤差 RMS | 29.2 µs |
| 醒來超過下一期限（τ ≥ T）的樣本 | 0 |
| sine-fit SNR / SNDR | 45.97 / 45.96 dB |
| 理論預測 −20·log10(2π·f·σ) | 46.16 dB（和實測差 0.19 dB） |

### 發現：timer slack
- guest 一般行程的 `timerslack_ns = 50000`（50 µs），SCHED_FIFO 時是 0。
- 一般行程的 `clock_nanosleep` 最多可能晚 50 µs 才醒來，這解釋了延遲最小值 41.6 µs 和平均 85 µs 的一大部分。
- 影響：Step 4a（guest SCHED_FIFO）會**同時**改變排程類別和 timer slack，兩個效果會混在一起。需要決定怎麼處理（見回報）。

## 2026-12-07 — timer slack 決定、頻譜小峰追蹤、tuned 切換、Step 0 腳本

### 決定
- timer slack：Step 4a 拆成 **4a-1**（只把 guest 的 timer slack 設成 1 ns，用包裝程式）和 **4a-2**（再加上 guest SCHED_FIFO）。Step 0–3 維持預設 50 µs。（上面總表已更新。）
- 213、287、463 Hz 的頻譜小峰每一步都要記錄頻率和大小，用來推測干擾來源。

### 頻譜小峰的初步分析
- 用 `scripts/a_metrics.py` 分析 vm_smoke_10s：213.0 Hz −61.5 dB、287.0 Hz −60.8 dB、463.0 Hz −62.4 dB，雜訊底中位數 −81.3 dB（三個都高出雜訊底約 19–21 dB）
- 規律：**213 = 250 − 37，287 = 250 + 37，463 = 500 − 37（500 + 37 = 537 也會折回 463）**，也就是 37 Hz 訊號在 250 Hz 及其倍頻上的調變旁帶，表示時間誤差裡有 **250 Hz 的週期成分**
- guest kernel `CONFIG_HZ=250`（host 是 1000，以 1 kHz 取樣時會折回 0 Hz，看不到）→ **假設：來源是 guest 自己的 250 Hz scheduler tick**
- 預測：host 層的優化（Step 1–3）應該消不掉它；如果它是 tick 造成的，Step 5b 換 RT kernel 也不一定會消失（Debian RT kernel 的 HZ 之後再確認）。也可以考慮加一個 guest 的 `nohz_full` 測試來驗證（不在原本的步驟裡，之後再討論）

### 新增腳本
- `scripts/a_metrics.py`（在 guest 裡執行，因為 host 沒有 numpy）：
  - overrun 事件數、每次事件錯過的期限數、最長補取樣長度、延遲超過半個週期的樣本數
  - 追蹤 213/287/463 Hz 小峰（±3 Hz 內的最大 bin，dB re 最大 bin），並列出其他高出雜訊底 15 dB 以上的峰（排除 37 Hz 和它的 2–5 倍頻 ±2 Hz）
  - 頻譜算法和組員的 analyze.py 相同
- `scripts/measure_step.sh STEP_ID LABEL [STRESS_CPUS]`：
  - 量測前檢查：VM 在執行、tuned 是 balanced、有接 AC、沒有其他 stress-ng
  - 記錄 host 和 guest 的設定：host 開機參數、tuned/irqbalance、isolcpus、cpufreq/cpuidle、vcpupin/emulatorpin、QEMU 各 thread 的排程類別和 affinity、domain XML；guest 的 kernel、cmdline、timer slack、clocksource、sampler 的 sha256
  - stress-ng：`--cpu 8 --cpu-method all`，Step 0 不綁核；先暖機 30 秒，然後量 5 次 × 60 秒
  - 量測時每秒記錄 vCPU thread 在哪顆 CPU 上（`vcpu_placement.csv`）
  - **每次量測前後記錄溫度**到 `temps.csv`：x86_pkg_temp、TCPU、acpitz、P-core／E-core 平均頻率、package throttle 次數
  - 停掉 stress 後才在 guest 裡跑 analyze.py、a_metrics.py、compare.py，結果複製回 `results/<step>/<label>/`，並輸出 `summary.csv`
  - 這支腳本不改任何系統設定

### tuned 切換（使用者在另一個終端機執行）
- 發現：**tuned-ppd 在執行**（KDE 的電源模式透過它控制，有開電池偵測）。只用 `tuned-adm profile` 切換可能會被它切回去，所以改用它的 D-Bus 介面切換：
  ```
  sudo cp -a /etc/tuned/{active_profile,profile_mode,ppd_base_profile} → *.bak-20261207
  busctl set-property org.freedesktop.UPower.PowerProfiles /org/freedesktop/UPower/PowerProfiles org.freedesktop.UPower.PowerProfiles ActiveProfile s balanced
  ```
- 還原：同一行 `busctl` 改成 `power-saver`
- 注意：用電池時 tuned-ppd 會換成 balanced-battery，所以量測全程要接 AC（腳本會檢查）

## 2026-12-07 — stress 參數、Step 3b、RT kernel 的 CONFIG_HZ

### stress-ng 參數（從 Step 0 起每一步都相同）
```
stress-ng --cpu 6 --cpu-method matrixprod --vm 2 --vm-bytes 512M --vm-method write64 --vm-keep --metrics-brief --timeout <自動>
```
- 6 個 CPU worker：`matrixprod` 是固定的運算方法（不用 `all`，因為 `all` 會輪流換方法，負載不穩定），working set 在 L2 內 → CPU 競爭
- 2 個記憶體 worker：各 512 MiB（遠大於 18 MiB L3），64-bit 連續寫入（`write64`），`--vm-keep` 不反覆 mmap/munmap → 持續把 L3 擠掉並佔用 DRAM 頻寬。Step 1 綁核後這部分干擾仍然存在
- 共 8 個 worker，Step 1 起剛好對應 8 顆 E-core（8–15）
- 總共用 1 GiB 記憶體（host 可用約 8 GiB，VM 4 GiB）
- 在 host 試跑 3 秒：cpu 6、vm 2 都 passed，failed 0
- 寫在 `configs/cpu_layout.env` 的 `STRESS_ARGS`，`measure_step.sh` 直接讀這個變數

### Step 3b：只改 guest，驗證 250 Hz 小峰是不是 guest tick
- guest 的 generic kernel：`CONFIG_NO_HZ_FULL=y`、`CONFIG_RCU_NOCB_CPU=y`、`CONFIG_CPU_ISOLATION=y`、HZ=250、PREEMPT_DYNAMIC（voluntary）→ 不用換 kernel，只要加開機參數
- **拆成兩小步**：guest 加了 `isolcpus=1` 之後，取樣程式一定要用 `taskset -c 1` 指定到 vCPU1，否則 guest 的排程器根本不會把它放到 CPU1。為了不讓「取樣程式固定在 vCPU1」和「拿掉 tick」兩件事混在一起：
  - **3b-1**：只在 guest 用 `taskset -c 1` 把取樣程式固定在 vCPU1（對應 host CPU 6）
  - **3b-2**：再加 guest 開機參數 `nohz_full=1 isolcpus=domain,managed_irq,1 rcu_nocbs=1`
  - 判斷：如果 213/287/463 Hz 的小峰在 3b-2 消失或大幅下降、3b-1 沒有，就支持「來源是 guest tick」
- guest 開機參數的修改方式（到 Step 3b 時再執行，先說明、等同意）：在 guest 裡備份 `/etc/default/grub` 和 `/etc/default/grub.d/10_cloud.cfg`，把參數加到 `GRUB_CMDLINE_LINUX_DEFAULT`，再執行 `update-grub` 並重開 guest。還原方式是放回備份檔，再執行 `update-grub`
- 3b-2 之後的步驟都保留 guest 的隔離設定和 taskset

### Debian RT kernel 的 CONFIG_HZ
- 在 guest 裡用 `apt-get download linux-image-6.12.118+deb13-rt-amd64`（只下載，沒有安裝）並取出 config；檢查完已刪除 .deb，config 留在 guest 的 `~/a_tools/config-6.12.118+deb13-rt-amd64`
- 結果：`CONFIG_PREEMPT_RT=y`、**`CONFIG_HZ=250`**、`CONFIG_NO_HZ_FULL=y`、`CONFIG_RCU_NOCB_CPU=y`
- 評估：RT kernel 的 tick **頻率一樣是 250 Hz**，所以 5b 本身不會讓 250 Hz 系列的小峰消失。RT 主要改變的是 tick 之後的處理（softirq 改成在 thread 裡執行、可以被搶佔），所以頂多改變小峰的大小，不會改變頻率。因為 3b-2 已經在 vCPU1 上拿掉 tick，5b 時這些小峰應該已經不在了；如果 3b-2 之後小峰又出現，就代表 nohz_full 在 RT kernel 下沒有生效（例如 vCPU1 上有其他工作），需要另外檢查

## 2026-12-07 — tuned 已切換，measure_step.sh 試跑

- 使用者切換完成：`tuned-adm active` = balanced，`/etc/tuned/ppd_base_profile` = balanced；governor=powersave（intel_pstate active），EPP=balance_performance（原本 powersave profile 下是 power）
- 試跑：`RUNS=1 SECONDS_PER_RUN=5 WARMUP_S=3 ./scripts/measure_step.sh dryrun dryrun_step0`
  - 輸出都有產生：env/（host.txt、guest.txt、domain.xml、stress_cmd.txt）、temps.csv、vcpu_placement.csv、stress-ng.log、runs/（analysis/summary.json、a_metrics.json、timing/signal_fft 圖、comparison）、summary.csv；log 沒有錯誤
  - stress-ng：cpu 6 + vm 2 都 passed
  - 溫度：stress 前 51°C → 量測後 71°C（10 秒內上升 20°C）；package throttle 次數沒有增加（65）
  - vCPU 位置（Step 0 不綁核）：兩個 vCPU thread 大多在 E-core（8、10–13）之間移動，偶爾到 P-core 6
  - 5 秒結果（只是試跑）：jitter RMS 11.7 µs、p99 143 µs、SNR 51.5 dB（預測 51.3）、213/287/463 Hz 小峰 −78/−80/−76 dB
- 試跑結果已刪除（host 的 results/dryrun 和 guest 的 runs/dryrun）

## 2026-12-07 — Step 0 基準量測（完成）

- 指令：`./scripts/measure_step.sh step0 step0_baseline`（vCPU、emulator、stress 都不綁核；tuned balanced；irqbalance 開；guest timer slack 50 µs）
- 時間：17:42–17:47；結果在 `results/step0/step0_baseline/`（summary.csv、temps.csv、vcpu_placement.csv、env/、runs/）
- 量測前：Chrome 視窗已關，但還有 13 個背景程序（量測前約 0.5% CPU）；系統 99.4% 閒置
- stress-ng：cpu 6 + vm 2 都 passed，failed 0

### 結果（5 次 × 60 秒）
| 指標 | 中位數 | 平均 ± 標準差 | 範圍 |
|---|---|---|---|
| 平均延遲 (µs) | 73.6 | 72.5 ± 1.9 | 70.0 – 74.1 |
| jitter RMS (µs) | 20.9 | 22.0 ± 7.0 | 12.0 – 30.9 |
| p99 (µs) | 100.5 | 98.8 ± 3.6 | 92.8 – 101.8 |
| 最大 (µs) | 3237 | 2877 ± 774 | 1545 – 3419 |
| SNR (dB) | 47.3 | 46.9 ± 3.3 | 43.0 – 51.6 |
| 理論預測 SNR (dB) | 46.3 | 46.2 ± 3.1 | 42.9 – 51.1 |
| overrun 事件（每分鐘） | 4 | 3.4 ± 1.5 | 1 – 5 |
| 213 Hz 小峰 (dB) | −72.4 | −73.5 ± 3.5 | −78.7 – −70.1 |
| 287 Hz 小峰 (dB) | −73.5 | −74.0 ± 3.4 | −79.3 – −71.2 |
| 463 Hz 小峰 (dB) | −73.1 | −72.7 ± 2.0 | −75.3 – −70.7 |
| 雜訊底中位數 (dB) | −93.9 | −93.3 ± 3.9 | −98.2 – −87.7 |

- **jitter 和 SNR 由少數長停頓主導**：每分鐘有 1–5 次 1.0–3.4 ms 的停頓（最多錯過 3 個取樣時間點，補取樣最多連續 3 筆）。扣掉 overrun 樣本後，5 次的 jitter RMS 都在 8.7–10.9 µs，p99.9 是 166–180 µs。各次之間 SNR 差到 8.5 dB，主要是因為停頓的次數和長度不同
  - 推測（未驗證）：停頓長度上限約 3 ms，和 host EEVDF 預設的 base slice（0.75 ms ×（1 + log2(8)）= 3 ms）吻合，可能是 vCPU 和 stress worker 搶同一顆 CPU 時，要等對方用完一個 slice
- **vCPU 位置**：每秒取樣 307 次，CPU 0/KVM 有 84% 的時間在 E-core（P 50、E 257），CPU 1/KVM 有 75% 在 E-core（P 78、E 229），沒有跑到 LP-E
- **溫度**：stress 前 49°C，暖機 30 秒後 74°C，量測期間維持在 67–71°C；package throttle 次數 67，量測期間沒有增加；P-core 平均頻率 1.3–2.2 GHz，E-core 約 1.8–2.0 GHz
- **頻譜小峰**：5 次都有，比雜訊底高約 15–25 dB；r01 和 r04 另外有 34/40 Hz（37 ± 3 Hz）的旁帶，r01 還有 1、17、26、97、100 Hz 的小峰，先記錄下來

## 2026-12-07 — Step 1 規劃

- **對照組改為 stress 綁在 3,6**（選項 a）：Step 3b 之前 guest 的取樣程式沒有綁核，可能跑在 vCPU0（host CPU 3）或 vCPU1（host CPU 6），所以兩顆都要放 stress，對照組才一定會干擾到它。`configs/cpu_layout.env` 的 `STRESS_COLOC_CPUS` 改成 `3,6`
- **注意：Step 1 同時改變了兩件事**
  1. vCPU 和 stress 分開
  2. vCPU 從 E-core 移到 P-core（Step 0 的 vCPU 約 80% 時間在 E-core：CPU 0/KVM 84%、CPU 1/KVM 75%）
- **用對照組拆開這兩個效果**：
  - Step 0 → 對照組（vCPU 綁在 P-core 3,6，stress 也在 3,6）＝ **移到 P-core、但仍和 stress 共用**的效果
  - 對照組 → Step 1（vCPU 在 3,6，stress 在 8–15）＝ **在 P-core 上和 stress 分開**的效果
- 對照組的 stress 有 8 個 worker 擠在 2 顆 CPU 上（Step 0 是分散在 18 顆上），這是刻意做的最壞情況，解讀時要記得

## 2026-12-07 — Step 1 量測（完成）

### 執行
- 綁核：`virsh vcpupin rt-guest 0 3 --live --config`、`virsh vcpupin rt-guest 1 6 --live --config`（綁核前的 XML：`configs/domain/rt-guest_before_step1.xml`；綁核後：`configs/domain/rt-guest_step1.xml`）
- 量測：每組開始前先降溫到 52°C 以下
  - 主要量測：`./scripts/measure_step.sh step1 step1_vcpupin 8-15`（17:52–17:58，起始 47°C）
  - 對照組：`./scripts/measure_step.sh step1 step1_coloc 3,6`（17:58–18:04，起始 52°C）
- 兩組的 stress-ng 都 passed；vCPU 每秒取樣 323／319 次，全部都在 CPU 3／6

### 腳本 bug（已修正）
- `measure_step.sh` 把 guest 的整個 `runs/step1/` 複製回來，所以 `step1_coloc/runs/` 裡也混進了 step1_vcpupin 的 5 次資料，對照組的 `summary.csv` 變成 10 列。第一次算出的對照組統計是錯的（已作廢）
- 確認：混進來的 5 個 samples.csv 和 `step1_vcpupin/runs/` 裡的完全相同（cmp）；原始資料沒有受影響；guest 端的 compare.py 有用正確的 label 篩選，也沒受影響
- 修正：
  - 只複製 `${LABEL}_*`
  - summary 改成獨立的 `scripts/summarize_label.py`，只讀 `${LABEL}_r0*`
  - 刪除對照組資料夾裡重複的 5 次資料，重新產生 summary（錯的版本保留為 `summary.csv.contaminated-bak`）
- Step 0 只有一個 label，不受影響

### 結果（中位數 [範圍]，各 5 次 × 60 秒）
| 指標 | Step 0（不綁） | 對照組（vCPU 3,6；stress 3,6） | Step 1（vCPU 3,6；stress 8–15） |
|---|---|---|---|
| 平均延遲 (µs) | 73.6 [70.0, 74.1] | 55.0 [54.1, 66.1] | 58.2 [57.6, 61.1] |
| jitter RMS (µs) | 20.9 [12.0, 30.9] | 35.7 [24.9, 130.4] | 28.4 [24.3, 50.1] |
| p99 (µs) | 100.5 [92.8, 101.8] | 62.8 [57.0, 162.2] | 68.5 [65.5, 81.2] |
| 最大 (µs) | 3237 [1545, 3419] | 2342 [2032, 3907] | 3060 [2643, 3210] |
| SNR (dB) | 47.3 [43.0, 51.6] | 42.7 [30.3, 44.1] | 42.6 [38.3, 44.5] |
| 理論預測 SNR (dB) | 46.3 | 41.6 | 43.6 |
| overrun 事件（每分鐘） | 4 [1, 5] | 17 [8, 198] | 8 [6, 45] |
| 213 Hz (dB) | −72.4 | −75.0 | −74.6 |
| 287 Hz (dB) | −73.5 | −76.8 | −75.3 |
| 463 Hz (dB) | −73.1 | −81.1 | −77.8 |
| 雜訊底 (dB) | −93.9 | −89.3 | −87.4 |
| 溫度（量測期間） | 67–71°C | 77–93°C | 74–77°C |
| package throttle 次數 | 67 → 67 | 75 → 75 | 70 → 74（**量測期間增加 4 次**） |

### 解讀
- **典型延遲變好了，尾端和 SNR 變差了**：
  - Step 0 → 對照組（移到 P-core、仍和 stress 共用）：平均延遲 −19 µs、p99 −38 µs，但 overrun 從 4 變成 17、SNR −4.6 dB
  - 對照組 → Step 1（在 P-core 上和 stress 分開）：overrun 從 17 降到 8、SNR 幾乎沒變（−0.1 dB）、jitter RMS 降低
  - 整體 **Step 1 比 Step 0 差**：SNR −4.7 dB，overrun 加倍
- SNR 主要由 1–3 ms 的停頓決定（見 Step 0），所以只要停頓變多，典型延遲的改善就被蓋過了
- **Step 0 推測「3 ms 停頓來自和 stress 共用 CPU」不成立**：和 stress 分開後還是有 1–3 ms 的停頓，而且更多
- 新推測（未驗證）：綁核後 vCPU 只能待在 CPU 3／6，但這兩顆還沒隔離。桌面程式（Wayland、D-Bus、Chrome 背景、mysqld 等）的 thread 和裝置中斷（Wi-Fi、Thunderbolt、觸控板 i2c、NVMe vmd、RTC 都在 CPU 3／6）仍然會跑在上面。Step 0 時 vCPU 可以移到其他閒置核心，綁核後只能等
  - 證據：vCPU thread 的 schedstat 顯示 VM 開機以來在 run queue 累積等待約 2.2 秒（每個 vCPU）
  - QEMU 的 main loop（5246）最後一次是在 CPU 3、call_rcu（5255）在 CPU 6，表示 **emulator thread 也跑在 vCPU 的核心上** → Step 2 可以處理
  - overrun 事件的發生時間不規律（不是固定週期），r01 在第 32 秒附近有一串密集的事件
- 干擾因素：Step 1 主要量測的溫度比 Step 0 高約 6°C，而且量測期間觸發了 4 次 package throttle；對照組溫度高達 93°C
- 頻譜小峰：三組都還在，頻率沒變，大小在 −72 到 −81 dB（符合「不是 host 造成」的假設，但 host 優化還沒做完）

### 腳本新增紀錄（只讀，不改變量測條件）
- `measure_step.sh` 每次量測前後記錄到 `vcpu_sched.csv`：
  - vCPU thread 的 run_ns／wait_ns／timeslices（/proc/…/schedstat）、非自願切換次數
  - CPU 3／6 的裝置中斷總數、LOC（local timer）、TIMER softirq
- 從 Step 2 起每次量測都會有這些資料；Step 0／1 沒有
- 其他：`kvm-nx-lpage-re` thread 的 affinity 是 6，但 `kvm.nx_huge_pages=N`，所以它不會動作
- 目前 VM **沒有設定 iothread**（`virsh iothreadinfo`：No IOThreads），磁碟 I/O 在 QEMU main loop 裡處理；vhost-net thread（vhost-5246）和其他 emulator thread 都是 0–17 不綁

## 2026-12-07 — 量測程序更新，準備第二輪 Step 0／Step 1

### 新增
- `scripts/monitor_host.py`：每秒記錄 CPU 3、6 的**每一條中斷**（編號 IRQ 和 LOC/RES/CAL/TLB 等）、softirq、過熱降頻次數（package：cpu0；core：cpu3、cpu6）、每個 vCPU thread 的 run/wait/timeslices 和所在 CPU → `monitor.jsonl`（每秒約 4 KB）
- `measure_step.sh`：
  - 量測期間在 **CPU 16,17（LP-E）** 上跑 monitor_host.py；vCPU 位置取樣也改到 16,17（第一輪的位置取樣沒有綁核）
  - 每次量測前記錄 host 時間和 guest−host 時鐘差 → `run_times.csv`（試跑時是 +29.5 ms）
  - 量測結束後執行 `scripts/correlate_overruns.py`
  - 複製時只抓 `${LABEL}_r0*` 和 `${LABEL}_comparison`（避免 `step0_baseline_*` 也抓到 `step0_baseline_round2_*`）
- `scripts/correlate_overruns.py`：從 samples.csv 重新找出**所有** overrun 事件，換算成 host 時間（guest created_utc − 時鐘差 + 0.1 s + index × T，誤差約 ±0.2 s），對到每秒紀錄：
  - `overrun_events.csv`：每個事件那一秒的 vCPU 等待時間、所在 CPU、降頻次數、最多的 8 種中斷／softirq
  - `overrun_correlation.csv`：每個計數器在「有事件的秒」和「正常秒」的平均值，以及有事件的秒中超過正常秒 95 百分位的比例（隨機的話約 0.05）
- `scripts/aggregate_summary.py`：
  - `results/summary_by_condition.csv`：每個條件每個指標的中位數／最小／最大
  - `results/runs_long.csv`：每次量測 × 每個指標一列，給箱形圖用
- 試跑（1 × 5 秒，`dryrun2`）：所有輸出都有產生；用暫時降低門檻的副本測過事件對應的路徑；試跑結果已刪除

### 第二輪計畫（`scripts/rerun_round2.sh`）
1. 還原綁核（vCPU 0、1 → 0-17，live + config）→ 降溫到 ≤ 52°C → `measure_step.sh step0 step0_baseline_round2`
2. 綁回 Step 1（0→3、1→6）→ 降溫 → `measure_step.sh step1 step1_vcpupin_round2 8-15`
3. 對照組不重量；第一輪的結果全部保留（`step0_baseline`、`step1_vcpupin`、`step1_coloc`）
- 18:10 第一次執行 `rerun_round2.sh` 失敗：還原綁核後，cooldown 函式裡 `t=$(for ...)` 的回傳值非 0，在 `set -e` 下讓腳本直接結束，沒有做任何量測（log：`results/rerun_round2_console_failed1.log`）。修正：在指令替換最後加 `; true`。VM 當時停在已還原綁核（0-17）的狀態
- 18:11 修正後重新執行

## 2026-12-07 — 第二輪 Step 0／Step 1 結果（完成）

- `rerun_round2.sh`（18:11–18:23）：還原綁核 → step0_baseline_round2 → 綁回 0→3、1→6 → step1_vcpupin_round2；兩組 stress-ng 都 passed，沒有錯誤
- 降溫：兩組都在降到 ≤ 52°C 後才開始，但 stress 開始前的溫度是 54／58°C（preflight 和設定紀錄的那段時間又升溫了）
- Step 1 第二輪量測期間 package throttle 從 78 增加到 83（第一輪是 70 → 74）；Step 0 第二輪沒有增加（77）

### 兩輪比較（中位數 [最小, 最大]）
| 條件 | SNR (dB) | jitter RMS (µs) | p99 (µs) | overrun 事件／分鐘 | 213 Hz (dB) |
|---|---|---|---|---|---|
| Step 0 第一輪 | 47.3 [43.0, 51.5] | 20.9 [12.0, 30.9] | 100.5 [92.8, 101.8] | 4 [1, 5] | −72.4 |
| Step 0 第二輪 | 44.6 [42.1, 52.6] | 23.7 [16.1, 34.2] | 98.0 [95.8, 111.7] | 9 [1, 11] | −74.8 |
| Step 1 第一輪 | 42.6 [38.3, 44.5] | 28.4 [24.3, 50.1] | 68.5 [65.5, 81.2] | 8 [6, 45] | −74.6 |
| Step 1 第二輪 | 42.6 [38.5, 45.3] | 31.4 [30.1, 42.8] | 72.1 [65.9, 86.6] | 13 [8, 24] | −74.7 |
| 對照組（只有第一輪） | 42.7 [30.3, 44.1] | 35.7 [24.9, 130.4] | 62.8 [57.0, 162.2] | 17 [8, 198] | −75.0 |

- **結論可以重現**：
  - Step 1 的 p99 兩輪都比 Step 0 好約 30 µs
  - Step 1 的 SNR 兩輪都比 Step 0 低（第一輪 −4.7 dB，第二輪 −2.0 dB）
  - Step 1 的 overrun 兩輪都比 Step 0 多
- 第二輪 Step 0 的 overrun 比第一輪多（9 vs 4），SNR 範圍和第一輪重疊很大。合計 10 次的中位數可以當作 Step 0 的基準
- 全部條件的表格：`results/summary_by_condition.csv`；箱形圖資料：`results/runs_long.csv`

### overrun 對照分析（`overrun_events.csv`、`overrun_correlation.csv`）
- **Step 1（第二輪）**：共 77 個事件，分布在 42 秒內；正常秒 214 秒
  - **69 個（90%）事件發生的那一秒，有 vCPU 在 host run queue 等待超過停頓長度的一半**（`vcpuN_wait_ms ≥ 0.5 × 停頓長度`）
  - 有事件的秒，vCPU0 平均等待 3.85 ms，正常秒是 0.10 ms（40 倍）；有 50% 的事件秒超過正常秒的 95 百分位（隨機的話是 5%）
  - vCPU1：0.76 vs 0.07 ms（10 倍），33%
  - CAL／TLB IPI（function call、TLB shootdown）在 CPU 3／6 上，事件秒是正常秒的 18–36 倍，但只有 14–17% 的事件秒超過 p95 → 次要線索
  - 裝置中斷（Wi-Fi、Thunderbolt、i2c、vmd、rtc）沒有出現在相關排名前面 → 不是主要原因
  - 過熱降頻：77 個事件只有 1 個同時發生 → 不是原因
- **Step 0（第二輪）**：32 個事件、26 秒；18 個（56%）可以用同一秒的 vCPU 等待解釋。Step 0 的 vCPU 會在不同核心之間移動（事件秒裡出現在 0、2、10、12、13、16 等），而 CPU 3／6 的中斷紀錄對它沒有意義，所以解釋力比較低
- **結論**：Step 1 的長停頓幾乎都是 **vCPU thread 在 host 上被其他工作搶走 CPU**。但這份資料還看不出是誰搶的（QEMU emulator thread、桌面程式、kworker 都有可能）
- 限制：每秒資料只能說明「同一秒內同時發生」，時間對應誤差約 ±0.2 秒

## 2026-12-07 — Step 2：emulatorpin 已套用（還沒量測）

- 備份：`configs/domain/rt-guest_before_step2.xml`
- `virsh emulatorpin rt-guest 1,2 --live --config` → `configs/domain/rt-guest_step2.xml`（`<emulatorpin cpuset='1-2'/>`）
- 確認每個 thread 的 affinity：
  - qemu main（5246）、call_rcu（5255）、**vhost-5246（網路）**、IO mon_iothread、4 個 I/O worker → 都是 1,2
  - CPU 0/KVM → 3、CPU 1/KVM → 6
  - kvm-nx-lpage-re → 6（`nx_huge_pages=N`，不會動作）
- 還原：`virsh emulatorpin rt-guest 0-17 --live --config`

## 2026-12-07 — Step 0 基準決定；逐 thread 紀錄；host 重開機

- **Step 0 基準 = 兩輪合計 10 次的中位數**（step0_baseline + step0_baseline_round2）
- **逐 thread 紀錄從 Step 2 開始才有，Step 0、1 沒有**
  - `monitor_host.py` 新增 `thr_run`：每秒掃描 `/proc/*/task/*`，記錄「這一秒結束時位在 CPU 3／6」的每個 host thread 在這一秒內的執行時間（ms）
  - 只讀 /proc、跑在 CPU 16,17；開銷約每秒 85 ms CPU（在 LP-E 上）
  - 近似：一秒內如果 thread 從 CPU 3 移到別顆，會被算在這一秒結束時所在的 CPU
- `correlate_overruns.py` 新增：
  - `overrun_events.csv` 每個事件多兩欄：`top_threads_cpu3`、`top_threads_cpu6`（那一秒在該 CPU 上跑最久的前 3 個 thread，不含 vCPU）
  - `overrun_threads.csv`：每個 CPU、每個 thread 名稱，在 overrun 秒和正常秒的平均執行時間（ms/秒）、比值，以及出現的比例
- 修正：
  1. 最後一次量測的結束時間會超過 monitor 的最後一筆紀錄，導致那次量測的正常秒沒被計入。現在分析時會把結束時間截到最後一筆，量測結束後 monitor 也會多跑 2 秒
     - 第二輪重新分析：Step 0 正常秒 225 → 278、Step 1 214 → 260；結論不變（vCPU0 等待 hit rate 0.35／0.50，vCPU1 0.27 → 0.27／0.33 → 0.38）
  2. 降溫改在 `measure_step.sh` 裡、stress 啟動前一刻檢查（之前在腳本外降溫，等 stress 真的開始時已經回升到 54–58°C）
  3. QEMU pid 原本用 `pgrep -f "guest=rt-guest" | head -1` 找，會抓到命令字串裡剛好包含 guest=rt-guest 的其他程序（例如我下的 bash 指令）；改成 `pgrep -u qemu -f "qemu-system.*guest=$GUEST_NAME"`。之前的量測有確認過抓到的是 QEMU（env/host.txt 列出 QEMU thread、monitor 有 vCPU 資料），不受影響
- **host 在 18:29 重開機**（使用者手動重開）：VM 變成關機狀態；vCPU 綁核和 emulatorpin 是 `--config` 永久設定，重開後還在；tuned 仍是 balanced。18:34 用 `virsh start rt-guest` 啟動 VM，確認：
  - guest 的 apt timer 仍停用，timer slack 50 µs
  - QEMU thread：emulator、vhost、worker 都在 1,2；vCPU 在 3／6
  - 重開機後 Chrome 又自動啟動（14 個程序），開機時約 11% CPU，之後降到閒置
- 試跑（dryrun3：5 秒；dryrun4：20 秒），用來測逐 thread 分析，已刪除
- **新發現：Claude Code 本身是 CPU 3／6 上的干擾來源之一**
  - 20 秒試跑中，overrun 秒裡 CPU 3 上的 `JITWorker` 平均 40.6 ms/秒（正常秒 0.6），CPU 6 上的 `claude` 12.4 ms/秒（正常秒 0）
  - 兩者都是 Claude Code 程序（`claude --continue`，pid 3912）的 thread
  - Step 0／1 量測時 Claude Code 也在跑，所以這個干擾在每一步都存在，條件一致；Step 3 的 isolcpus 會把它移出 3／6
  - 試跑只有 7 個 overrun 秒，Step 2 的正式量測會提供足夠資料

## 2026-12-07 — Step 2 量測（emulatorpin 1,2）

- 指令：`./scripts/measure_step.sh step2 step2_emulatorpin 8-15`（18:37–18:43，起始溫度 51°C）；stress passed；沒有錯誤
- 量測時的 QEMU thread：emulator、vhost、IO mon_iothread、worker 都在 1,2；vCPU 在 3／6（env/host.txt）
- 溫度 73–77°C；package throttle 從 9 增加到 14（重開機後計數歸零；量測期間增加 5 次）
- 這是 host 重開機後第一個條件：Chrome 自動啟動（背景 14 個程序）

### 結果（中位數 [最小, 最大]）
| 組別 | SNR (dB) | jitter RMS (µs) | p99 (µs) | 最大 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|
| Step 0（兩輪 10 次） | 46.0 [42.1, 52.6] | 22.3 [12.0, 34.2] | 98.7 [92.8, 111.7] | 2851 [1545, 3419] | 4 [1, 11] | −74.2 / −74.7 / −73.2 |
| Step 1（兩輪 10 次） | 42.6 [38.3, 45.3] | 31.0 [24.3, 50.1] | 69.4 [65.5, 86.6] | 3121 [2610, 3952] | 9 [6, 45] | −74.6 / −75.5 / −77.0 |
| 對照組（5 次） | 42.7 [30.3, 44.1] | 35.7 [24.9, 130.4] | 62.8 [57.0, 162.2] | 2342 [2032, 3907] | 17 [8, 198] | −75.0 / −76.8 / −81.1 |
| Step 2（5 次） | 41.4 [37.8, 58.2] | 38.9 [5.1, 60.2] | 66.2 [64.6, 94.9] | 3183 [733, 4282] | 6 [0, 44] | −73.9 / −75.4 / −78.5 |

- 各次量測：r01 13、r02 44、r03 6、r04 3、r05 **0** 個 overrun；r05 的 SNR 58.2 dB、jitter RMS 5.1 µs、最大 733 µs，是目前最好的一次
- **overrun 隨時間遞減**（13 → 44 → 6 → 3 → 0），不像穩定狀態

### overrun 對照分析
- 66 個事件、41 秒；**57 個（86%）同一秒有 vCPU 在 host 排隊等待**（≥ 停頓的一半）
- vCPU0 等待：事件秒 3.85 ms vs 正常秒 0.33 ms，hit 0.73；TLB／CAL IPI 在 3、6 上都高出 8–20 倍（hit 0.34–0.37）
- **事件秒裡在 CPU 3／6 上跑最久的 thread（不含 vCPU），ms/秒，事件秒 vs 正常秒**：
  - CPU 3：ThreadPoolForeg 8.36 vs 0.11、chrome 2.01 vs 0.09、Chrome_ChildIOT 0.97 vs 0.08、VizCompositorTh 0.94 vs 0.11、Compositor 0.92 vs 0.02
  - CPU 6：**chrome 25.72 vs 1.03**、**ThreadPoolForeg 17.50 vs 0.16**、kworker i915_flip 1.43 vs 0.14、kworker i915 0.67 vs 0.05、claude 0.36 vs 0.43
  - （ThreadPoolForeg、VizCompositorTh、Chrome_ChildIOT 都是 Chrome 的 thread 名稱）
- 66 個事件中有 49 個（74%）那一秒 CPU 3／6 上跑最久的 thread 包含 Chrome 的 thread
- **QEMU 的 thread 已經不在 CPU 3／6 的名單上**（emulatorpin 生效）
- Claude Code（claude、JITWorker）在正式量測中不顯著（claude 在事件秒 0.36 vs 正常秒 0.43 ms/秒）；試跑時的結果應該是我當時正在下指令

### 解讀
- **Step 2 被 Chrome 干擾，不能直接和 Step 0／1 比較**：
  - host 重開機後 Chrome 自動啟動，量測期間在背景活動（ThreadPoolForeg 之類），而且大部分落在 CPU 3／6
  - overrun 隨時間遞減，r05 Chrome 安靜下來後是 0 個 overrun
  - Step 0／1 量測時 Chrome 只剩背景程序、幾乎閒置（約 0.5% CPU）
- emulatorpin 本身確實把 QEMU 的 thread 移出了 vCPU 的核心，但這次的 SNR 中位數沒辦法告訴我們它的效果有多大
- 現在 Chrome 已經閒置（top：0.7% CPU）
- 決定：選 (a)，直接重量 Step 2（label：step2_emulatorpin_round2），使用者量測期間不用電腦。量測前：系統 99.1% 閒置，Chrome 14 個程序、主程序約 1.3% CPU；emulatorpin 1-2、vCPU 3／6、tuned balanced 都確認過

## 2026-12-07 — Step 2 第二輪（重量，主要結果）

- `./scripts/measure_step.sh step2 step2_emulatorpin_round2 8-15`（18:48–18:54，起始 47°C）；stress passed；QEMU thread 配置正確；量測期間 package throttle 增加 1 次（23 → 24）
- Chrome 這次很安靜：overrun 秒裡 CPU 6 上的 chrome 只有 1.2 ms/秒（第一輪是 25.7）

| 組別 | SNR (dB) | jitter RMS (µs) | p99 (µs) | 最大 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|
| Step 0（10 次） | 46.0 [42.1, 52.6] | 22.3 [12.0, 34.2] | 98.7 [92.8, 111.7] | 2851 [1545, 3419] | 4 [1, 11] | −74.2 / −74.7 / −73.2 |
| Step 1（10 次） | 42.6 [38.3, 45.3] | 31.0 [24.3, 50.1] | 69.4 [65.5, 86.6] | 3121 [2610, 3952] | 9 [6, 45] | −74.6 / −75.5 / −77.0 |
| Step 2 第一輪（Chrome 干擾） | 41.4 [37.8, 58.2] | 38.9 [5.1, 60.2] | 66.2 [64.6, 94.9] | 3183 [733, 4282] | 6 [0, 44] | −73.9 / −75.4 / −78.5 |
| **Step 2 第二輪** | **42.6 [39.2, 45.1]** | 30.9 [22.9, 46.2] | 66.3 [65.9, 81.4] | 3095 [1548, 3481] | 10 [3, 20] | −73.7 / −74.8 / −75.8 |

- **Step 2 的結果以第二輪為準**；第一輪受到重開機後 Chrome 的活動干擾，保留但不採用
- **Step 2 和 Step 1 幾乎一樣**（SNR 中位數都是 42.6 dB，p99 −3 µs，overrun 10 vs 9）→ 在這個工作負載下，emulatorpin 對 SNR 沒有可量測的改善
  - 合理的解釋：取樣程式量測期間不做 I/O（CSV 結束後才寫），QEMU emulator／vhost thread 在量測時幾乎沒有工作。Step 2 的效果取決於 guest 有沒有 I/O；這點可以寫進報告
- overrun 對照：56 個事件、35 秒；39 個（70%）同一秒有 vCPU 排隊等待；vCPU1 等待 hit 0.54
- overrun 秒裡 CPU 3／6 上跑最久的 thread 都很小（每個 ≤ 1.8 ms/秒）：
  - CPU 3：mi-scavenger 1.84、systemd-homed 1.63、Chrome_ChildIOT 0.82、systemd-machine 0.77、gdbus 0.71、WaylandEventThr 0.49
  - CPU 6：gdbus 1.41、chrome 1.20、Compositor 0.84、Chrome_ChildIOT 0.78、claude 0.73、kworker/6:0-events 0.34
  - 都是桌面／系統服務的零散工作，沒有單一主因 → 需要 Step 3 的核心隔離把它們全部移走
- 逐 thread 紀錄的限制：一秒內就結束的短命程序（下一次掃描時已經不在）不會被記到，所以零散的系統工作可能被低估
- 頻譜小峰：所有條件都在 −70 到 −80 dB，頻率不變

## 2026-12-07 — Step 3 準備（腳本已寫好，尚未執行，等同意）

- `scripts/step3_host_isolation.sh apply|revert|status`：
  - apply：
    - 備份 `grubby --info=DEFAULT`、`/proc/cmdline` 到 `configs/backup/`，並備份 `/etc/default/grub`
    - `grubby --update-kernel=DEFAULT --args="isolcpus=domain,managed_irq,3,4,6,7 nohz_full=3,4,6,7 rcu_nocbs=3,4,6,7 irqaffinity=0,5,16,17"`
    - `systemctl disable --now irqbalance`
    - 需要重開機才會生效
  - revert：`grubby --remove-args="isolcpus nohz_full rcu_nocbs irqaffinity"`、`systemctl enable --now irqbalance`，然後重開機
- `scripts/step3_irq_affinity.sh apply|revert|status`（重開機後執行）：先存下所有 IRQ 的 affinity，再把每個 IRQ 的 `smp_affinity_list` 設成 0,5,16,17，列出改不動的
- 目前（status）有 12 個 IRQ 的 effective affinity 在 3,4,6,7：xhci ×2、vmd ×2、iwlwifi ×4、intel_vpu、i2c 觸控板、rtc、INTC1083
- 注意：
  - Fedora 有 `/etc/kernel/cmdline`，以後安裝新 kernel 會用那個檔案的參數，不會帶上 Step 3 的參數 → 專題期間不要 `dnf upgrade` kernel
  - `isolcpus=domain` 之後，沒有指定 affinity 的程式（桌面、Chrome、Claude Code）都不會再排到 3,4,6,7；vCPU 有明確綁核，所以照樣在 3／6；stress 在 8–15、monitor 在 16,17，不受影響

## 2026-12-07 — Step 3 執行前確認

- **Step 3 是一整組 host 隔離設定，不是單一變數**，一次改了這些：
  1. `isolcpus=domain,managed_irq,3,4,6,7`（排程器不再把沒指定 affinity 的工作放到 3,4,6,7）
  2. `nohz_full=3,4,6,7`（這些 CPU 上只有一個工作時停掉週期性 tick）
  3. `rcu_nocbs=3,4,6,7`（RCU callback 移到其他 CPU 處理）
  4. `irqaffinity=0,5,16,17` + 重開機後用 `step3_irq_affinity.sh` 把所有可移動的 IRQ 設到 0,5,16,17
  5. 停用 irqbalance
  - 解讀時 Step 2 → Step 3 的差異是這一整組的合計效果，不能歸因到其中某一項。如果之後需要拆開，可以再做子步驟（例如只加 isolcpus）
- **開機項目**（從 rpm 和 /boot 推得；/boot/loader/entries 要 root 才能讀）：
  - 6.19.14-108.fc42（目前使用中）
  - 6.14.9-300.fc42
  - 6.14.0-63.fc42
  - 0-rescue
- `step3_host_isolation.sh` 改成**明確指定目前執行中 kernel 的項目**：`--update-kernel=/boot/vmlinuz-6.19.14-108.fc42.x86_64`，不用 DEFAULT（目前的預設項目要讀 grubenv，需要 root，沒辦法確認）
  - 其他 kernel 和 rescue 項目都不動；萬一開不了機，可以在 GRUB 選單選 6.14.x 或 rescue
- apply 時會把**所有項目**修改前／後的 `grubby --info=ALL` 存到 `configs/backup/`，並印出 diff，確認只有目標項目的 args 改變
- 由使用者在自己的終端機執行：`step3_host_isolation.sh apply` → 重開機 → `step3_irq_affinity.sh apply`

## 2026-12-07 — Step 3 已套用（使用者執行 apply、重開機、irq_affinity apply），設定檢查

- 開機參數：`/proc/cmdline` 有 `isolcpus=domain,managed_irq,3,4,6,7 nohz_full=3,4,6,7 rcu_nocbs=3,4,6,7 irqaffinity=0,5,16,17`
  - `isolated=[3-4,6-7]`、`nohz_full=[3-4,6-7]`
  - kernel log：`rcu: Offload RCU callbacks from CPUs: 3-4,6-7`、`watchdog: Disabling watchdog on nohz_full cores by default`
- grubby diff（`configs/backup/grubby_all_{before,after}_step3_20261207_190404.txt`）：只有 6.19.14 的 args 改變；6.14.9、6.14.0、rescue 都沒動
- irqbalance：disabled／inactive；`/proc/irq/default_smp_affinity=30021`（= 0,5,16,17）
- `step3_irq_affinity.sh status`：**effective affinity 在 3,4,6,7 上的 IRQ：0 個**（套用前 12 個）
  - 注意：`configs/backup/irq_affinity_before_step3.txt` 是重開機之後（irqaffinity= 已生效）才存的
- tuned balanced、AC 有接
- 19:06 `virsh start rt-guest`；guest 的 cmdline 沒變（Step 3 只改 host），timer slack 50 µs，apt timer 停用
- QEMU thread：vCPU 3／6；main、call_rcu、vhost、mon_iothread、9 個 worker 都在 1,2；kvm-nx-lpage-re 在 3（不會動作）
- Chrome（pid 3430）、Claude Code（pid 5279）的 affinity 自動變成 `0-2,5,8-17`（不含 3,4,6,7）
- **隔離的漏洞**：仍有 80 個 thread 的 affinity 包含 3,4,6,7（不是只綁單一 CPU 的 per-CPU kernel thread）：
  - 78 個是 **Mesa（圖形驅動函式庫）的 shader 編譯／磁碟快取 thread**（名稱 `<程式>:disk$0`、`<程式>:sh0`，在 kwin、Xwayland、plasmashell、akonadi、Chrome 等程式裡）。Mesa 會刻意把這些 thread 的 affinity 設成全部 CPU，所以 isolcpus 排除不了。開機以來 78 個合計只執行了 318 ms
  - 2 個是音效擴大器的 threaded IRQ（`irq/196-cs35l41`，kernel thread），合計不到 0.1 ms
  - 處理：先照目前狀態量測，用逐 thread 紀錄看它們會不會出現在 3／6；需要的話，之後可以用 taskset 把 Mesa thread 移走（自己的程序，不用 sudo），kernel thread 則需要 sudo
- 仍在 3,4,6,7 上的 per-CPU kernel thread（正常、不可避免）：cpuhp、idle_inject、ksoftirqd、kworker、migration

## 2026-12-07 — Step 3 量測（host 隔離）

- `./scripts/measure_step.sh step3 step3_isolation 8-15`（19:07–19:13，起始 51°C）；stress passed；package throttle 0 → 1
- r01 是在 VM 開機約 1.5 分鐘後開始（19:06:20 開機，19:07:52 開始量）

### 結果（中位數 [最小, 最大]）
| 組別 | SNR (dB) | jitter RMS (µs) | 平均延遲 (µs) | p99 (µs) | 最大 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|---|
| Step 0（10 次） | 46.0 [42.1, 52.6] | 22.3 [12.0, 34.2] | 73.0 | 98.7 [92.8, 111.7] | 2851 [1545, 3419] | 4 [1, 11] | −74.2 / −74.7 / −73.2 |
| Step 1（10 次） | 42.6 [38.3, 45.3] | 31.0 [24.3, 50.1] | 58.3 | 69.4 [65.5, 86.6] | 3121 [2610, 3952] | 9 [6, 45] | −74.6 / −75.5 / −77.0 |
| Step 2（第二輪 5 次） | 42.6 [39.2, 45.1] | 30.9 [22.9, 46.2] | 57.9 | 66.3 [65.9, 81.4] | 3095 [1548, 3481] | 10 [3, 20] | −73.7 / −74.8 / −75.8 |
| **Step 3（5 次）** | **47.8 [42.0, 53.1]** | 22.2 [19.7, 30.5] | 61.1 | 68.9 [67.3, 70.8] | 3115 [2724, 3964] | **3 [2, 6]** | −78.9 / −79.9 / −78.5 |

- Step 2 → Step 3：SNR 中位數 +5.2 dB、overrun 10 → 3、jitter RMS 30.9 → 22.2 µs；p99 差不多（66 → 69 µs）；變異變小（overrun 範圍 2–6）
- 和 Step 0 比：SNR +1.8 dB（範圍重疊）、p99 好 30 µs、overrun 4 → 3；最長停頓仍然有 2.7–4.0 ms

### 剩下的停頓不是 host 排程造成的
- **整個量測期間，CPU 3／6 上除了 vCPU thread 之外沒有任何 thread 執行過**（逐 thread 紀錄；Mesa 的 shader thread 也沒出現）
- **vCPU 在 host run queue 的等待總和：vCPU0 0.00 ms、vCPU1 0.00 ms**
- 18 個 overrun 事件（1054–3964 µs），每一個同一秒的 vCPU 等待都是 0；所有 host 計數器（IRQ、softirq、IPI、降頻）都沒有和事件相關（hit rate ≤ 0.17）
- → **剩下的 1–4 ms 停頓來自 guest 內部**（或 host 上以 vCPU 執行時間呈現的工作，例如 VM exit 處理），而不是 host 上別的工作搶 CPU
- 線索：
  - vCPU0 執行 5506 ms、vCPU1 只有 796 ms → 取樣程式大部分時間跑在 guest CPU0，而 guest CPU0 也是 guest 處理雜務（kernel thread、virtio 中斷、sshd、collect.py）的地方
  - guest HZ=250（4 ms 一個 tick），停頓長度 1–4 ms 和 guest 的排程粒度相符
  - **Step 3b 正是要測這個**
- 頻譜小峰：r01 三個峰同時升到約 −57 dB（比其他次高約 20 dB），也是 SNR 最低的一次（42.0 dB）。其他 4 次在 −78 到 −83 dB，比 Step 0–2 低約 5 dB。r01 是 guest 剛開機不久，推測（未驗證）guest 還有開機後的工作，tick 干擾因此變強

### Step 3b 準備
- 3b-1 不改任何系統設定：量測時用 `GUEST_WRAP="taskset -c 1"`，讓 collect.py 和 sampler 都跑在 guest CPU1（vCPU1 → host CPU 6）
- 3b-2：`scripts/step3b_guest_isolation.sh apply|revert|status`（尚未執行，等同意）
  - apply：在 guest 裡備份 `/etc/default/grub` → `grub.bak-step3b`、`/etc/default/grub.d` → `grub.d.bak-step3b`；把 `nohz_full=1 isolcpus=domain,managed_irq,1 rcu_nocbs=1` 加到 `GRUB_CMDLINE_LINUX_DEFAULT`（目前是空的）；`update-grub`；重開 guest
  - revert：還原 `grub.bak-step3b`、`update-grub`、重開 guest
  - 修改前的 guest grub 設定會存到 `configs/backup/guest_grub_before_step3b_*.txt`

## 2026-12-07 — Step 3b 的兩個假設和判斷方式；更新檢查

### 剩下 1–4 ms 停頓的兩個假設（Step 3 之後 host 已排除）
- **假設 A（guest 內搶 CPU）**：取樣程式在 guest 的 CPU0 上和 guest 的其他工作（kworker、systemd、sshd、collect.py 等）搶 CPU，就像 Step 1 在 host 上的情況
- **假設 B（guest tick）**：guest 的 250 Hz scheduler tick（以及 tick 帶出的 softirq、RCU 等工作）週期性打斷取樣程式；也是 213/287/463 Hz 小峰的來源
- **判斷方式**：
  - **3b-1**（只用 `taskset -c 1` 把取樣程式放到 guest CPU1，guest 的雜務仍可能跑在 CPU1）：**如果停頓在 3b-1 就消失 → 支持假設 A**（CPU0 上的雜務是主因，換到比較空的 CPU1 就好了）
  - **3b-2**（再加 guest 的 nohz_full／isolcpus／rcu_nocbs=1，CPU1 上沒有其他工作、tick 停掉）：**如果要到 3b-2 才消失 → 支持假設 B**（或者是 CPU1 上殘留的雜務，用 guest 逐 thread 紀錄區分）
  - 小峰：假設 B 預測 213/287/463 Hz 的小峰在 3b-2 才會明顯下降
  - 兩步都消失不了 → 兩個假設都不足以解釋，要看 guest 逐 thread 紀錄和 VM exit 方面的原因
- 新增 **guest 逐 thread 紀錄**（3b-1 起才有）：每秒讀 guest 的 /proc，記錄 guest 每個 CPU 上各 thread 的執行時間，以及 guest 的中斷／softirq；紀錄程式綁在 guest CPU0（取樣程式在 CPU1）

### KDE／PackageKit 自動更新檢查（只讀）
- 使用者提到之前請我檢查，但對話紀錄中找不到這個請求；這次補做
- 結論：**不會自動安裝更新**
  - Discover：`/etc/xdg/discoverrc` 有 `UseOfflineUpdates=true`（只有使用者手動觸發時才會在重開機時套用）；`~/.config/PlasmaDiscoverUpdates` 是空的（KDE 預設不做無人值守更新）
  - packagekit.service 是 static、目前 inactive（D-Bus 啟動）
  - 沒有 dnf-automatic；dnf 最後一次 upgrade 是 2026-11-17；kernel 仍是 6.14.0、6.14.9、6.19.14
- 但會在背景**檢查**：`DiscoverNotifier --check-delay 20` 在執行（檢查時會叫起 packagekitd），`dnf-makecache.timer` enabled（下次 19:27）。Step 3 之後它們只能跑在 0,5,16,17，不會碰到隔離核心，但可能和 16,17 上的 monitor 搶 CPU。目前不改
- 新增 `scripts/guest_monitor.py`（guest 內每秒的逐 thread 執行時間、中斷、softirq；`taskset -c 0`），`measure_step.sh` 在 stress 開始後啟動、量測結束後停止並複製成 `guest_monitor.jsonl`；`correlate_overruns.py` 產生 `guest_overrun_events.csv`、`guest_overrun_threads.csv`
- 試跑（dryrun5，3b-1 條件，20 秒）：metadata 的 affinity = [1]（取樣程式確實在 guest CPU1）；guest monitor 正常啟動和停止；用降低門檻的副本測過 guest 事件對應。已刪除
  - 觀察：每次量測開始時，ssh 登入會讓 sshd、systemd-logind、dbus-daemon 短暫跑在 guest CPU1（3b-2 之後 isolcpus 會把它們排除）
- `scripts/run_step3b.sh`：3b-1 量測 → `step3b_guest_isolation.sh apply`（guest 重開）→ 等 180 秒 → status → 3b-2 量測 → aggregate

## 2026-12-07 — Step 3b 量測結果（`scripts/run_step3b.sh`，19:17–19:34）

- 3b-1：`step3b1_guest_taskset`（19:17–19:24）；3b-2：guest 19:24 重開 → 等 180 秒 → `step3b2_guest_isolation`（19:27–19:34）
- 兩組 stress 都 passed；5 次的取樣程式 affinity 都 = [1]；guest timer slack 50 µs
- guest 隔離已確認生效：`isolated=[1] nohz_full=[1]`
- package throttle：3b-1 期間 3 → 3，3b-2 期間 115 → 115。在兩組之間（guest 重開、等待期間）增加，兩組量測期間都沒有增加

### 結果（中位數 [最小, 最大]）
| 組別 | SNR (dB) | jitter RMS (µs) | p99 (µs) | 每分鐘 overrun | 最長停頓 (µs) | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|
| Step 3 | 47.8 [42.0, 53.1] | 22.2 [19.7, 30.5] | 68.9 | 3 [2, 6] | 3115 [2724, 3964] | −78.9 / −79.9 / −78.5 |
| **3b-1** | **54.2 [45.0, 64.5]** | **8.9 [2.7, 22.4]** | 69.6 | 2 [0, 6] | 1657 [276, 2677] | 約 −74 到 −82 |
| 3b-2 | 43.0 [41.3, 48.8] | 32.0 [15.6, 39.5] | **159.6 [147, 167]** | 2 [0, 4] | 1720 [209, 3696] | **約 −48 到 −63** |

### 兩個假設的判斷
- **假設 A（guest CPU0 上搶 CPU）：部分成立。** 3b-1 把取樣程式移到 guest CPU1 後，SNR +6.4 dB、jitter RMS 22 → 9 µs、最長停頓變短（中位數 3.1 → 1.7 ms），r05 一整分鐘沒有 overrun。但停頓沒有消失（12 次，1.1–2.7 ms）
  - guest 逐 thread 紀錄：在 overrun 那一秒，guest CPU1 上除了取樣程式之外沒有明顯的工作（systemd、dbus 只出現在 9% 的事件秒、每秒 < 0.2 ms），所以這 12 次停頓也不是 guest CPU1 上搶 CPU 造成的
- **假設 B（guest tick）：不成立。**
  - 3b-2 拿掉 guest CPU1 的雜務和 tick 之後，停頓仍然有 10 次（1.0–3.7 ms）；guest CPU1 上只有取樣程式
  - 213/287/463 Hz 小峰反而升高約 25–30 dB（約 −50 dB），p99 從 70 µs 變成 160 µs，SNR 降低 11 dB
  - 3b-1 的 guest CPU1 tick 仍在（LOC 約 1126 次/秒），小峰卻和 Step 3 一樣低 → 小峰不是取樣 CPU 上的 guest tick 直接造成的
- **剩下的停頓兩個假設都解釋不了**：overrun 時 host CPU6 只有 vCPU1、vCPU 在 host 的排隊等待 = 0；guest CPU1 只有取樣程式。可能的原因（**都還沒驗證**）：
  - vCPU 名義上在 host 上執行，但時間花在 VM exit 處理（例如 stress-ng `--vm` 造成的記憶體壓力 → EPT／page fault、THP compaction）
  - 韌體 SMI
  - 記憶體頻寬／cache 被 stress-ng 搶走
- **3b-2 為什麼變差**（推測，未驗證）：guest 啟用 nohz_full 後，每次取樣程式醒來或睡著時 guest 要停止／重啟 tick 並重新設定 LAPIC timer，在 VM 裡會多出 VM exit；context tracking 也有額外成本
  - 觀察：vCPU0 在 host 上的執行時間 2.1 s → 6.0 s；guest CPU0 LOC 15 → 432 次/秒（housekeeping 工作都集中到 CPU0）；guest CPU1 LOC 1126 → 674 次/秒

### 待決定
- Step 4 起以哪個狀態為基礎：3b-1（建議，結果最好）或 3b-2
- 是否要做不加 stress 的診斷量測（3b-1 條件），判斷剩下的停頓是否和 stress-ng 有關

## 2026-12-07 — 決定：3b-2 是反效果，Step 4 以 3b-1 為基礎；不加 stress 的診斷

- 使用者決定：**3b-2 列為「反效果」結果**，保留在報告中；還原 guest 隔離（`step3b_guest_isolation.sh revert`），**Step 4 起的基礎 = 3b-1**（host Step 3 + guest `taskset -c 1`，guest 開機參數沒改）
  - 3b-2 變差的推測原因（**未驗證**）：guest 的 nohz_full 在 VM 裡讓取樣程式每次醒來／睡著都要停止或重啟 tick、重設 LAPIC timer，多出 VM exit；context tracking 也有額外成本
- `measure_step.sh` 新增 `NO_STRESS=1`：不啟動 stress-ng，改用相同長度的 `sleep` 佔位，流程和計時不變；`stress_cmd.txt` 會記錄 `sleep`
- 診斷量測：`NO_STRESS=1 RUNS=3 GUEST_WRAP="taskset -c 1" measure_step.sh step3b step3b1_nostress_diag`；guest 重開後等 180 秒
  - 判斷：停頓消失 → 和 stress-ng 有關（記憶體方向，考慮鎖定 guest 記憶體＋hugepages）；停頓仍在 → 用 perf kvm stat 查 VM exit 原因（需要 sudo，先等同意）

## 2026-12-07 — guest 隔離已還原；不加 stress 的診斷結果

- 19:39 `step3b_guest_isolation.sh revert` → guest 重開，`isolated=[]`、`nohz_full=(null)`，cmdline 回到原狀 → 等 180 秒
- **目前 guest 狀態 = 3b-1 基礎**（開機參數沒改；量測時用 `taskset -c 1`）

### 不加 stress（`step3b1_nostress_diag`，3 次 × 60 秒，19:43–19:46）
| run | SNR (dB) | jitter RMS (µs) | p99 (µs) | overrun | 最長 (µs) | 213 Hz (dB) |
|---|---|---|---|---|---|---|
| r01 | 45.2 | 18.1 | 72.9 | 3 | 2333 | −64.9 |
| r02 | 53.3 | 7.5 | 74.6 | 1 | 1621 | −75.4 |
| r03 | 62.0 | 3.3 | 73.1 | 0 | 202 | −84.0 |
- **停頓仍在**（3 分鐘 4 次，1.6–2.3 ms），頻率約是有 stress 時的一半（3b-1：5 分鐘 12 次）→ 停頓**不是 stress-ng 造成的**，stress 可能讓它更常發生
- 事件秒時 guest CPU1 上只有取樣程式（其他 thread < 0.2 ms）
- 小峰在 overrun 多的 run 比較高（r01 −65 dB，r03 −84 dB）→ 小峰很可能是停頓（及 catch-up）本身造成的頻譜成分，而不是獨立的干擾

### 新線索：停頓有約 1.0144 秒的週期
- 把 Step 3、3b-1、3b-2、診斷這四組的事件位置（樣本編號）相減，間隔幾乎都是 **約 1014.4 個樣本的整數倍**
  - 例如：4056（4 倍）、8118、9132、10144、11161、13191、25364、24342
  - 也有少數不是整數倍：15739、3438、20141
- → 有一個約 1.0144 秒的週期性來源，但不是每個週期都造成停頓（每分鐘只有 0–6 次）
- 嫌疑一：`measure_step.sh` 自己的 vCPU 位置取樣迴圈（`while sleep 1; do ps -T -p QEMU ...`，週期 ≈ 1 秒 + ps 執行時間）
  - 放大測試（不加 stress、不跑監測程式，`results/diag_ps/`，取樣程式在 guest CPU1）：

    | 條件 | overrun | 最長 (µs) | p99 (µs) |
    |---|---|---|---|
    | 對照（什麼都不跑） | 0 | 522 | 72.5 |
    | host 每 0.1 秒執行 `ps -T -p QEMU` | 0 | 478 | 74.2 |
    | host 每 0.1 秒讀 `/proc/QEMU/task/*/stat`、`schedstat` | 0 | 485 | 74.1 |

  - 頻率放大 10 倍也沒有造成停頓 → **排除 ps 和讀 /proc**（monitor_host.py 的週期是準確的 1.000 秒，也不符合）
- 1.0144 秒的來源目前未知；可能是 host 或韌體的週期性工作（例如 SMI、clocksource watchdog、某些 driver 的定時器）

### 下一步提案：perf kvm stat（需要 sudo，**尚未執行，等同意**）
- `scripts/diag_kvm_exits.sh`：在 3b-1 條件下（有 stress，2 次 × 60 秒）用 `perf kvm --host stat record -p <QEMU pid>` 記錄 VM exit；perf 跑在 host CPU 16,17
  - 報告：各種 exit 原因的次數、平均時間、**最長時間**（看有沒有 1–3 ms 的 exit）
  - 用 `perf script` 取出每次 exit 的時間戳，對照停頓的時間和 1.0144 秒週期
- 需要 sudo 的指令：
  1. `sudo dnf install perf`（6.19.14，和 host kernel 同版本）。還原：`sudo dnf remove perf`（或 `dnf history undo`）
  2. 腳本裡的 `sudo -v`、`sudo taskset -c 16,17 perf kvm --host stat record ...`、`sudo chown` perf.data
- 不修改任何系統設定；`perf_event_paranoid` 保持 2
- 觀察者效應：perf 會在 CPU6 上每次 VM exit 多記錄一筆 tracepoint，平均延遲可能稍微增加

## 2026-12-07 — 診斷計畫：perf kvm stat + turbostat SMI（使用者同意，使用者在自己的終端機執行）
- 使用者的假設：1.0144 秒週期是筆電韌體的 **SMI**（SMI 會暫停所有 CPU，OS 和 perf 都看不到，符合 host、guest 兩邊都乾淨的現象）
- `scripts/diag_kvm_exits.sh` 加上 turbostat（kernel-tools 6.19.14，已安裝，不用另外裝）：
  `turbostat --quiet --cpu 16 --show Time_Of_Day_Seconds,SMI --interval 1`，跑在 16,17
  - SMI 計數器（MSR 0x34）每個 CPU 都會一起增加，只讀 CPU 16 就夠。`--cpu 16` 是否完全不碰其他 CPU 不確定；monitor_host.py 每秒記錄 CPU 3/6 的 CAL（IPI）次數，可以用來檢查
  - 限制：1 秒解析度。如果幾乎每秒都有 SMI，就無法逐秒區分；屆時再考慮更短的間隔
- perf 用 `-k CLOCK_MONOTONIC` 記錄，再用 `clock_ref.txt` 和 monitor.jsonl 的 wall/mono 對應到停頓時間
- 做完後不論結果都回到主線，繼續 Step 4a-1

## 2026-12-07 — 診斷結果：剩下的停頓 = 韌體 SMI（`scripts/diag_kvm_exits.sh`，使用者執行，20:09–20:12）

- 條件：3b-1（host Step 3 + guest `taskset -c 1`，stress 8-15），2 次 × 60 秒；同時跑 perf kvm stat（-k CLOCK_MONOTONIC）和 turbostat（CPU 16，每秒 SMI）
  - 安裝：`sudo dnf install perf`（6.19.14）。還原：`sudo dnf remove perf`
  - 注意：`perf kvm stat report` 要寫成 `perf kvm --input FILE stat report --stdio`；腳本裡的 `-i` 寫法錯誤，報告已手動重產
  - 觀察者效應：SNR 47.1 / 49.7 dB（3b-1 中位數 54.2），overrun 4 / 3；CPU6 的 CAL（IPI）1.9 → 2.9 次/秒。**這組不列入 Step 比較**
- 分析：`scripts/analyze_kvm_smi.py` → `results/diag_kvm/stall_vs_exit_smi.csv`

### VM exit（vCPU1）
- 非 HLT 的 exit 都很短：MSR_WRITE（TSC deadline，MSR 0x6e0）最長 10 µs，EPT_MISCONFIG（virtio MMIO）最長 120 µs，其他 < 41 µs → **沒有任何 1–3 ms 的 exit 處理**
- **7 次停頓全部一對一對應到一次過長的 HLT**：vCPU 在 HLT 中（取樣程式睡著、等 1 ms 後的計時器），host 晚了約 1–2 ms 才把它叫醒（HLT 時間 1920–2994 µs，一般約 984 µs）。時間差固定 +0.056 到 +0.060 秒，是 host_time 換算的固定偏移
- 也就是說，計時器到期時，host 的 CPU6 沒辦法準時執行任何東西，但 OS 看不到 CPU6 上有其他工作

### SMI（turbostat）
- 214 秒中有 13 秒 SMI 計數增加（每次 +1），其中 8 次在量測期間
- **7 次停頓全部落在 SMI 計數增加的那一秒**（7/7）。隨機落在 SMI 秒的機率約 13/214 ≈ 6%，7 次都對上的機率約 3×10⁻⁹
- 量測期間有 1 次 SMI（20:11:28）沒有造成停頓，可能當時 vCPU 不在等計時器，或那次 SMI 比較短
- SMI 之間的間隔都是約 1.0005 秒的整數倍（2.001、4.002、7.003、11.005、22.010…）→ **這就是 1.0144 週期的來源**
  - 樣本編號換算成 1014 個樣本／週期的原因未查（可能和 toolkit 的編號或 catch-up 方式有關），不影響結論

### 結論
- **剩下的 1–3 ms 停頓是筆電韌體的 SMI**（System Management Interrupt）：SMI 會讓所有 CPU 進入 SMM，持續約 1–2 ms，OS、KVM、perf 都看不到，所以 host 和 guest 兩邊看起來都是乾淨的
- SMI 大約每 2–55 秒一次（平均約 16 秒），發生在整數秒的時間點；量測中每分鐘約 3–4 次
- **這是硬體／韌體造成的下限，OS 和 KVM 的設定（Step 4–6）無法消除**；最長延遲和 overrun 次數在後面的步驟預期會停在這個下限附近
- 可能的處理（不在本專題 A 部分的範圍）：BIOS 設定（關閉 USB legacy、某些電源管理或 EC 功能）、換機器。建議組員 B 在硬體驗證時，在 native host 上用同樣方式確認（預期 native 也會有相同的 SMI 停頓）
- 報告中應說明：從 Step 3b-1 起，剩下的 overrun 主要由 SMI 造成，用來比較 Step 4–6 的指標應以 p99、jitter RMS、小峰為主，overrun 次數和最大值會受 SMI 下限影響

## 2026-12-07 — Step 4a-1：guest timer slack 1 ns（基礎 = 3b-1）
- 決定：診斷完回到主線。基礎 = host Step 3 + guest `taskset -c 1`（guest 開機參數沒改）
- 做法：`scripts/guest_timerslack_exec.py`（guest 內 `prctl(PR_SET_TIMERSLACK, 1)` 後 exec 指令；timer slack 會遺傳給 collect.py 和 sampler），B 的程式不改；`measure_step.sh` 會自動複製到 guest
  - `GUEST_WRAP="taskset -c 1 python3 /home/rt/a_tools/guest_timerslack_exec.py 1"`
  - 驗證（guest 內 `sudo cat /proc/<sampler>/timerslack_ns`）：不包 wrapper = 50000，包 wrapper = **1**；affinity mask 都是 2（CPU1）
  - 注意：`env/guest.txt` 的 `timerslack_ns` 是 ssh shell 的值（50000），不是 sampler 的值；sampler 的值以上面驗證為準
  - 還原：不加 wrapper 即可（不改任何系統設定）
- `scripts/diag_kvm_exits.sh` 的 perf report 指令已修正為 `perf kvm --input FILE stat report --stdio`

### Step 4a-1 結果（`results/step4/step4a1_timerslack`，20:15–20:21，起始 50°C，stress passed）
| 組別 | SNR (dB) | jitter RMS (µs) | 平均延遲 (µs) | p99 (µs) | 最大 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|---|
| 3b-1 | 54.2 [45.0, 64.5] | 8.9 [2.7, 22.4] | 60.9 | 69.6 [68.6, 70.4] | 1657 [276, 2677] | 2 [0, 6] | −78.8 / −78.8 / −78.3 |
| **4a-1** | 57.0 [43.3, 63.1] | 6.8 [2.9, 25.1] | **10.9** | **19.7 [19.3, 21.1]** | 1448 [116, 2846] | 1 [0, 5] | −75.6 / −75.7 / −76.7 |
- **平均延遲 61 → 11 µs、p99 70 → 20 µs**：預設 timer slack 50 µs 讓 kernel 可以把計時器延後最多 50 µs 合併，改成 1 ns 後幾乎全部消失
- SNR、jitter RMS 小幅改善但範圍大幅重疊；SNR 仍由 overrun 主導
- 10 次 overrun（1.2–2.8 ms）的間隔仍是約 1014 樣本的整數倍（4057、4058、6087…）→ 仍是 SMI；guest CPU1 在事件秒只有取樣程式
- r04、r05 0 次 overrun，SNR 61–63 dB（沒有 SMI 打到時的上限）
- 觀察（未驗證）：多個步驟中，前 1–2 次 run 的 overrun 比後面多（3b-1：6,2,2,2,0；3b-2：4,4,2,0,0；4a-1：5,4,1,0,0），推測 SMI 頻率和 stress 開始後的溫度／EC（風扇控制）狀態有關
- package throttle 123 → 125（量測期間增加 2 次）

## 2026-12-07 — 新指標：排除 overrun 後的 SNR；待驗證的觀察

### SMI 證據確認（使用者要求）
- 上面「診斷結果：剩下的停頓 = 韌體 SMI」一節已記錄：
  - **對應比例**：停頓落在 SMI 計數增加的那一秒 = **7/7**；量測期間 8 次 SMI 中 7 次造成停頓；SMI 秒占全部時間約 6%，隨機全中的機率約 3×10⁻⁹
  - **VM exit**：**沒有異常的 exit**。非 HLT 的 exit 最長 120 µs（EPT_MISCONFIG），MSR_WRITE 最長 10 µs；7 次停頓都是過長的 HLT（host 晚叫醒 vCPU 1–2 ms）

### 新指標 `snr_excl_overrun_db`（使用者要求，所有步驟補算）
- `scripts/snr_excl_overrun.py RESULT_DIR...` → 每個條件的 `snr_excl.csv`；`aggregate_summary.py` 合併進 `summary_by_condition.csv`、`runs_long.csv`（另有 `excluded_pct`）；`measure_step.sh` 之後會自動執行
- 方法：用 **B 的 `analyze.sine_metrics`**（已知頻率、名目時間的最小平方法，去除 DC 和 2–5 次諧波；程式不改，從 `partB/extracted/` 匯入），只排除 overrun 事件附近的樣本：事件前 2 個 → 事件 → catch-up（後續延遲 ≥ 200 µs 的樣本）→ 再加 5 個
  - 驗證：用全部樣本算出的 SNR 和 B 的 `snr_db` 完全相同
  - 每次排除的樣本約 0–0.2%（Step 1 對照組最多 2.6%）
- host 沒有 numpy，在專案內建了 `.venv`（numpy 2.5.5、matplotlib，pip 安裝，不用 sudo、不動系統）。還原：刪除 `.venv/`
- **注意解讀**：這個指標排除的是「所有」overrun。Step 0–2 的 overrun 主要是 host 搶 CPU；**從 Step 3 起（3b-1 確認）剩下的 overrun 才是 SMI**，這時它才等於「扣掉 SMI 停頓後的 SNR」

| 組別 | SNR (dB) | 排除 overrun 後的 SNR (dB) | 排除的樣本比例 |
|---|---|---|---|
| Step 0（10 次） | 46.0 [42.1, 52.6] | 52.7 [49.9, 54.3] | 0.055% |
| Step 1（10 次） | 42.6 [38.3, 45.3] | 50.9 [46.2, 59.9] | 0.162% |
| Step 1 對照組 | 42.7 [30.3, 44.1] | 49.5 [42.0, 56.7] | 0.248% |
| Step 2（第二輪） | 42.6 [39.2, 45.1] | 51.8 [45.9, 56.8] | 0.142% |
| Step 3 | 47.8 [42.0, 53.1] | 60.4 [52.0, 65.0] | 0.048% |
| 3b-1 | 54.2 [45.0, 64.5] | 63.3 [59.8, 64.5] | 0.028% |
| 3b-2 | 43.0 [41.3, 48.8] | **43.9** [42.8, 48.8] | 0.030% |
| 4a-1 | 57.0 [43.3, 63.1] | 63.1 [59.8, 65.2] | 0.015% |
| （3b-1 無 stress 診斷） | 53.3 [45.2, 62.0] | 62.0 [57.0, 62.5] | 0.015% |

- 解讀：
  - Step 2 → 3（host 隔離）：排除 overrun 後仍 +8.6 dB → 隔離也減少了 1 ms 以下的小延遲，不只是減少 overrun
  - 3b-2 排除後幾乎不變（43.9）→ 3b-2 的變差**不是停頓造成的**，而是持續性的 jitter（和小峰升高一致）
  - 3b-1 → 4a-1：排除後 63.3 → 63.1，持平。timer slack 讓延遲整體平移（平均 61 → 11 µs），但固定的延遲對 SNR 影響很小，所以 SNR 不變；改善主要表現在平均延遲和 p99
  - 3b-1、4a-1 已接近 62–65 dB，這可能是這個設定下的上限

### 待驗證的觀察（使用者要求記錄）
- **前 1–2 次 run 的 overrun 比較多**（3b-1：6,2,2,2,0；3b-2：4,4,2,0,0；4a-1：5,4,1,0,0；診斷：3,1,0）
- 推測（**未驗證**）：SMI 頻率和 stress 開始後的溫度或風扇（EC）狀態有關
- 驗證方式：正式輪時檢查是否重現。可以在量測時加 turbostat 記錄 SMI 次數，看 SMI 頻率是否隨時間或溫度下降（temps.csv 已記錄每次 run 前後的溫度）

## 2026-12-07 — Step 4a-2：guest SCHED_FIFO 80（基礎 = 4a-1，使用者同意）
- `GUEST_WRAP="sudo chrt -f 80 setpriv --reuid=rt --regid=rt --init-groups taskset -c 1 python3 /home/rt/a_tools/guest_timerslack_exec.py 1"`
  - guest 內用 sudo（rt 免密碼）設 FIFO 80，再切回 rt 執行。collect.py 和 sampler 都繼承 FIFO 80
  - 不改任何 guest 設定檔；`sched_rt_runtime_us` 維持 950000／1000000。還原：拿掉這個前綴
- 試跑（3 秒）：sampler 是 user rt、FF 80、PSR 1、affinity mask 2；輸出檔擁有者 rt；metadata `scheduler=1 priority=80 affinity=[1] status=complete`
  - `/proc/<sampler>/timerslack_ns` 顯示 0：kernel 對即時（RT）task 不套用 timer slack，所以 4a-1 的 wrapper 在 4a-2 起實際上沒有作用（保留是為了累加設定一致）

## 2026-12-07 — Step 4b 準備：host vCPU thread SCHED_FIFO（使用者同意，腳本已寫好，尚未執行）
- `scripts/step4b_vcpu_fifo.sh apply|revert|status`
  - apply：先把 QEMU 所有 thread 的排程設定存到 `configs/backup/qemu_threads_sched_before_step4b_*.txt`，再 `sudo chrt -f -p 50` 設定兩個 vCPU thread（目前 CPU 0/KVM tid 5915、CPU 1/KVM tid 5916，都是 SCHED_OTHER）
  - revert：`sudo chrt -o -p 0`；重開 VM 也等於還原（vCPU thread 會重新建立）
  - 不持久：VM 重開就失效。libvirt 有持久的做法（domain XML `<vcpusched vcpus='0-1' scheduler='fifo' priority='50'/>`），目前不用
- host RT throttling 維持 950000／1000000（保留 5% 給其他工作）；CPU 3、6 上只有 vCPU 和 per-CPU kernel thread
- 4b 量測 = 4a-2 的 GUEST_WRAP + host vCPU FIFO 50

### Step 4a-2 結果（`results/step4/step4a2_guest_fifo`，起始 56°C，stress passed，5 次 metadata 都是 scheduler=1 priority=80 affinity=[1]）
| 組別 | SNR (dB) | 排除 overrun 後 (dB) | jitter RMS (µs) | 平均 (µs) | p99 (µs) | overrun／分鐘 |
|---|---|---|---|---|---|---|
| 3b-1 | 54.2 [45.0, 64.5] | 63.3 [59.8, 64.5] | 8.9 | 60.9 | 69.6 | 2 [0, 6] |
| 4a-1 | 57.0 [43.3, 63.1] | 63.1 [59.8, 65.2] | 6.8 | 10.9 | 19.7 | 1 [0, 5] |
| **4a-2** | 60.1 [50.7, 64.9] | 61.3 [58.5, 64.9] | 9.1 [2.4, 13.0] | 10.5 | 19.6 [17.8, 19.9] | 1 [0, 2] |
- overrun 共 5 次（4a-1 10 次、3b-1 12 次），間隔仍是約 1014 樣本的整數倍（8116、13191）→ SMI；guest CPU1 事件秒只有取樣程式
- SNR 中位數提高是因為這輪 overrun 比較少；**排除 overrun 後 61.3 dB，和 4a-1（63.1）範圍重疊，沒有可見的改善**；p99、平均延遲也持平
- 解讀：3b-1 起 guest CPU1 上幾乎只有取樣程式，沒有其他工作可以搶，所以 guest 的 FIFO 沒有東西可以「贏過」。FIFO 的效果要在 guest CPU1 有其他負載時才看得出來
- 小峰 213 / 287 / 463 Hz：−76.3 / −76.3 / −78.7 dB（4a-1：−75.6 / −75.7 / −76.7），持平
- package throttle 127 → 127（量測期間沒增加）

## 2026-12-07 — Step 4b：host vCPU thread SCHED_FIFO 50（使用者執行 apply）
- 確認：CPU 0/KVM（tid 5915）SCHED_FIFO 50、affinity 3；CPU 1/KVM（tid 5916）SCHED_FIFO 50、affinity 6；其他 QEMU thread 仍是 SCHED_OTHER
- 備份：`configs/backup/qemu_threads_sched_before_step4b_20261207_203256.txt`；host `sched_rt_runtime_us` = 950000
- 量測：4a-2 的 GUEST_WRAP + host vCPU FIFO 50；`measure_step.sh step4 step4b_vcpu_fifo 8-15`（env/host.txt 的 ps 欄位 CLS/RTPRIO 會記錄 vCPU 的排程）

### Step 4b 結果（`results/step4/step4b_vcpu_fifo`，起始 51°C，stress passed；env/host.txt 確認 vCPU 都是 FF 50）
| 組別 | SNR (dB) | 排除 overrun 後 (dB) | jitter RMS (µs) | 平均 (µs) | p99 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|---|
| 4a-2 | 60.1 [50.7, 64.9] | 61.3 [58.5, 64.9] | 9.1 | 10.5 [10.0, 10.8] | 19.6 [17.8, 19.9] | 1 [0, 2] | −76.3 / −76.3 / −78.7 |
| **4b** | 53.1 [45.7, 63.1] | 63.1 [59.9, 63.6] | 11.6 | **7.2 [6.7, 7.5]** | **16.0 [15.0, 16.8]** | 2 [0, 6] | −77.0 / −78.2 / −76.6 |
- **平均延遲 10.5 → 7.2 µs、p99 19.6 → 16.0 µs**，兩組範圍不重疊（4b 最大 16.8 < 4a-2 最小 17.8）→ 小但一致的改善
  - 推測（未驗證）：host 從 HLT 叫醒 FIFO 的 vCPU thread 時走即時排程的路徑，比一般排程（CFS／EEVDF）的喚醒少一些開銷
- SNR 中位數較低是 overrun 較多（11 次）造成；排除 overrun 後 63.1 dB，和 4a-1／4a-2 範圍重疊 → SNR 沒有可見的差異
- 11 次 overrun 間隔仍是約 1014 樣本的整數倍（3043、4057、6087、8118）→ SMI
- 前 1–2 次 run overrun 較多的觀察再次出現（6,2,1,0,2）
- **package throttle 在 4a-2 結束到 4b 開始之間從 127 跳到 786**（量測期間 786 → 787）。發生在兩次量測之間（20:28–20:33，使用者執行 4b apply 的期間），原因未知；量測期間沒有明顯降頻。Step 6 固定頻率時需要注意

### Step 5a 準備：host preempt=full
- host kernel：`CONFIG_PREEMPT_DYNAMIC=y`、`CONFIG_PREEMPT_LAZY=y`，開機訊息 `Dynamic Preempt: lazy`（目前是 lazy 模式）
- 兩種切換方式：
  1. 開機參數 `preempt=full`（grubby 只改目前 kernel，要重開機；重開後 VM 和 4b 的 vCPU FIFO 都要重新套用）
  2. **執行中切換（建議）**：`scripts/step5a_preempt_full.sh apply|revert|status`。原理：`echo full | sudo tee /sys/kernel/debug/sched/preempt`（PREEMPT_DYNAMIC 支援，不用重開機；還原：`echo lazy | sudo tee ...`；重開機也會回到 lazy）

## 2026-12-07 — Step 5a：執行中切換被 lockdown 擋住，改用開機參數
- 使用者執行 `step5a_preempt_full.sh apply`（執行中切換版）失敗：`cat: /sys/kernel/debug/sched/preempt: Operation not permitted`
  - 原因（使用者確認）：`/sys/kernel/security/lockdown` = `[integrity]`。Secure Boot 啟用 kernel lockdown（integrity 模式），debugfs 被擋，**連 root 也不能讀寫**
  - **系統沒有被修改**；失敗時 tee 留下的空檔 `configs/backup/host_preempt_before_step5a.txt`（0 byte）已刪除
  - 報告可寫：Secure Boot 環境下無法用 debugfs 在執行中切換搶占模式，只能用開機參數
- **改用開機參數**（使用者決定）：`scripts/step5a_preempt_full.sh` 改寫成 grubby 版
  - apply：備份所有開機項目（`configs/backup/grubby_all_{before,after}_step5a_*.txt`），只對執行中的 kernel（6.19.14-108）加 `preempt=full`；Step 3 參數保留；其他 kernel 項目不動
  - revert：`grubby --remove-args=preempt`（同一個 kernel），重開機
  - status（不用 sudo）：`/proc/cmdline` 和開機訊息 `Dynamic Preempt: <模式>`（從 `journalctl -k -b`，不經 debugfs）；目前是 `lazy`
- 重開機後：`scripts/after_reboot_check.sh`（不用 sudo）開 VM、等 SSH、等 180 秒，再檢查 preempt 模式、Step 3 隔離、IRQ、tuned、AC、vcpupin／emulatorpin、guest；接著使用者重新執行 `step4b_vcpu_fifo.sh apply`（vCPU thread 重建後 tid 會變）

### 過熱降頻計數暴增（使用者確認）
- 4a-2 結束到 4b 開始之間 package throttle 127 → 786（量測期間 786 → 787）
- **使用者已確認過散熱環境**。量測期間沒有明顯增加，4b 結果照常使用；之後的步驟繼續記錄每次 run 前後的計數

## 2026-12-07 — Step 5a 套用（使用者執行 apply + 重開機），重開後檢查（`scripts/after_reboot_check.sh`）
- grubby diff（`configs/backup/grubby_all_{before,after}_step5a_20261207_204536.txt`）：只有 6.19.14 的 args 多了 `preempt=full`，Step 3 參數保留，其他項目沒動
- host：`/proc/cmdline` 有 `preempt=full`；開機訊息 **`Dynamic Preempt: full`**（原本 lazy）；lockdown 仍是 integrity
- Step 3：`isolated=[3-4,6-7] nohz_full=[3-4,6-7]`、irqbalance disabled／inactive、tuned balanced、AC 有接
- VM 20:50 啟動、等 180 秒；vcpupin 0→3、1→6，emulatorpin 1-2；guest cmdline 沒變（3b-1 基礎）、apt timer 停用
- vCPU thread 重建（tid 4225、4226），目前 SCHED_OTHER → 需要重新套用 4b
- **重開後有 4 個 IRQ 在隔離核心上**：iwlwifi queue_4／5／7／8（irq202→3、203→4、205→6、206→7，目前觸發次數 0）
  - Wi-Fi driver 自己把每個佇列的中斷綁到特定 CPU，`irqaffinity=` 開機參數擋不住；Step 3 第一次套用時也是靠 `step3_irq_affinity.sh apply` 移走的
  - → 每次重開機後都要重新執行 `step3_irq_affinity.sh apply`（已加進重開後的步驟）
  - `step3_irq_affinity.sh` 修改：第一次的備份 `irq_affinity_before_step3.txt` 保留不覆蓋，之後的 apply 另存加時間戳的檔案
- 使用者重新套用（20:55）：`step3_irq_affinity.sh apply`（備份 `irq_affinity_before_step3.txt.20261207_205535`）→ 隔離核心上的 IRQ = 0；`step4b_vcpu_fifo.sh apply` → tid 4225／4226 都是 SCHED_FIFO 50（備份 `qemu_threads_sched_before_step4b_20261207_205543.txt`）
- 量測 5a：4b 的全部設定 + host `preempt=full`；`measure_step.sh step5 step5a_preempt_full 8-15`

### Step 5a 結果（`results/step5/step5a_preempt_full`，21:00 起，起始 48°C，stress passed；env/host.txt 確認 `preempt=full`、vCPU FF 50）
| 組別 | SNR (dB) | 排除 overrun 後 (dB) | jitter RMS (µs) | 平均 (µs) | p99 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|---|
| 4b | 53.1 [45.7, 63.1] | 63.1 [59.9, 63.6] | 11.6 | 7.2 [6.7, 7.5] | 16.0 [15.0, 16.8] | 2 [0, 6] | −77.0 / −78.2 / −76.6 |
| **5a** | 55.7 [45.3, 62.9] | 62.1 [59.7, 62.9] | 11.4 | 7.7 [7.3, 8.2] | 17.2 [16.6, 17.8] | 2 [0, 4] | −76.4 / −76.3 / −77.0 |
- **沒有改善**：排除 overrun 後的 SNR 範圍重疊；平均延遲 +0.5 µs、p99 +1.2 µs（範圍只稍微重疊），可能是 full 模式多出搶占檢查點的小開銷
- 解讀：Step 3 之後 CPU 3／6 上只有 vCPU，沒有需要搶占的對象；host 的搶占模式影響的是「別的工作搶 CPU」時的反應時間，所以在這個設定下幾乎沒有作用
- 干擾因素：5a 和 4b 之間 host 重開機、VM 重開（新的 vCPU thread、guest 剛開機 10 分鐘）
- 10 次 overrun（1.5–2.9 ms），間隔是約 1014 樣本的整數倍（3042、5072、7099、8118）→ SMI；前幾次 run 較多（4,4,2,0,0）
- package throttle 重開機後歸零：2 → 5（量測期間 +3）

### Step 5b 準備：guest PREEMPT_RT kernel（尚未執行，等同意）
- guest：Debian 13，BIOS 開機（沒有 Secure Boot），`GRUB_DEFAULT=0`，磁碟剩 17 GB；`linux-image-rt-amd64` 候選版本 6.12.118-1（→ `linux-image-6.12.118+deb13-rt-amd64`）
- `scripts/step5b_guest_rt_kernel.sh apply|revert|status`（只動 guest，經 ssh，guest sudo 免密碼）
  - apply：備份 `/etc/default/grub` → `grub.bak-step5b`（並存一份到 `configs/backup/guest_grub_before_step5b_*.txt`）→ `apt-get install linux-image-rt-amd64` → 用 `scripts/grub_menu_id.py` 從 grub.cfg 找出 RT 項目的 menu id，設 `GRUB_DEFAULT="<submenu id>><entry id>"` → `update-grub` → 重開 guest → status
  - revert：還原 `grub.bak-step5b`（GRUB_DEFAULT=0，一般 kernel）→ `update-grub` → 重開；RT kernel 套件保留（要移除：`apt-get remove linux-image-rt-amd64 linux-image-6.12.118+deb13-rt-amd64`）
  - status：`uname -r/-v`、`/sys/kernel/realtime`、`CONFIG_HZ`、`CONFIG_PREEMPT_RT`
- `grub_menu_id.py` 已用目前 grub.cfg 測過（一般 kernel 的 id 解析正確；RT 尚未安裝時回傳失敗）

## 2026-12-07 — 決定：保留 5a；Step 4a-2／4b／5a 的共同解釋

- **5a 保留**（使用者決定），報告寫成「**沒有可量測的效果**」，並註明 **4b 和 5a 之間 host 重開機、VM 也重開**（新的 vCPU thread、guest 重新開機），兩組不是完全相同的執行環境

### 同一類：「隔離後已經沒有競爭」的優化（4a-2、4b、5a）
| 步驟 | 改了什麼 | 作用的機制 | 結果 |
|---|---|---|---|
| 4a-2 | guest 取樣程式 SCHED_FIFO 80 | 在 guest CPU 上**贏過**其他 guest 工作 | 排除 overrun 後的 SNR、p99 都持平 |
| 4b | host vCPU thread SCHED_FIFO 50 | 在 host CPU 上**贏過**其他 host 工作 | p99 −3.6 µs（小但一致），SNR 持平 |
| 5a | host preempt=full | 讓高優先權工作**更快搶到**正在執行的低優先權工作 | 沒有可量測的效果（p99 +1.2 µs） |

- **共同點**：這三步都是「優先權／搶占」類的機制，只有在**同一顆 CPU 上有其他工作要競爭**時才有作用——決定誰先跑、以及搶到 CPU 要多快
- **為什麼沒有作用**：前面的步驟已經把競爭對象移走了
  - host：Step 3（isolcpus／nohz_full／rcu_nocbs＋IRQ 移走）之後，CPU 3／6 上除了 vCPU 只剩 per-CPU kernel thread；量測期間 vCPU 在 host run queue 的等待 = 0 ms
  - guest：3b-1（`taskset -c 1`）之後，guest CPU1 上幾乎只有取樣程式（其他 thread 每秒 < 0.2 ms）
  - 沒有對手，就沒有東西可以「贏過」或「搶走」→ 優先權和搶占模式不改變任何排程決策
- 4b 剩下的小改善（p99 約 −3.6 µs）不是因為贏過了別人，推測是 host 從 HLT 叫醒 FIFO thread 的路徑較短（未驗證）
- **剩下的誤差來源也不是排程問題**：overrun 由 SMI（韌體，OS 看不到）造成，排程優先權對它無效
- **簡報重點**：「隔離（移走競爭）」和「優先權（贏過競爭）」是兩種互補的手段。隔離做得夠徹底時，優先權類的優化就變成保險，而不是主要效果。在有共用 CPU 的情況（例如 Step 1 對照組：vCPU 和 stress 綁同一核心）下，FIFO 才會有明顯效果——如果時間允許，可以補一組「沒有隔離 + FIFO」的對照來證明這一點

## 2026-12-07 — Step 5b 套用：guest PREEMPT_RT kernel（`step5b_guest_rt_kernel.sh apply`）
- 安裝 `linux-image-rt-amd64` 6.12.118-1（`linux-image-6.12.118+deb13-rt-amd64`）；`GRUB_DEFAULT="gnulinux-advanced-b1088dec-…>gnulinux-6.12.118+deb13-rt-amd64-advanced-b1088dec-…"`
- guest 重開後：`uname -v` = `#1 SMP PREEMPT_RT Debian 6.12.118-1`、`/sys/kernel/realtime=1`、`CONFIG_PREEMPT_RT=y`、**`CONFIG_HZ=250`**（和一般 kernel 相同，tick 頻率不是變數）；guest cmdline 其他參數沒變
- 一般 kernel 仍安裝，revert 會回到它
- host 的 vCPU thread 不受 guest 重開影響（tid 4225／4226 仍是 SCHED_FIFO 50），量測前再確認一次

### Step 5b 結果（`results/step5/step5b_guest_rt`，起始 51°C，stress passed；量測前確認 vCPU FF 50、guest `PREEMPT_RT`、`realtime=1`、隔離核心 IRQ = 0）
| 組別 | SNR (dB) | 排除 overrun 後 (dB) | jitter RMS (µs) | 平均 (µs) | p99 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|---|
| 5a | 55.7 [45.3, 62.9] | 62.1 [59.7, 62.9] | 11.4 | 7.7 [7.3, 8.2] | 17.2 [16.6, 17.8] | 2 [0, 4] | −76.4 / −76.3 / −77.0 |
| **5b** | 49.8 [42.0, 60.9] | 62.5 [57.0, 63.3] | 16.6 | 7.6 [7.4, 7.9] | 17.5 [16.8, 18.2] | 2 [0, 3] | **−83.9 / −83.8 / −85.4** |
- SNR、排除 overrun 後的 SNR、平均延遲、p99 都持平（範圍重疊）；SNR 中位數較低是 overrun 造成（9 次，間隔 4056、5072、7099… → SMI）
- **唯一明顯的差異：213／287／463 Hz 小峰下降約 7–8 dB**，5 次都在 −80.7 到 −89.0 dB，和 5a（−73.9 到 −77.5）**沒有重疊**
  - 推測（未驗證）：PREEMPT_RT 把 tick 帶出的 softirq 工作移到 thread（`ktimers/1`、`ksoftirqd/1`），FIFO 80 的取樣程式可以搶先執行，tick 對喚醒時間的 250 Hz 調變因此變弱
  - guest 逐 thread 紀錄：guest CPU1 上 `ksoftirqd/1` 每秒約 0.5 ms、`ktimers/1` 約 0.08 ms，事件秒和一般秒相同（ratio 約 1）→ 不是停頓的原因
- 歸類：效果只在頻譜（週期性干擾），不在延遲或 SNR；也屬於「隔離後競爭很少」的情況，但 PREEMPT_RT 還多了「把 kernel 工作變成可被搶占的 thread」這個作用，所以在小峰上看得到效果
- package throttle 34 → 34（量測期間沒增加）

### Step 6 準備：host CPU 6（及 3）的 C-state 與頻率（目前狀態，唯讀檢查）
- cpuidle（CPU 6）：POLL、C1E（1 µs）、C6（140 µs）、**C10（退出延遲 310 µs）**。開機以來 CPU 6 大部分閒置時間在 C10
- 頻率：intel_pstate active、governor powersave、EPP balance_performance、400 MHz–4.5 GHz、base 1.2 GHz、turbo 開
- KVM halt polling：`halt_poll_ns=200000`（vCPU HLT 後 host 先忙等最多 200 µs 才真的閒置）

## 2026-12-07 — Step 6 準備（使用者選：C-state (a)、頻率 (a)、tuned 維持 balanced）
- `scripts/step6_cstate_freq.sh apply|revert|status`（執行中修改 sysfs，重開機也會還原）
  - C-state：CPU 3,4,6,7 關閉退出延遲 > 1 µs 的狀態（state2 C6 140 µs、state3 C10 310 µs）；保留 POLL、C1E
  - 頻率：CPU 3、6 的 `scaling_min_freq` = `scaling_max_freq`（4.5 GHz；HWP min = max，turbo 開）；governor powersave、EPP balance_performance、tuned balanced 都不改
  - apply 前把所有會改到的值存到 `configs/backup/step6_before_<時間>.txt`；revert 從最新的備份寫回
- `measure_step.sh` 的 env/host.txt 新增：CPU 3,4,6,7 的 cpuidle 狀態、CPU 3、6 的頻率設定；`monitor_host.py` 每秒新增 CPU 3、6 的 `scaling_cur_freq`（mhz 欄位）
- 套用前 package throttle = 80（5b 量測期間 34 → 34，之後閒置時增加；原因未知）
- 判斷規則（使用者要求）：如果量測期間降頻明顯增加，結果中標註，並評估改成「關 turbo、固定較低頻率」重量

## 2026-12-07 — Step 6 套用（使用者執行 apply）並量測
- 確認：CPU 3,4,6,7 的 C6、C10 disable=1，POLL、C1E 保留；CPU 3、6 min = max = 4.5 GHz（cur 4.5 GHz）；no_turbo=0；tuned balanced；備份 `configs/backup/step6_before_*.txt`（原值全部是 0／400000）
- 累加狀態確認：vCPU FF 50（tid 4225／4226）、隔離核心 IRQ = 0、guest PREEMPT_RT、`realtime=1`
- 量測：5b 的全部設定 + Step 6；`measure_step.sh step6 step6_cstate_freq 8-15`；套用時 package throttle = 80

### Step 6 結果（`results/step6/step6_cstate_freq`，起始 56°C，stress passed；env/host.txt 確認 CPU 3、6 C6／C10 關、min = max = 4.5 GHz）
| 組別 | SNR (dB) | 排除 overrun 後 (dB) | jitter RMS (µs) | 平均 (µs) | p99 (µs) | overrun／分鐘 | 213 / 287 / 463 Hz (dB) |
|---|---|---|---|---|---|---|---|
| 5b | 49.8 [42.0, 60.9] | 62.5 [57.0, 63.3] | 16.6 | 7.6 [7.4, 7.9] | 17.5 [16.8, 18.2] | 2 [0, 3] | −83.9 / −83.8 / −85.4 |
| **6** | 48.8 [45.2, 62.7] | 62.7 [58.6, 63.6] | 14.2 | 7.5 [6.1, 8.8] | 16.1 [14.9, 18.6] | 2 [0, 7] | −79.8 / −81.1 / −80.9 |
- **降頻**：package throttle 80 → 80、CPU 3／6 core throttle 0 → 0；monitor 每秒記錄的 CPU 3、6 頻率 343 秒全部 = 4500 MHz → **量測期間沒有降頻**，不需要改成「關 turbo、固定較低頻率」重量
  - 溫度 70–75°C，和前面各步相同（P-core 平均頻率 2.5–2.9 GHz 是 CPU 0–7 的平均）
- **沒有可量測的效果**：排除 overrun 後的 SNR、平均延遲持平；p99 中位數 −1.4 µs，但範圍重疊（r04、r05 是 15.4、14.9 µs，r01 18.6 µs）
- 小峰比 5b 回升約 3–4 dB，但範圍部分重疊（5b −80.7 到 −89.0；6 −77.5 到 −85.7），仍比 Step 0–5a 低
- 12 次 overrun（1.1–3.1 ms），r01 就有 7 次，間隔 2027、4057、6086、7101、8116… → SMI；「前幾次較多」再次出現（7,2,3,0,0）
- 解讀（推測）：KVM halt polling（200 µs）讓 vCPU 閒置後 host CPU 先忙等，加上取樣週期只有 1 ms，CPU 6 原本就很少進入 C10 後還要被立即叫醒的情況；固定頻率在沒有降頻、隔離良好的情況下也沒有額外好處。這一步也可以歸進「前面步驟已經解決了它要處理的問題」那一類

## 2026-12-07 — Step 0–6 完成：簡報圖表與總結

### 圖表（`scripts/make_figures.py`，`.venv`；輸入 `results/runs_long.csv`）
- `results/figures/steps_overview.png`：2×2（SNR、排除 overrun 後的 SNR、p99、每分鐘 overrun），箱形 + 每次 run 的點
- 個別大圖：`steps_snr.png`、`steps_snr_excl.png`、`steps_p99.png`、`steps_overruns.png`
- `steps_spurs.png`：213／287／463 Hz 中位數折線 + 最小～最大色帶
- 每個步驟用該條件的所有 run（Step 0、1：兩輪共 10 次；Step 2：第二輪）；3b-2 以灰色標示「反效果，未納入累加」；Step 1 對照組不在圖上（另在表中）

### 總結（中位數）
| 步驟 | SNR | 排除 overrun 後 | p99 (µs) | 平均 (µs) | overrun／分鐘 | 主要結論 |
|---|---|---|---|---|---|---|
| 0 基準 | 46.0 | 52.7 | 98.7 | 73.0 | 4 | |
| 1 vCPU pin | 42.6 | 50.9 | 69.4 | 58.3 | 9 | p99 改善，但 overrun 變多（host 雜務搶 pinned vCPU） |
| 2 emulator pin | 42.6 | 51.8 | 66.3 | 57.9 | 10 | 沒有效果（量測中沒有 I/O） |
| **3 host 隔離** | 47.8 | **60.4** | 68.9 | 61.1 | 3 | **最大的單步改善**：vCPU 等待 → 0，排除後 SNR +8.6 dB |
| **3b-1 guest taskset** | 54.2 | **63.3** | 69.6 | 60.9 | 2 | guest 內移開 CPU0 的雜務；jitter RMS 22 → 9 µs |
| 3b-2 guest nohz_full | 43.0 | 43.9 | 159.6 | — | 2 | **反效果**（未累加） |
| **4a-1 timer slack** | 57.0 | 63.1 | **19.7** | **10.9** | 1 | 延遲整體 −50 µs，SNR 持平 |
| 4a-2 guest FIFO | 60.1 | 61.3 | 19.6 | 10.5 | 1 | 沒有競爭 → 沒有效果 |
| 4b vCPU FIFO | 53.1 | 63.1 | 16.0 | 7.2 | 2 | p99 −3.6 µs（小但一致） |
| 5a preempt=full | 55.7 | 62.1 | 17.2 | 7.7 | 2 | 沒有可量測的效果（host、VM 重開過） |
| 5b guest RT | 49.8 | 62.5 | 17.5 | 7.6 | 2 | 小峰 −7 dB，其他持平 |
| 6 C-state／頻率 | 48.8 | 62.7 | 16.1 | 7.5 | 2 | 沒有可量測的效果，量測中沒有降頻 |
- 從 Step 3 起，剩下的 overrun 都是 SMI（韌體），每分鐘 0–7 次，決定了「全部樣本 SNR」的分散程度；軟體優化的效果要看「排除 overrun 後的 SNR」和 p99
- 有效的三步：**host 隔離（Step 3）**、**guest 內把取樣程式移出 CPU0（3b-1）**、**timer slack（4a-1）**；其他步驟在隔離後已經沒有可處理的對象

### 目前系統狀態（全部 Step 0–6 都套用中）
- host：開機參數 Step 3 + `preempt=full`（6.19.14 項目）；irqbalance 關；IRQ 移到 0,5,16,17；vCPU FIFO 50（tid 4225／4226）；CPU 3,4,6,7 C6／C10 關；CPU 3、6 min = max = 4.5 GHz
- guest：PREEMPT_RT kernel 預設開機；開機參數未改；取樣程式以 `GUEST_WRAP`（FIFO 80、taskset -c 1、slack 1 ns）執行
- 還原順序（反向）：`step6_cstate_freq.sh revert` → `step5b_guest_rt_kernel.sh revert` → `step5a_preempt_full.sh revert` → `step4b_vcpu_fifo.sh revert` → `step3_irq_affinity.sh revert` → `step3_host_isolation.sh revert` → 重開機 → Step 1／2 的 pinning 用 `configs/domain/rt-guest_step0.xml` 還原

## 2026-12-07 — Native 基準（使用者要求；保留 Step 0–5，之後還原 Step 6）
- `scripts/measure_native.sh`：B 的 sampler 直接在 host 執行，固定在隔離的 **CPU 7**，SCHED_FIFO 80、timer slack 1 ns（同 4a-1 的 wrapper），同樣 stress（8-15），5 次 × 60 秒；輸出 `results/step_native/native_baseline/`（aggregate 會一起收進總表）
  - FIFO 需要 sudo（host `ulimit -r` = 0），由使用者在自己的終端機執行；`sudo chrt -f 80 setpriv --reuid=<自己>` 後以自己的身分執行 collect.py
  - sampler 在 host 用同樣的指令編譯（`cc -O2 -std=c11 -Wall -Wextra -Wpedantic sampler.c -lm`，GCC 15.2.1；guest 是 Debian 的 GCC），sampler.c 的 sha256 和 guest 相同（c8600059…）
  - 用 `.venv` 的 Python（host 沒有 numpy）；試跑 3 秒（沒有 FIFO）流程正常
  - 條件差異：CPU 7 是 vCPU1（CPU 6）的 HT sibling；量測時 VM 仍在執行但閒置；Step 6 仍套用中（CPU 7 的 C6／C10 關；頻率只固定 3、6，但同一個 core 的 HWP 要求取較高者）
- `make_figures.py`：有 native 資料時，在 SNR／排除後 SNR／p99／overrun 四張圖畫 Native 中位數虛線

### Native 結果（使用者執行，21:30–21:36，起始 52°C，stress passed；5 次 metadata 都是 affinity=[7] scheduler=1 priority=80）
| 條件 | SNR (dB) | 排除 overrun 後 (dB) | 平均 (µs) | p99 (µs) | overrun／分鐘 |
|---|---|---|---|---|---|
| Native（host CPU 7） | 47.8 [41.9, 72.3] | **72.3 [72.3, 72.7]** | 3.6 [3.6, 4.1] | **8.4 [8.4, 8.8]** | 3 [0, 6] |
| VM 最佳（3b-1～6） | 49.8～60.1 | 61.3～63.3 | 7.2～10.9 | 16.0～19.7 | 1～2 |
- **Native 也有 overrun（共 14 次，1.9–3.6 ms），間隔一樣是約 1014 樣本的整數倍**（3042、6087、8116、13192、19278）→ SMI 不是虛擬化造成的，實體機上同樣存在；也證明 1014 樣本的週期和 VM 無關
- 沒有 SMI 的 r05：SNR 72.3 dB，最大延遲 25.7 µs
- VM 和 Native 的差距（排除 overrun 後）：約 9–11 dB、p99 約 2 倍（16 vs 8.4 µs）→ 這是虛擬化本身（VM exit、vCPU 喚醒、kvm-clock）留下的成本
- 注意：temps.csv 的 cpu7_kHz 一直是 400000，sysfs 在 CPU 閒置時回報的值不可靠，不代表實際頻率
- 圖：總覽與個別圖加上 Native 中位數虛線（`results/figures/`）
- **Step 6 已還原**（使用者執行 `step6_cstate_freq.sh revert`）：CPU 3,4,6,7 的 C6／C10 重新啟用；CPU 3、6 min 回到 400 MHz。目前狀態 = Step 0–5b 套用中

## 2026-12-09 — 硬體驗證（FT232H + MCP3008）的安裝與準備（硬體未接，不做硬體測試）
- 狀態：host 在使用者要求前已重開機（uptime 6 分鐘，cmdline 仍有 Step 3 + preempt=full）；VM 原本關機，14:31 由我啟動（guest 仍是 PREEMPT_RT kernel）。**重開機後 Step 3 的 IRQ 移動和 4b 的 vCPU FIFO 尚未重新套用**，量測前要執行 `step3_irq_affinity.sh apply`、`step4b_vcpu_fifo.sh apply`
- partB 硬體模式需求（`HARDWARE.md`、`requirements-hardware.txt`、`collect.py --mode hardware`）：
  - Python 3.10+、venv、`pyftdi>=0.55,<1`（相依 pyusb、pyserial）、numpy、matplotlib、libusb-1.0
  - udev 權限讓一般使用者存取 FTDI 裝置；多個 FTDI 時用 `--url` 指定序號（預設 `ftdi://ftdi:232h/1`）
  - SPI mode 0、`--spi-hz` 10 kHz～1 MHz（預設 500 kHz）、`--channel`（預設 0）；建議從 100 samples/s、500 kHz 開始
  - VM 需要 USB passthrough；要記錄 host controller、USB bus、passthrough 方式
- **guest（已完成，guest sudo）**：
  - apt：`libusb-1.0-0 usbutils python3-venv python3-usb python3-serial`（pyftdi 沒有 Debian 套件）
  - venv：`~/partB/B_measurement_toolkit/.venv`（`--system-site-packages`，沿用 apt 的 numpy／matplotlib／pyusb）+ pip `pyftdi 0.57.2`；沒有用 `--break-system-packages`
  - udev：`/etc/udev/rules.d/70-ftdi-ft232h.rules`（新檔，`GROUP="plugdev", MODE="0660"`），`usermod -aG plugdev rt`
  - 還原：刪除 rules 檔、`gpasswd -d rt plugdev`、刪除 `.venv`、`apt-get remove` 上述套件
  - 硬體模式要用 `.venv/bin/python collect.py --mode hardware ...`（系統 python3 沒有 pyftdi）
- **host**：
  - 專案 `.venv` 已 pip 安裝 `pyftdi 0.57.2`、`pyusb 1.3.1`、`pyserial 3.5`（不用 sudo）；`libusb1`、`usbutils` 原本就已安裝
  - 待使用者（sudo）：`dnf install python3-pyftdi python3-pyusb python3-pyserial`；udev 規則 `configs/udev/70-ftdi-ft232h.rules`（`TAG+="uaccess"`，給本機登入的使用者，不用加群組、不用重新登入）
- `scripts/usb_passthrough.sh attach|detach|status`（未執行）：`virsh attach-device/detach-device --live`，XML `configs/udev/hostdev_ft232h.xml`（依 VID 0x0403／PID 0x6014）；attach 前檢查 host 上只有一個 FT232H，並把 `lsusb -t` 存到 results/；不持久，VM 重開後要重新 attach
- docs/：MCP3008 datasheet、pyftdi 文件 7 頁（HTML）、離線 wheels 與 Fedora RPM（`docs/README.md`）；**FT232H datasheet 下載失敗**（ftdichip.com 回 403，其他鏡像 404）
- 離線測試：用 `unshare -rn`（沒有網路的 network namespace，只有 lo）在 host `.venv` 和 guest `.venv` 都能 `import pyftdi.spi`，libusb backend 可用
- 使用者執行 host sudo（14:36）：
  - `dnf install python3-pyftdi python3-pyusb python3-pyserial` = **dnf transaction 26**（3 個套件：pyftdi 0.56.0、pyusb 1.3.1、pyserial 3.5）。還原：`sudo dnf history undo 26`
  - udev 規則已安裝到 `/etc/udev/rules.d/70-ftdi-ft232h.rules`，和 `configs/udev/` 的版本完全相同；`udevadm verify` 通過
  - 離線（`unshare -rn`）用系統 `/usr/bin/python3` import pyftdi 0.56.0 成功，libusb backend 可用
  - uaccess 權限要等 FT232H 接上才能實際確認（`ls -l /dev/bus/usb/<bus>/<dev>` 和 `getfacl` 應顯示 momo）

## 2026-12-10 — 硬體驗證：使用者在 host 上的驗證、時鐘問題、量測準備
- 使用者在 host 上驗證了 FT232H + MCP3008：CH0 接 GND 讀到 0，接 3.3 V 讀到 1023。函數產生器設定 37 Hz、2 Vpp、offset 1.65 V、High-Z，2 秒測試的最小值 204（0.66 V）、最大值 821（2.65 V）、平均 512（1.65 V），符合預期
- **函數產生器注意事項**：切換到 High-Z 時，面板數值會自動變成兩倍（實際輸出不變），所以要重新輸入 2 Vpp 和 1.65 V
- 可行性測試（1 kHz，SPI 500 kHz，不加 stress，非 FIFO）：
  - host：每次 SPI 讀取的 USB 來回 p50 為 121 µs，p99 為 144 µs
  - guest（passthrough）：p50 為 293 µs，p99 為 421 µs；1 kHz 可行
  - 波形 THD 為 −63 dB，沒有削頂；rt 的 plugdev 權限在 guest 裡生效（`/dev/bus/usb/001/002 root:plugdev 0660`）
- **發現 host 時鐘問題**：
  - 同一台產生器，host 量到 40.36 Hz，guest 量到 37.00 Hz
  - 原因：這次開機 systemd 因「RTC in local TZ」把系統時間加了 480 分鐘，chrony 沒有直接校正（step），而是用最大速率 83333 ppm 調整（slew），使 host 的 `CLOCK_MONOTONIC` 慢了 8.33%（37 / 0.9167 = 40.36）
  - 佐證：guest−host 時間差 20 秒內漂移了 1.85 s；`chronyc tracking` 顯示系統時間比 NTP 快 28638 s
  - guest（kvm-clock）不受影響
  - 之前的軟體實驗都不受影響：每次 run 的 guest−host 漂移都在 ±800 ppm 內（大多 < 60 ppm），遠小於 83333 ppm
  - 修正：`sudo chronyc makestep`（只跳 CLOCK_REALTIME；slew 停止後 MONOTONIC 的速率恢復正常）。`run_hw_all.sh` 的開跑檢查會擋下與 NTP 差超過 0.5 s 的情況
- 新增與修改的腳本（修改前備份在 `configs/backup/*.before_hw`）：
  - `scripts/hw_metrics.py`：從資料估計頻率 f_est；計算 B 的 SNR（用設定的頻率）、用 f_est 算的 SNR、用實際時間算的 SNR（≈ ADC + 產生器的上限）、排除 SMI 的 SNR、USB 來回時間分布
  - `measure_step.sh` 和 `measure_native.sh` 加入 `HW=1`
  - `scripts/run_hw_all.sh`：依序量測 native_hw、hw_best、hw_best_noemupin（emulatorpin 0-17）、hw_step0、sw_step0（Step 0 等效：vcpupin／emulatorpin 0-17 --live，關閉 vCPU FIFO，不加 guest wrap，stress 不綁核）；結束時用 trap 還原
  - 注意：hw_step0 的 host 仍有 Step 3 的開機參數和 preempt=full，guest 仍是 RT kernel，所以和原本的 Step 0 不完全相同；因此同一輪也量了軟體模式的 sw_step0 作為同條件的對照
- 量測前狀態：開機後 IRQ（4 個 iwlwifi 中斷在 RT 核心上）和 4b 尚未重新套用；AC 沒有插電
- 2026-12-09 16:53 和 16:56：`run_hw_all.sh` 兩次都在開跑前的檢查停下，訊息是 "vCPU FIFO not set"，但兩個 vCPU 實際上都是 SCHED_FIFO 50
  - 原因：`set -o pipefail` 加上 `status | grep -q`，grep 找到符合的行就提早結束，status 被 SIGPIPE 中斷（rc 141），整條管線因此判定失敗
  - 同樣的寫法也出現在 `run_hw_all.sh` 的 attach 判斷，以及 `usb_passthrough.sh` 的 `attached()`；後者在 attach 之後會誤判成「沒有 attach」
  - 修正：先把輸出存進變數，再用 grep 比對；FIFO 檢查改成兩個 vCPU 都必須是 FIFO。修改前備份在 `configs/backup/*.before_pipefail_fix`
  - 不用 sudo 模擬開跑前的檢查，通過（時鐘、AC、IRQ 0 個、FIFO 2 個、FT232H 在 host）
  - 那兩次中止都沒有開始量測；trap 只重新套用了相同的綁核和 FIFO，系統狀態沒有改變

## 2026-12-09 — 硬體驗證量測結果（`run_hw_all.sh` 16:57–17:30，FT232H + MCP3008，1 kHz，SPI 500 kHz，37 Hz、2 Vpp）
- 品質檢查：
  - 5 個條件 × 5 次全部完成；stress-ng 都 passed；沒有讀到 0 或 1023（讀值範圍 203–821）
  - f_est 在 36.998–37.000 Hz（`chronyc makestep` 後時鐘正常）
  - 量測期間 throttle 沒有增加；條件之間的空檔增加了兩次（58→792、792→924），不在量測時間內
  - 結束後已還原：vcpupin 3／6、emulatorpin 1-2、vCPU FIFO 50、FT232H 交還 host
- **啟動假象**：每次 run 的第 0 個樣本，USB 讀取都卡住 16–17.6 ms（25 次中 25 次，接著約 16 個補追樣本）
  - B 的 collect.py 在 warmup 讀取後等 100 ms 才開始，第一次讀取會碰到 FTDI 的 latency timer（預設 16 ms）
  - 屬於 B 工具的問題，不是排程抖動；`overrun_events` 每次 run 都因此多算 1 次
- **產生器頻率漂移**：native 是第一個量的條件，產生器頻率在 5 次 run 之間從 36.99885 Hz 升到 36.99991 Hz；B 的 SNR 用固定 37 Hz 做 60 s 擬合，所以只有 15–23 dB，不能直接用
- `hw_metrics.py` 新增欄位（v1 備份在 `configs/backup/hw_metrics.py.v1`）：
  - `snr_blk_db`：每 10 s 一段，每段重新擬合頻率，排除 overrun 區段，用名目時間，取各段的中位數
  - `snr_blk_mid_db`：同上，但用實際時間（讀取區間的中點）
  - `ap_sigma_us`：取樣時間 proxy 的標準差
  - `pred_ap_snr_db`：由 ap_sigma 推算的 SNR
  - `stall16_count`：讀取超過 8 ms 的次數

| 條件（中位數，n=5） | 喚醒 p99 µs | USB 讀取 p50／p99／p99.9 µs | overrun（扣除啟動假象） | SNR 10 s 段 dB | SNR 實際時間 dB | B 原始 SNR |
|---|---|---|---|---|---|---|
| native_hw（host CPU 7 FIFO 80） | 7.4 | 124／142／157 | 2 | 52.2 | 54.3 | 22.9 |
| hw_best（Step 0–5b） | 21.5 | 223／277／426 | 1 | 49.5 | 51.1 | 22.3 |
| hw_best_noemupin（Step 2 關） | 24.2 | 226／340／515 | 6 | 48.4 | 49.7 | 14.8 |
| hw_step0（不綁核 + stress） | 79.5 | 283／475／635 | 10 | 49.7 | 46.2 | 17.5 |

軟體模式（同條件）：

| 條件 | 喚醒 p99 µs | overrun | SNR 排除 SMI dB |
|---|---|---|---|
| native_baseline | 8.4 | 3 | 72.3 |
| step5b_guest_rt | 17.5 | 2 | 62.5 |
| sw_step0（同一輪量測） | 76.6 | 60 | 61.3 |

- **喚醒抖動和軟體模式一致**：同條件的 p99 只差 1–4 µs（native 7.4 vs 8.4、best 21.5 vs 17.5、step0 79.5 vs 76.6）。優化對 timer 喚醒的效果在硬體模式下同樣成立
- **USB passthrough 的額外成本**（hw_best 對 native_hw）：
  - 讀取來回時間 p50 +99 µs、p99 +135 µs、p99.9 +269 µs
  - 尾端寬度（p99−p50）從 18 µs 變成 54 µs
  - 沒有優化時（hw_step0），p99−p50 達到 191 µs
  - 用 SNR 反推有效取樣時間抖動（以 native 實際時間的 54.3 dB 當作 ADC + 產生器上限）：native 約 6.5 µs rms、VM best 約 11.8 µs rms，也就是 VM + passthrough 額外增加約 10 µs rms
- **SNR 上限**：10-bit ADC 在 2 Vpp 輸入下的理想值是 57.6 dB；實測上限約 54 dB（ADC 非理想 + 產生器雜訊）
  - 37 Hz 時，10–25 µs 的抖動只對應 45–55 dB，和上限重疊。所以 hw_best（49.5）和 hw_step0（49.7）的 SNR 分不出差別，只有時間指標分得出來
  - 要讓 SNR 也看出差異，需要提高訊號頻率（例如 300–450 Hz：σ = 12 µs 時約 30 dB，遠低於上限）
- **Step 2 在硬體模式**：關閉後 USB 讀取 p99 +63 µs、p99.9 +89 µs、ap_sigma 從 14.1 變成 18.3 µs、喚醒 p99 +2.7 µs、overrun 從 1 變成 6、SNR −1.1 dB
  - 方向都一致是變差，但 n=5 的 Mann-Whitney 檢定都不顯著（read p99 p=0.095，其他 p ≥ 0.15）
  - 結論：傾向有效（軟體模式下完全沒有效果），但需要更多次 run 才能確認
  - 注意：「關閉」用的是 emulatorpin 0-17，可能把 emulator 排到隔離核心上
- 「前 1–2 次 run overrun 較多」：這次的資料不支持（例如 hw_best 依序是 10、1、2、17、2）
- 給 B 的建議：
  1. collect.py 開始前多做幾次讀取，或丟掉開頭的補追樣本，或調整 latency timer
  2. 硬體模式的 SNR 改用估計頻率，或分段擬合
  3. 想用 SNR 看出 jitter，要提高訊號頻率

## 2026-12-09 — 準備 400 Hz 高頻量測（使用者正在改硬體：產生器 400 Hz，RC 電容 0.47 µF 換成 0.1 µF，fc ≈ 1.6 kHz）
- 目的：37 Hz 時，抖動對 SNR 的影響被 ADC 上限蓋住；改成 400 Hz，同樣的 σ_t 會讓 SNR 低約 20.7 dB，掉到上限以下
- `run_hw_all.sh`（修改前備份 `configs/backup/run_hw_all.sh.before_tone`）：
  - 加入 `TONE`（預設 37）；TONE 不是 37 時，label 會加上 `_${TONE}hz`
  - 開跑前在 host 錄 3 s 檢查產生器頻率，和 TONE 差超過 1% 就停止
  - native 改到最後才量：先把 FT232H 交還 host，並還原綁核和 FIFO
- `hw_metrics.py`（v2 備份）：
  - 新增 `late_sigma_us`（排除 overrun 區段後，喚醒延遲的標準差）和 `pred_late_snr_db` = −20·log10(2πfσ_t)；與既有的 `ap_sigma_us`／`pred_ap_snr_db` 一起和實測的 `snr_blk_db` 比較
  - 短錄音改用單一分段
- 37 Hz 的對照數據：σ_t（喚醒）native 3.9、best 6.2、step0 8.9 µs；σ（讀取區間中點）7.2、14.1、25.5 µs
- 空跑開跑前檢查：17:38 時產生器正在改（3 s 錄音只有直流 227–260），頻率檢查正確擋下；chrony 與 NTP 的差 < 1 ms
- 17:39 波形檢查（host，10 s，不開 FIFO），頻率 399.99 Hz 正確，**但振幅和直流都不對**：
  - 擬合振幅約 51 codes（約 0.33 Vpp），預期約 300 codes（2 Vpp × 0.97）
  - 直流從 code 271 單調下降到 195（10 s，τ 約 25 s），17:40 再量時降到 184；預期固定在 512（1.65 V）
  - 直流像電容在放電、沒有被產生器的 offset 固定住，振幅也只剩約 1/6 → 懷疑訊號路徑斷開或接成 AC 耦合（0.1 µF 串聯在訊號線上，而不是接到 GND），或產生器輸出／offset 設定有誤
  - 10 s 分段 SNR 23.8 dB，資料不能用；**沒有開始正式量測**
- `run_hw_all.sh` 開跑前檢查新增訊號準位檢查：直流 code 462–562、振幅 240–340、前後半段直流差 ≤ 10；不符合就停止
- 17:43 電容接法修正後重新檢查：直流 code 512、振幅 297 codes（1.89 Vpp，RC 衰減後約 0.94）、沒有漂移、400.00 Hz；開跑前檢查通過
- **400 Hz 的分析方法修正**（`hw_metrics.py`，v3 備份）：
  - 10 s 分段 SNR 只有 20.5 dB；但不加 stress 的試錄中，分段越短 SNR 越高（1 s 32.5、0.2 s 38.6、0.05 s 40.6 dB）→ 主要是產生器和電腦時鐘之間緩慢的相對漂移（ppm 等級，數秒內數十 µs），不是排程抖動。400 Hz 的相位誤差是 37 Hz 的 11 倍
  - 新增 0.2 s 分段的 `snr_s02_db`，σ 也在每個 0.2 s 段內去除線性趨勢後才計算（`late_sigma_s02_us`、`ap_sigma_s02_us`、`pred_*_s02_db`）
  - **發現 B 的 `sine_metrics` 在 400 Hz／1 kHz 會高估**：2～5 次諧波折疊到接近 200、400、0 Hz，但合併容差只有 fs·1e-10。頻率估計為 399.9996 時會多出幾乎重疊的擬合項，在短分段中把相位漂移一起擬合掉（0.2 s 分段的 SNR 從 38.5 變成 53.2 dB）
  - 改用 `sine_snr`：相同的模型和 SNR 定義，但諧波在 1/(2T) 內就合併
  - 驗證：37 Hz（全段和 0.2 s 段）和 B 的結果到小數 4 位都相同；400 Hz 頻率剛好是 400.0 時也和 B 相同（38.5）
  - 37 Hz 的 4 組 hw_metrics 重新產生後，既有欄位完全沒有變化
  - `snr_b_db` 仍然是 B 原本的函式
  - **要告訴 B**：硬體模式用估計頻率，或 tone/fs 接近有理數比時，sine_metrics 的諧波合併容差要放寬
- 試錄（host，不開 FIFO，沒有 stress）：0.2 s SNR 38.5 dB，預測 37.2（σ_t 喚醒 5.49 µs）／35.2（σ 讀取中點 6.90 µs）

## 2026-12-09 — 400 Hz 高頻量測結果（`TONE=400 ONLY=2,4,1 run_hw_all.sh`，17:46–18:05）
- 品質檢查：
  - 3 組 × 5 次全部完成；stress passed；讀值 212–813，沒有碰到上下限
  - 量測期間 throttle 只在 native 增加 1 次
  - 結束後已還原：FIFO、vcpupin 3／6、FT232H 交還 host
- VM 的 f_est 在 399.989–399.991 Hz，每次 run 穩定上升約 0.3 mHz（產生器升溫）
- native 的 f_est 跳動 ±0.02 Hz（約 60 ppm）：host 時鐘在 makestep 後仍在重新調整頻率（chrony 18:02–18:04 換了來源，並偵測到 falseticker）。0.2 s 分段可以去除這種緩慢漂移，但 native 的 60 s 全段指標不能用
- 0.2 s 分段指標（中位數 [範圍]，n=5）：

| 條件 | SNR 實測 dB | 預測（σ_t 喚醒） | 預測（σ 讀取中點） | σ_t 喚醒 µs | σ 讀取中點 µs | 喚醒 p99 µs | overrun | USB p99 µs |
|---|---|---|---|---|---|---|---|---|
| native 400 Hz | 42.1 [38.0–43.1] | 40.6 | 36.3 | 3.7 | 6.1 | 7.8 | 1 | 143 |
| VM 最佳設定 400 Hz | 37.8 [36.9–38.6] | 35.9 | 31.2 | 6.4 | 11.0 | 22.8 | 5 | 276 |
| VM Step 0 400 Hz | 36.6 [35.0–37.5] | 34.2 | 26.2 | 7.8 | 19.4 | 83.0 | 20 | 502 |
| native 37 Hz | 55.3 | 60.8 | 56.7 | 3.9 | 6.3 | 7.4 | 3 | 142 |
| VM 最佳設定 37 Hz | 50.8 | 57.0 | 50.4 | 6.1 | 13.0 | 21.5 | 2 | 277 |
| VM Step 0 37 Hz | 51.5 | 53.9 | 46.2 | 8.7 | 21.0 | 79.5 | 11 | 475 |

- 400 Hz 的 ADC 量化上限：振幅 297 codes → 57.2 dB
- **與理論比較**：
  - 用喚醒 σ_t 預測，三組都比實測低 1.5–2.4 dB；用讀取區間中點預測則低 5.8–10.4 dB
  - 由實測 SNR 反推（扣除 57.2 dB 量化雜訊）的有效 σ 是 3.1／5.1／5.9 µs，三組都約等於 0.75–0.83 × σ_t 喚醒
  - 解讀：ADC 的取樣時間點跟著「喚醒時間 + 大致固定的 USB OUT 延遲」走；USB 回程（讀取的後半段）的變動不影響取樣
  - passthrough 讓讀取來回時間增加（p99 143 → 276 µs），但這部分幾乎沒有轉成取樣時間的抖動
  - 0.75–0.83 的比例可能是因為 Python 的 time.monotonic_ns() 本身的呼叫抖動有算進 σ_t，但不影響 ADC
- **400 Hz 下 SNR 能反映抖動**（37 Hz 下則被 ADC 上限蓋住，最佳設定 50.8 vs Step 0 51.5 分不出來）：
  - native 對 VM 最佳設定：−4.3 dB（p=0.032）
  - VM 最佳設定對 VM Step 0：+1.2 dB（p=0.056，邊緣顯著）
  - 優化讓 σ_t 從 7.8 降到 6.4 µs，但喚醒 p99（83 → 23 µs）、overrun（20 → 5）、USB p99（502 → 276 µs，p=0.008）的改善更明顯
- 0.2 s 的 SNR 排除了 overrun（SMI、啟動假象），也去除了緩慢漂移；overrun 的影響要另外看 overrun 次數
- 用 10 s 分段或 60 s 全段時，400 Hz 的 SNR 主要受時鐘相對漂移限制（snr_blk 31–36 dB、snr_fest 8–28 dB）；B 原本的 SNR 是負值（固定 400.0 Hz 加上 60 s 的頻率誤差），不能用
- 圖：`scripts/make_hw_snr_figure.py` → `results/figures/hw_snr_37_vs_400.png`（37 Hz 和 400 Hz 的 0.2 s 分段 SNR，三個條件；顯示每次 run、中位數、理論預測 −20·log10(2πfσ_t)，以及 10-bit 量化上限虛線）。配色用參考配色的第 1、2 色；本機沒有 node，所以沒有執行配色檢查腳本
