# B：訊號與量測工作包

這個資料夾包含可交給 A 的 Linux 定時量測程式、Python 分析工具、理論圖、硬體讀取程式，以及 B 的實驗與口頭報告準備。先用軟體流程整合 VM，再做 FT232H/MCP3008 驗證。

**`examples/` 的圖與資料都是模型示範，不能當成 KVM 優化結果。實驗結論要等 A 的 Linux/KVM 量測和真正硬體資料。** 正式測試的取樣率、輸入頻率與時間仍需依題目規定調整；目前軟體預設 1 kHz、37 Hz、10 秒只是起點。

## 1. 先跑通流程

Linux / VM 需要 Python 3.10+、C compiler、venv。Ubuntu 可由 A 安裝 `build-essential python3-venv`。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cc -O2 -std=c11 -Wall -Wextra -Wpedantic sampler.c -lm -o sampler
python -m unittest discover -s tests -v
```

先用模型檢查工具鏈，這一步 Windows 也能跑：

```bash
python simulate.py --out runs/model_check --sigma-us 20
python analyze.py runs/model_check
python theory.py --out runs/theory
```

一次重建兩組模型、各三次重複與全部示範圖：`python demo.py --out runs/full_demo`。

之後在 Linux 或 VM 跑真的排程量測：

```bash
python collect.py --out runs/baseline_r1 --label baseline_stress --rate 1000 --seconds 30 --tone 37 --repeat 1 --notes "host CPU stress enabled; no tuning; record A configuration separately"
python analyze.py runs/baseline_r1
```

`collect.py` 不會替 A 開 stress 或修改系統設定。上面指令只有在 A 已確認負載存在時才可以標成 baseline_stress。每次使用新資料夾，避免覆蓋舊實驗。

## 2. 程式與交付內容

| 檔案 | 用途 |
|---|---|
| `sampler.c` | Linux C 排程探針，以絕對時間睡眠並記錄醒來時間 |
| `collect.py` | 執行 C 程式或 PyFtdi 硬體讀取，記錄環境與完成狀態 |
| `analyze.py` | 驗證 CSV，輸出 jitter、SNR/SNDR、FFT 與圖表 |
| `compare.py` | 對照多次實驗，各次測試一點，不把所有樣本混成一次 |
| `simulate.py` | 固定亂數種子的虛擬正弦波與 jitter 模型 |
| `theory.py` | 理論曲線，輸出 PNG、SVG 與數值 CSV |
| `experiment_matrix.csv` | 與 A 協調的實驗矩陣草案 |
| `HARDWARE.md` | 接線、驗收、USB 時間戳限制 |
| `THEORY.md` | 定義、公式推導與文獻 |
| `TALK.md` | 約五分鐘報告的內容與待補實測欄位 |

## 3. 和 A 的接口：一次實驗一個資料夾

```text
run_name/
  metadata.json
  samples.csv
  analysis/
    summary.json
    timing.png / timing.svg
    signal_fft.png / signal_fft.svg
