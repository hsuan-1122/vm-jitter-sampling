# Mitigating VM Scheduling Jitter for Software-Timed Signal Sampling on KVM
降低 KVM 虛擬機排程抖動對軟體定時訊號取樣之影響

NTHU 虛擬化課程期末專題（李哲榮老師）
組員：張軒誌（Hsuan-Chih Chang，系統與虛擬化、硬體驗證）、陳意琁（取樣程式與分析）

## 研究問題
在 VM 裡用「軟體定時」取樣（程式每 1 ms 醒來讀一次 ADC），程式醒來的時間不準（jitter）就會變成訊號雜訊。
對正弦波 $x(t)=A\sin(2\pi ft)$，取樣時間誤差的標準差為 $\sigma_t$ 時：

$$\mathrm{SNR} = -20\log_{10}(2\pi f\sigma_t)\ \text{dB}$$

我們在 KVM 上逐步套用即時化優化（每次只多改一個變數），量化每一步對 jitter 與 SNR 的影響，最後用實體 ADC（FT232H + MCP3008）驗證。

## 環境
- Host：Fedora（實體筆電）+ KVM / QEMU / libvirt
- Guest：Debian 13 cloud image
- 干擾來源：stress-ng（noisy neighbor）
- 硬體：FT232H（USB→SPI）、MCP3008（10-bit ADC）、函數產生器、RC 低通濾波

## 資料夾
| 路徑 | 內容 |
|---|---|
| `scripts/` | 建立 VM、每個優化步驟的切換／還原腳本、量測與分析腳本 |
| `configs/` | libvirt domain XML、cloud-init 範本、udev 規則、修改前的設定備份 |
| `partB/extracted/` | 取樣程式 `sampler.c`、`collect.py`、`analyze.py` 等（B 部分） |
| `results/step*/` | 各優化步驟的量測摘要（summary.csv、圖、監控資料） |
| `results/hw/` | 硬體驗證（37 Hz、400 Hz；native / VM Step 0 / VM 最佳設定） |
| `results/figures/` | 報告用圖表 |
| `docs/` | datasheet 與參考資料 |
| `LOG.md` | 完整實驗紀錄（每一步的指令、設定與結果） |

## 優化步驟
| Step | 內容 |
|---|---|
| 0 | 基準：VM + stress，不優化 |
| 1 | vCPU pinning（另測 vCPU 與 stress 同核心的對照） |
| 2 | QEMU emulator thread 移到非即時核心 |
| 3 / 3b | host：isolcpus、nohz_full、rcu_nocbs、IRQ affinity；guest 端隔離 |
| 4a / 4b | SCHED_FIFO（guest 層 → host vCPU thread） |
| 5a / 5b | preempt=full（host）、RT kernel（guest） |
| 6 | 關閉深層 C-state、固定 CPU 頻率 |

## 主要結果（軟體實驗）
- Step 0：SNR 46.0 dB，p99 98.7 µs，overrun 4 次/分
- Step 3（host 隔離）：vCPU 排隊等待降為 0；排除 overrun 後 SNR 60.4 dB
- Step 3b（guest 隔離）：jitter 22 → 9 µs
- Step 4a（guest SCHED_FIFO）：平均延遲 61 → 11 µs，p99 70 → 20 µs
- Step 5、6：效果很小或沒有
- 剩下的大延遲主要來自週期約 1.01 s 的 SMI（韌體層，OS 無法控制）

## 硬體驗證（400 Hz）
| 條件 | 喚醒抖動 σt | 預測 SNR | 實測 SNR |
|---|---|---|---|
| native | 3.7 µs | 40.6 dB | 42.1 dB |
| VM 最佳設定 | 6.4 µs | 35.9 dB | 37.8 dB |
| VM Step 0 | 7.8 µs | 34.2 dB | 36.6 dB |

USB passthrough 主要增加固定延遲，幾乎不增加取樣前的抖動；SNR 差異主要來自 VM 兩層排程造成的喚醒抖動。

## 重現方式（概要）
1. `scripts/install_host.sh`、`scripts/create_guest.sh` 建立 host 環境與 guest
2. 依序執行各 step 腳本（每個都有還原方式，詳見 LOG.md）
3. `scripts/measure_step.sh <label>` 量測，`scripts/aggregate_summary.py` 彙整
4. 硬體驗證：接好 FT232H + MCP3008 後執行 `scripts/run_hw_all.sh`

## 未放入 repo 的檔案
VM 磁碟映像、`.venv`、perf 原始資料，以及每次量測的原始取樣 `samples.csv`（約 400 MB）因為檔案太大沒有上傳，需要可以向組員索取。

## AI 工具使用說明
- 使用 Claude（claude.ai 對話）討論題目、理論推導（SNR 公式）、電路設計、簡報內容與說明文件。
- 使用 Claude Code 在 Fedora 上協助撰寫與執行 KVM 設定、量測與分析腳本；所有需要 sudo、修改 GRUB / kernel 的動作都先由我們確認後才執行，並記錄在 LOG.md。
- 實驗數據都是實際量測所得；結論由我們檢查數據後整理。

## 參考資料
- Linux kernel docs: CPU isolation, NO_HZ, real-time scheduling
- libvirt Domain XML format: CPU tuning（vcpupin、emulatorpin）
- Microchip MCP3008 datasheet；FTDI FT232H datasheet
- rt-tests / cyclictest
