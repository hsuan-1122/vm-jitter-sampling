# FT232H + MCP3008 硬體驗證

此流程與驅動程式已備妥，尚須在實體設備驗證。不同 FT232H 開發板的排針名稱和供電能力不同；依板子的原理圖辨識 ADBUS 與 3.3 V，以下不是 FT232H 裸晶片封裝腳號。

## 1. 接線

下表 MCP3008 腳號適用 16-pin 封裝，依晶片 notch / pin 1 標記核對方向。先斷電接線，再量測供電。

| FT232H／外部訊號 | MCP3008 | 功能 |
|---|---|---|
| 合適的穩定 3.3 V 電源 | 16 VDD、15 VREF | ADC 供電與參考 |
| GND | 14 AGND、9 DGND | 共地 |
| ADBUS0 / D0 | 13 CLK | SCLK |
| ADBUS1 / D1 | 11 DIN | MOSI |
| ADBUS2 / D2 | 12 DOUT | MISO |
| ADBUS3 / D3 | 10 CS/SHDN | CS0，低有效 |
| 訊號源輸出 | 1 CH0 | 類比輸入 |
| 訊號源 GND | AGND 的共同參考 | 類比參考地 |

FTDI 腳位依 [PyFtdi 官方 pinout](https://eblot.github.io/pyftdi/pinout.html)，MCP3008 依 [Microchip 資料手冊](https://ww1.microchip.com/downloads/aemDocuments/documents/MSLD/ProductDocuments/DataSheets/MCP3004-MCP3008-Data-Sheet-DS20001295.pdf)。

使用 3.3 V 邏輯與 ADC 電源；不要將 5 V SPI 輸出直接接到未確認可耐受的 FT232H 板。VDD 附近放 0.1 μF 去耦電容，VREF 去耦及類比佈線依資料手冊建議。輸入保持在 GND 到 VREF 之間，避免訊號源的負半週和超出電源範圍；先以示波器確認實際幅度與 DC offset，注意訊號源 50 Ω 負載設定會影響開路振幅。

## 2. 安裝與裝置辨識（Linux）

在 README 的 venv 內：

```bash
python -m pip install -r requirements-hardware.txt
python -c "from pyftdi.ftdi import Ftdi; Ftdi.show_devices()"
```

PyFtdi 需可用的 libusb；Ubuntu 通常由 A 安裝 `libusb-1.0-0`，並依 PyFtdi 安裝文件處理 udev 裝置權限。若有多個 FTDI 裝置，將列出的 serial URL 傳給 `--url`，不要依賴第一個裝置。VM 需先由 A 確認 USB passthrough；同時記錄 host controller、USB bus 和 passthrough 方式。[PyFtdi 安裝文件](https://eblot.github.io/pyftdi/installation.html)

## 3. 先做 DC 驗收

建議先從 **100 samples/s、500 kHz SPI clock** 開始；兩者是不同參數。這是整條 USB 流程的起始設定，不保證 FT232H 每筆交易能達到任意取樣率。

將 CH0 接 GND，確認接近 0；再接低阻抗、以電表量過的 VREF/2，確認接近 512；最後可用接近但不超過 VREF 的已知電壓測接近滿刻度。可用同一個量測指令錄 DC，但 DC 資料不應跑正弦 SNR 分析。下列 `--tone 7` 只作為必填的後續正弦頻率記錄，DC 驗收時不代表輸入真有 7 Hz。

```bash
python collect.py --mode hardware --out runs/dc_ground --label dc_ground --rate 100 --seconds 3 --tone 7 --notes "CH0 tied to GND; DC validation only"
```

查看 samples.csv 的 `value`；若全為 0 或全為 1023，不能直接判定成功，必須比較至少兩個不同的已知電壓。理想 code 約 `floor(1024 Vin/VREF)`，限制於 0..1023；VREF/2 落在 code 邊界附近，容許實際器件及參考誤差。記錄 Vin、VREF、平均 code、標準差及供電照片。

## 4. 正弦與壓力測試

起始輸入為 7 Hz、約 2 Vpp、1.65 V DC offset，VREF=3.3 V 時約落在 0.65..2.65 V；務必先量確認。先收集不加 stress 的基準：

```bash
python collect.py --mode hardware --out runs/hw_idle_r1 --label hw_idle --rate 100 --seconds 30 --tone 7 --repeat 1 --notes "3.3V VDD/VREF; CH0; record generator and USB topology"
python analyze.py runs/hw_idle_r1
```

先確認 `read_finished_after_next_deadline_fraction` 和時間序列；持續超時時先降低取樣率，不把密集追趕當成穩定等間隔取樣。若降低 rate，也應降低 tone 保持 Nyquist 裕度，所有比較條件重新用同樣參數收集。

逐步增加輸入頻率前，先確認取樣吞吐量與 Nyquist 條件。固定類比振幅、offset、SPI 頻率、USB 連接方式及 Python backend，再比較同樣 stress 下不同系統配置；每個條件先做 5 次。不要把 C 軟體模式和 Python 硬體模式的差異當成純 USB 或 ADC 開銷。

## 5. 邏輯分析儀驗證

接 CS、SCLK、MOSI、MISO 與 GND；取樣率需足夠解析 500 kHz SCLK，例如至少 10 MHz，並選足夠長的 capture 或分段擷取。每次讀取應有一個完整 3-byte mode-0 frame，CS 正確包住交易。

對照資料手冊的 start bit、SGL/DIFF 與 channel bits 辨識 sample/hold 時刻；不要直接把 CS 下降沿當成 ADC aperture。固定協定及 SPI 速度時，可用相同 frame 內的同一已知邊緣作相對間隔參考，並在報告說明與真正保持邊緣的固定偏移。

分析儀的 frame-to-frame 間隔代表實體交易時序證據；Python before/after timestamp 代表主機呼叫時間。二者若沒有共同時基或同步事件，不直接相減算絕對 USB 延遲。若沒有分析儀，結論限於讀值品質與主機呼叫時間，不宣稱量到 ADC aperture jitter。

## 6. 結果紀錄表

| 項目 | 實測待填 |
|---|---|
| FT232H 板型、MCP3008 封裝／照片 | 待填 |
| 實測 VDD、VREF、輸入 DC 驗收 | 待填 |
| 訊號源型號、頻率、幅度與 offset | 待填 |
| libusb/PyFtdi/Python 版本 | 待填 |
| VM USB passthrough 及 host controller | 待填 |
| 無負載／有負載／優化後各次 run | 待填 |
| 主機時間統計、SNR/SNDR 與 rail 比例 | 待填 |
| CS/SCLK capture 與 frame interval | 待填 |