```

CSV 欄位固定：

```text
sample_index,target_time_ns,actual_time_ns,read_end_time_ns,value
```

- `sample_index`：從 0 開始，連續不跳號。
- 所有時間都用同次測試的起點作基準，單位為整數 ns；不使用牆鐘時間。
- `target_time_ns`：預定時間，第 0 筆為 0。
- 軟體模式 `actual_time_ns`：C 執行緒醒來後的第一個 CLOCK_MONOTONIC 時間戳。
- 硬體模式 `actual_time_ns` / `read_end_time_ns`：PyFtdi 呼叫前後的主機時間戳，**不是 ADC 取樣時刻**。
- 軟體模式的 `value` 是量測完後，在醒來時間計算的虛擬正弦波，沒有讀實體訊號；硬體模式為 0..1023 的 ADC code。

C 程式先配置並觸碰記憶體，量測中不印 CSV、不算正弦波，結束才計算及寫檔。絕對時間等待避免逐次相對 sleep 的累積漂移。所有錯過的預定時刻都保留並追趕，沒有默默丟樣；嚴重超時會出現密集追趕樣本。這是明確的實驗政策，所有配置都須使用相同政策。[Linux clock_nanosleep 文件](https://man7.org/linux/man-pages/man2/clock_nanosleep.2.html)

本程式不自動做 mlockall、CPU pinning 或即時排程，這些是 A 控制的變因。C 程式的 page touch 也不代表已鎖定記憶體。

metadata 自動記錄 kernel、程式 CPU affinity、scheduler/priority、標籤、重複編號及數值參數；A 仍須另外保存 VM XML、host kernel/CPU、stress 指令與輸出、host thread 設定、CPU governor/C-state、USB passthrough 拓樸及程式版本。guest 程式無法自動知道 host 的全部配置。

## 4. 正式量測安排

1. 原生 Linux 無負載與有負載各測，作為參考。
2. VM 無負載與有負載各測，確認 noisy neighbor 負載的影響。
3. 固定 stress 強度、vCPU 數、記憶體、取樣率、輸入頻率、量測時長，依 A 的設定逐步加入優化。
4. 每個條件至少先做 5 次獨立測試，每次 30 秒；這是起始規劃，尾端事件不足時再增加時間。先暖機約 30 秒，測試時停止出圖與無關工作。
5. 在可行時交錯重測基準，控制溫度及時間漂移；重開機後重新核對設定，尤其 kernel/boot parameters。
6. C 與 Python 硬體模式分別形成比較組；不同 backend 的數值不可直接歸因於系統優化。

比較範例（先完成各次真實測試）：

```bash
python compare.py runs/baseline_r1 runs/baseline_r2 runs/pinned_r1 runs/pinned_r2 --out runs/comparison
```

圖中每個點代表一次獨立實驗，黑線是中位數；同時保留 `comparison.csv`。只有一筆時不能宣稱已確認穩定改善。比較程式會拒絕混用模型/實測、不同模式、取樣率、tone 與樣本數；負載與其他設定仍需人工確認一致。

## 5. 如何讀結果

- `mean_lateness_us`：平均排程延遲。
- `centered_jitter_rms_us`：扣掉平均延遲後的時間誤差 RMS，用母體除數 N。
- `lateness_p99_us` / `max_lateness_us`：關注尾端；有限測試中的最大值不等於系統最壞情況保證。
- `interval_error_rms_us`：相鄰間隔的誤差 RMS；與相位/時間誤差 RMS 不同。
- `wake_after_next_deadline_fraction`：醒來已超過下一個預定時刻的比例，**不是所有「稍晚醒來」的比例，也不是丟失樣本數**。
- `read_finished_after_next_deadline_fraction`：硬體讀取完成超過下一時刻的比例。
- `sine_fit_snr_db`：在預定時間軸以已知輸入頻率擬合，去除 DC 與第 2..5 諧波後的估計值。
- `sine_fit_sndr_db`：只移除 DC 和基頻，保留失真與雜訊。
- `timing_proxy_snr_prediction_db`：以時間戳變異代入 jitter 公式的條件式預測；硬體模式尤其不能把它當成 ADC aperture-jitter 預測。

FFT 使用 Hann window，標示相對最大頻率格點的振幅 dB，供觀察旁帶與頻譜變化；SNR 不用單一 FFT bin 計算，避免非同調取樣的頻譜洩漏被當成全部雜訊。擬合法假設輸入頻率已知且穩定，頻率誤差與漂移會進入殘差；應先確認訊號源，必要時延伸為頻率搜尋/四參數擬合。不得把這裡的 SNR 宣稱成經認證的 ADC 規格測試。

分析維持預定取樣時間軸，沒有先按照實際時間插值修正；否則會把要觀察的時間誤差效果部分消掉。

## 6. B 現在的驗收順序

先閱讀理論與模型圖，確認能解釋各指標；將整份程式交給 A，請 A 先跑一筆 VM baseline，回傳完整 run 資料夾；用同一分析工具產生圖後才展開所有優化測試。硬體組另依 HARDWARE.md 從 DC 驗收到正弦波，再做 stress 與優化對照。

完成程式與模型驗證不等於完成實驗。焊接、接線、真實 ADC 讀值、KVM 實驗矩陣與最終結論，都需要設備與真實量測支持。

## 7. 此次驗證紀錄

- Python 單元／整合測試 5 項通過，包含固定延遲、已知諧波、模型對照理論、輸入格式拒絕及 ADC frame 編碼／解碼。
- 在現有 Ubuntu/WSL，以 GCC 15.2.0 和 `-Wall -Wextra -Wpedantic` 編譯 C 程式，沒有警告。
- 完成 1 kHz、37 Hz 虛擬訊號、2 秒／2000 筆的 WSL 收集與分析，結果位於 `runs/wsl_smoke`；它是工具驗證，沒有 controlled stress，也不是 KVM 或 ADC 實驗。
- 已輸出並檢視模型對照與理論 PNG；每份圖亦有 SVG。
- 尚未執行實體 ADC、KVM 或優化矩陣，尚無正式專題結論。五分鐘講稿已備妥，實測頁面與最終投影片需等真實資料。
