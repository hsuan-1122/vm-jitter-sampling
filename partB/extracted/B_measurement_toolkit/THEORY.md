# B 的理論與量測定義

## 時間誤差

理想時間 `t_n = n T_s`，記錄的時間 `t'_n`，時間誤差 `e_n = t'_n - t_n`。

- 平均延遲：`μ_e = mean(e_n)`。
- 中心化 jitter：`σ_e = sqrt(mean((e_n - μ_e)^2))`。
- 未中心化 RMS：`sqrt(mean(e_n^2)) = sqrt(μ_e^2 + σ_e^2)`。
- 間隔誤差：`δ_n = (t'_n - t'_(n-1)) - T_s = e_n - e_(n-1)`。

固定延遲主要改變正弦波相位，不能直接當成隨機 jitter。間隔誤差的變異為 `2 σ_e² (1-ρ_1)`（假設平穩），因此只有相鄰誤差不相關時，間隔 RMS 才約等於 `sqrt(2) σ_e`。OS 排程誤差常有尾端、週期結構和相關性，要搭配時間序列與分布檢查。

## jitter 對正弦波的影響

令輸入 `x(t)=A sin(2π f_in t)`。當 `|2π f_in ε|` 足夠小：

```text
x(t+ε) - x(t) ≈ x'(t) ε
x'(t) = 2π f_in A cos(2π f_in t)
```

若中心化時間誤差與訊號相位不相關，且整段記錄覆蓋足夠週期：

```text
P_signal = A² / 2
P_jitter ≈ (2π f_in A)² σ_t² / 2
SNR_jitter ≈ -20 log10(2π f_in σ_t)
```

σ_t 使用秒，f_in 使用 Hz。相同 jitter 下，輸入頻率增加十倍，理論 SNR 下降 20 dB；jitter 減半，理論提升約 6.02 dB。`2π f_in σ_t < 0.1` 在程式中只作提醒用的工程門檻，不能保證沒有離群值破壞小誤差近似。此式是 jitter 單一限制下的近似，不代表全部硬體雜訊。[Analog Devices MT-007，第 4 頁](https://www.analog.com/media/en/training-seminars/tutorials/mt-007.pdf)

例如 `f_in=100 Hz`、`σ_t=10 μs`，得到約 `44.04 dB`。這是公式示例，不是本專題實測。

理想滿刻度正弦波的 N-bit 量化 SNR 約 `6.02N+1.76 dB`，10 bit 約 61.96 dB。只有將各獨立誤差換成相對訊號功率後，才可以相加：

```text
10^(-SNR_total/10) ≈ 10^(-SNR_jitter/10)
                         + 10^(-SNR_quantization/10)
                         + 10^(-SNR_other/10)
```

低於滿刻度的正弦波，其量化 SNR 也會降低；雜訊與誤差若相關，上式不能直接套用。MCP3008 的實際表現還受參考電壓、輸入驅動、接線及失真影響。[Analog Devices MT-001](https://www.analog.com/media/en/training-seminars/tutorials/MT-001.pdf)

## 為什麼同時看 SNR、SNDR 和 FFT

令預定時間軸上的資料為 y_n，以已知頻率的 sin/cos 加常數項擬合。只扣 DC 與基頻的殘差，包含雜訊與失真，對應本工具的 SNDR 估計。再將第 2..5 諧波一起擬合並移除，得到本工具的 SNR 估計；高階諧波、訊號頻率偏差及漂移仍在殘差中。

使用所有諧波的聯合最小平方擬合，將超過 Nyquist 的諧波折返到可觀察頻率；與 DC/Nyquist 重合或與其他基底重複者略過。這是已知頻率、有限諧波的分析定義，並非完整標準化 ADC 測試。週期性 jitter 可能形成旁帶或被諧波模型吸收，所以不能只報單一 SNR 值。

FFT 只作診斷圖：Hann window、扣平均、以 coherent gain 修正振幅；不將 dB 曲線相加當功率，也不把最高 bin 以外全算 noise。需要正式 ADC 規格時須另外定義量測頻寬、諧波階數、同調條件、頻率估計與儀器校準。[MT-007 對 SNR 與 SINAD 的區別，第 7 頁](https://www.analog.com/media/en/training-seminars/tutorials/mt-007.pdf)

## 虛擬訊號與真正 ADC 的界線

軟體模式是將真實醒來時間放進理想正弦函數，研究「若取樣時刻受這種排程誤差影響」會怎樣。它證明的是排程及模型行為，無法單獨證明 ADC 品質改善。

硬體模式每次透過 USB 發送 SPI 命令，ADC 在 SPI 時序內完成取樣保持。Python 呼叫前後的時間還包含 USB、driver、bridge 與回傳時間；必須以邏輯分析儀對照 CS/SCLK 與資料手冊的取樣保持邊緣，才能取得更接近實體取樣時刻的證據。固定 SPI 速度也不代表每筆 ADC 樣本的間隔固定。[Microchip MCP3008 資料手冊，第 5、6 節](https://ww1.microchip.com/downloads/aemDocuments/documents/MSLD/ProductDocuments/DataSheets/MCP3004-MCP3008-Data-Sheet-DS20001295.pdf)

## 文獻閱讀安排

1. **Kester，MT-007**：先讀延遲與 jitter 的差別，再讀第 4 頁公式與第 7 頁 SNR/SINAD 注意事項。這是本工作包公式推導的直接參考。
2. **Souders, Flach, Hagwood, Yang (1990), The Effects of Timing Jitter in Sampling Systems**, IEEE TIM 39(1), 80–85：用來理解 jitter 對波形估計造成的偏差。NIST 有正式書目與下載入口；本文並非 KVM benchmark，也不能單憑書目宣稱已讀完全文。[NIST 正式出版資訊](https://www.nist.gov/publications/effects-timing-jitter-sampling-systems)
3. **Microchip MCP3008 datasheet**：讀腳位、SPI frame、取樣保持時序、電源及時脈限制。
4. **PyFtdi SPI 文件**：確認 mode=0、CS 和 full-duplex API。[官方文件](https://eblot.github.io/pyftdi/api/spi.html)
