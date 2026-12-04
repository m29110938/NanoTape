<p align="center"><img src="docs/icon.png" width="128" alt="NanoTape icon"></p>

<h1 align="center">NanoTape</h1>

<p align="center">macOS 桌面懸浮看盤小視窗：毛玻璃、無邊框、永遠置頂，一眼看完觀察清單。</p>

<p align="center"><img src="docs/screenshot.png" width="360" alt="NanoTape 截圖"></p>

## 功能

- **即時報價**：台股上市／上櫃股票、ETF、加權指數、櫃買指數（TWSE MIS），盤中每 5 秒更新，收盤後自動降為 15 分鐘。
- **走勢線**：近 1／5／7／30 日可切換；1 日為盤中 5 分鐘走勢，含昨收虛線。
- **當日漲跌**：漲跌幅徽章 + 今日高低點位置條。
- **ETF 折溢價**：市價對盤中預估淨值，偏離超過 ±0.8% 以琥珀色提醒。
- **槓桿比**：槓桿／反向 ETF 相對基準的實際倍數，加入時自動判斷基準（加權指數、0050）。
- **觀察清單編輯視窗**：模糊搜尋全部上市櫃標的（輸入「群益加權」就找得到「群益臺灣加權正2」），可改名、調整順序、設定折溢價與槓桿基準。
- **外觀**：淺色／深色／淺色毛玻璃／深色毛玻璃四種主題，紅漲綠跌或綠漲紅跌，可調透明度，可關閉走勢圖或當日漲跌欄。
- **省電**：不出現在 Dock，只在交易時段高頻更新。

所有設定都在面板上**按右鍵**。

## 安裝

> 目前僅提供 **Apple Silicon（M 系列晶片）** 版本，需 macOS 12 以上。

1. 到 [Releases](../../releases) 下載最新的 `NanoTape-x.y.z-arm64.dmg`。
2. 打開 dmg，把 **NanoTape** 拖進「應用程式」資料夾。
3. 第一次打開會被 macOS 擋下（本程式沒有 Apple 付費開發者簽章），請擇一：
   - 到「系統設定 → 隱私權與安全性」，往下捲找到 NanoTape，按「**仍要打開**」。
   - 或在終端機執行：
     ```bash
     xattr -dr com.apple.quarantine /Applications/NanoTape.app
     ```
4. 之後就跟一般 App 一樣，從啟動台或 Spotlight 打開。

想開機自動啟動：「系統設定 → 一般 → 登入項目」加入 NanoTape。

## 使用

| 操作 | 方式 |
|---|---|
| 移動位置 | 直接拖曳面板（位置會記住） |
| 所有設定 | 面板上按右鍵 |
| 編輯觀察清單 | 右鍵 →「編輯觀察清單…」 |
| 更新為最新版 | 右鍵 →「檢查更新…」，有新版會自動下載、替換並重新開啟 |
| 結束 | 右鍵 →「退出 NanoTape」 |

設定與觀察清單存在 `~/Library/Application Support/NanoTape/`（`config.json`、`watchlist.json`），也可以直接編輯，存檔後立即生效。執行紀錄在 `~/Library/Logs/NanoTape.log`。

## 從原始碼執行

```bash
git clone https://github.com/m29110938/NanoTape.git
cd NanoTape
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

從原始碼執行時，設定檔放在專案資料夾（第一次執行由 `config.example.json`、`watchlist.example.json` 複製）。

### 自己打包 .app

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python tools/build_app.py
```

產出 `dist/NanoTape.app` 與 `dist/NanoTape-<版本>-<架構>.dmg`。架構跟著打包用的 Python（Apple Silicon → arm64）。

## 資料來源與聲明

- 即時報價、ETF 預估淨值：臺灣證券交易所 MIS 網站公開資料。
- 歷史收盤、盤中 5 分 K：Yahoo Finance（透過 [yfinance](https://github.com/ranaroussi/yfinance)），約有 10–20 分鐘延遲。
- 標的清單：臺灣證券交易所、證券櫃檯買賣中心 OpenAPI。

本程式僅供個人看盤參考，資料可能延遲或有誤，不構成任何投資建議；使用本程式所做的任何決定由使用者自行負責。

## 授權

[MIT](LICENSE)
