請一律用繁體中文回覆。
# 專題：Mitigating VM Scheduling Jitter for Software-Timed Signal Sampling on KVM

虛擬化課程期末專題，兩人分工。我負責 A 部分（系統與虛擬化），組員負責 B 部分（取樣程式、FFT/SNR 分析、理論、硬體驗證）。

## 研究內容
在 KVM 虛擬機中執行「軟體定時取樣」程式（程式每 1 ms 醒來取樣一次），量測排程抖動（jitter）造成的訊號失真（SNR 下降），並逐步套用即時化優化，量化每一步的改善幅度。重點是優化（mitigation）的部分。

## 環境
- Host：這台 Fedora 實體機（不是 VM），使用 KVM + libvirt
- Guest：一台 Linux VM，執行取樣程式
- Native Linux（host 直接跑）只當作基準線，不是比較對象
- 用 stress-ng 模擬 noisy neighbor

## 我（A）的任務
1. 檢查硬體（VT-x/AMD-V、核心數、NUMA），規劃哪些核心給 VM、哪些給 stress、哪些給 host
2. 安裝並設定 KVM/libvirt，建立 guest VM
3. 依序實作以下優化，每一步只多改一個變數，累加上去：
   - Step 0：基準（VM + stress，不優化）
   - Step 1：vCPU pinning 到專用核心，stress 放在其他核心（另外測一個「vCPU 和 stress 綁同一核心」的對照組）
   - Step 2：QEMU emulator thread / iothread 移到非即時核心
   - Step 3：host 加 isolcpus、nohz_full、rcu_nocbs
   - Step 4：SCHED_FIFO，先只設 guest 層，再 host 層（vCPU thread）+ guest 層都設
   - Step 5：PREEMPT_RT kernel（host 與 guest）
   - Step 6：關閉深層 C-state、固定 CPU 頻率
4. 每一步都要能切換和還原，並寫成腳本

## 量測
組員的取樣程式和分析腳本完成前，先用 cyclictest（rt-tests）量 jitter（平均、p99、p99.9、最大值）當作暫代指標。

## 工作規則
- 執行 sudo、修改 GRUB/kernel 參數、安裝 kernel 之前，先說明要做什麼、怎麼還原，等我同意
- 修改任何系統設定檔前先備份
- 這是 Fedora，套件用 dnf，注意 Fedora 與 Ubuntu 的差異（例如 PREEMPT_RT kernel 的取得方式要先確認）
- 每一步的設定、指令、結果都記錄在 LOG.md
- 腳本放在 scripts/，設定檔放在 configs/，結果放在 results/
