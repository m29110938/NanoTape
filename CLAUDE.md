# NanoTape

macOS 無邊框毛玻璃桌面懸浮看盤小視窗（PyObjC）。首發台股（TW），架構預留美股（US）、日股（JP）。

## 執行

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

### 打包成獨立 App（PyInstaller）

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python tools/build_app.py          # → dist/NanoTape.app、dist/NanoTape-<版本>-<架構>.dmg
```

- `.app` 內含 Python 與所有套件（約 80 MB，dmg 約 40 MB），不需要使用者另裝 Python。版本號取 `nanotape.__version__`。
- 打包後修改 `Info.plist`（`LSUIElement=true` 不進 Dock、版本號），所以要重新 ad-hoc `codesign --deep`，否則 Apple Silicon 拒絕執行。
- 沒有 Developer ID 簽章／公證，下載後第一次開會被 Gatekeeper 擋（README 有說明解法）。
- 架構跟著打包用的 Python（目前 arm64）；Intel 版要在 x86_64 Python 上另外打包。
- icon 由 `tools/make_icon.py` 以 AppKit 向量繪製，`iconutil` 打包成 `.icns`。
- 右鍵「檢查更新…」（`nanotape/updater.py`）：
  - .app：查 GitHub `releases/latest`，tag 版本號 > `__version__` 且有本機架構的 `NanoTape-<版本>-<架構>.dmg` → 下載、驗證大小、`hdiutil attach` 後 `ditto` 到 `NanoTape.app.new`、核對 Info.plist 版本與 `codesign --verify`；再起一支 shell 等本程式結束後換檔並 `open`。App 所在資料夾不可寫入（如 Gatekeeper 隔離執行）或沒有本機架構 dmg → 改開 Release 下載頁。
  - 原始碼執行：`git fetch` 比對 upstream，有新 commit 就 `git pull --ff-only` 後重開 `main.py`。
  - 發新版：改 `nanotape/__version__` → 打包 → `gh release create v<版本>` 附上 dmg（檔名架構後綴要對）。
- 單一執行個體：`main.py` 對資料夾內 `cache/nanotape.lock` 取 `flock`，已在執行就直接結束。

### 使用者資料位置（`nanotape/config.py::_data_dir`）

| 執行方式 | config.json / watchlist.json / cache/ |
|---|---|
| 環境變數 `NANOTAPE_DATA_DIR` | 該資料夾（測試用） |
| 打包的 .app（`sys.frozen`） | `~/Library/Application Support/NanoTape/`，log 在 `~/Library/Logs/NanoTape.log` |
| 原始碼 `main.py` | 專案資料夾 |

- `config.json`、`watchlist.json` 不進版控；不存在時由 `config.example.json`、`watchlist.example.json` 複製（.app 內範本在 `sys._MEIPASS`）。

- `watchlist.json` 改完存檔即熱重載（主執行緒每秒比對 mtime）。
- 右鍵「編輯觀察清單…」開啟原生編輯視窗（模糊搜尋加入、改名、折溢價、槓桿基準、排序、移除），每次變更立即寫檔並重載面板。

## 目錄結構

```
main.py                    進入點（單一執行個體鎖）
watchlist.example.json     預設觀察清單（watchlist.json 不進版控）
README.md / LICENSE        對外說明（MIT）
docs/                      README 用的 icon、截圖
tools/
  build_app.py             PyInstaller 打包 .app + .dmg
  make_icon.py             繪製 App icon → AppIcon.icns
config.example.json        設定範本（theme / color_mode / trend_days / show_trend / show_change / always_on_top / opacity / window / 刷新頻率）
watchlist.json             觀察清單（本機，不進版控）
nanotape/
  config.py                設定與觀察清單讀寫（原子寫入）
  metrics.py               漲跌幅、槓桿比、折溢價、走勢區間計算（純函式，無 I/O）
  scheduler.py             依市場交易時段決定刷新頻率
  service.py               資料管線：呼叫 provider → 計算指標 → 產生 RowModel 快照（背景執行緒）
  theme.py                 主題 Palette（light / dark / light_glass / dark_glass）+ 漲跌色（asian / western）
  search.py                全標的清單快取（cache/universe_<市場>.json，24 小時）+ 模糊搜尋
  updater.py               檢查更新（GitHub Release / git pull）、下載替換、重新開啟
  app.py                   AppController：NSTimer、背景執行緒派工、右鍵選單動作
  ui/panel.py              NSPanel + NSVisualEffectView + 圓角遮罩 + 深色底層 + 拖曳記憶
  ui/row_view.py           單列卡片 Custom NSView 繪製（左／中／右三欄）
  ui/watchlist_editor.py   觀察清單編輯視窗（NSWindow + 兩個 cell-based NSTableView）
providers/
  __init__.py              Provider 註冊表（依 market 代碼派發）
  base.py                  MarketDataProvider 抽象介面、Quote、MarketSession
  yf_history.py            yfinance 共用日 K 收盤 / 當日 5 分 K 抓取
  tw.py                    TWMarketProvider（TWSE MIS）
```

## Multi-Market Provider 擴充規範

1. 在 `providers/` 新增 `us.py` / `jp.py`，繼承 `MarketDataProvider`，並以 `@register("US")` 註冊。
2. 必填類別屬性：
   - `market`：市場代碼，對應 `watchlist.json` 的 `market` 欄位。
   - `session`：`MarketSession(tz, open, close)`，用於智慧排程（任一市場開盤中即走快速刷新）。
3. 必實作：`fetch_quotes(codes) -> dict[code, Quote]`，**一次請求批次抓取**，不可逐檔打 API。
4. 選擇實作：
   - `fetch_nav(codes) -> dict[code, float]`：盤中預估淨值，沒有就回 `{}`（UI 顯示 `溢 --`）。
   - `fetch_history(tickers)` / `fetch_intraday(tickers)`：預設走 `yf_history`（yfinance 日 K / 5 分 K），通常不用覆寫。
   - `display_symbol(code)`：副標題顯示的代號。
   - `fetch_universe() -> list[dict]`：編輯視窗搜尋用的全標的清單，每筆需有 `market` / `code` / `symbol` / `name` / `kind`（index / stock / etf）/ `type_label` / `history_ticker`。沒實作就搜不到該市場。
   - `make_watch_item(info)`：搜尋結果轉 watchlist 項目；預設 ETF 自動開 `show_nav`。台股另依名稱自動帶槓桿基準。
5. 在 `providers/__init__.py` 底部 import 新模組，觸發註冊。
6. 未註冊的 `market` 不會讓程式崩潰：該列顯示 `--`，console 印警告。
7. `Quote.price` 由 provider 負責處理 fallback，service 層只看 `price` / `prev_close` / `open` / `high` / `low`，不得再碰各市場原始欄位。
8. `benchmark` 必須與標的同市場（service 會把 benchmark 併入同一個 provider 的批次請求）。
9. 漲跌配色由 `config.json` 的 `color_mode` 決定，provider 不處理顏色。日股慣例同 asian（紅漲），美股使用者通常切 western。

## TWSE API 欄位解析

### 即時報價 `https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_t00.tw|tse_0050.tw&json=1&delay=0`

- `ex_ch` 以 `|` 串接，上市 `tse_XXXX.tw`、上櫃 `otc_XXXX.tw`；大盤 `tse_t00.tw`、櫃買 `otc_o00.tw`。
- 需帶 `User-Agent` 與 `Referer: https://mis.twse.com.tw/stock/index.jsp`。單次最多 50 檔（程式自動分批）。
- 回應 `msgArray[]`，每檔欄位：

| 欄位 | 意義 | 備註 |
|---|---|---|
| `c` | 代號 | `t00`、`0050` |
| `ex` | 市場 | `tse` / `otc` |
| `n` | 簡稱 | |
| `z` | 最新成交價 | 撮合瞬間或尚未成交時為 `"-"` |
| `y` | 昨收 | |
| `o` / `h` / `l` | 開 / 高 / 低 | 未開盤時可能為 `"-"` |
| `a` / `b` | 最佳五檔賣價 / 買價 | `"98.80_98.85_..._"` 底線分隔，指數沒有此欄 |
| `trade.z` | 最後一筆成交價 | 部分回應才有 |
| `d` / `t` | 日期 / 時間 | |

- **`z` 為 `"-"` 的 fallback 順序**（`providers/tw.py::_resolve_price`）：
  1. 最佳一檔買賣中價 `(a[0] + b[0]) / 2`（兩者皆 > 0）
  2. 單邊報價（只有買或只有賣）
  3. `trade.z`
  4. 本程式快取的上一筆有效成交價
  5. 昨收 `y`（並標記 `stale=True`）
- `h` / `l` 為 `"-"` 時以 price 補，確保高低點位置條可畫。

### ETF 盤中預估淨值 `https://mis.twse.com.tw/stock/data/all_etf.txt`

- 結構：`{"a1": [ {"msgArray": [...]}, ... ]}`，每家投信一組。
- 欄位：`a` 代號、`b` 名稱、`e` 市價、**`f` 預估淨值**、`g` 投信自算折溢價%、`h` 昨日淨值、`i` 日期、`j` 時間。
- 數值型別**不一致**（有的投信給字串、有的給數字），一律走 `_to_float`。
- 約 15 秒更新一次，程式內快取 15 秒。
- 折溢價一律用**本程式的即時市價**自算：`(市價 - f) / f * 100`，不用 `g`（`g` 的市價時間點與報價不同步）。

## 全標的清單與模糊搜尋

- 台股來源：上市 `https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL`（`Code` / `Name`）、上櫃 `https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes`（`SecuritiesCompanyCode` / `CompanyName`），另手動補加權指數、櫃買指數。
- 上櫃清單含上萬筆權證／債券，以 `^(\d{4}|0\d{3,5}[A-Z]?)$` 過濾，剩約 2,400 檔。
- yfinance 代號：上市 `XXXX.TW`、上櫃 `XXXX.TWO`；櫃買指數 yfinance 無資料（走勢顯示 `--`）。
- 快取 24 小時，抓失敗沿用舊快取；開啟編輯視窗時先用快取，背景更新後重新搜尋。
- 模糊搜尋（`nanotape/search.py`）：NFKC 正規化、轉大寫、「臺」視為「台」；空白分詞，每個詞都要命中。單詞分數：代號完全相同 > 代號開頭 > 名稱完全相同 > 名稱開頭 > 名稱包含 > 代號包含 > 名稱依序出現（如「群益加權」→ 群益臺灣加權正2）> 代號依序出現。同分：指數 > 股票 > ETF，代號短優先。

## 槓桿基準自動判斷（`providers/tw.py::auto_benchmark`）

- 從編輯視窗搜尋加入時，`make_watch_item` 依代號與名稱自動帶入 `benchmark`；已在清單中的項目不會被改動，使用者仍可手動改。
- 判斷對象：代號 `^0\d{4,5}[LR]$`（L 正向、R 反向）。
- 名稱含「加權」→ `tse_t00.tw`；含「台灣50／臺灣50」→ `tse_0050.tw`（0050 追蹤同一指數）；含「櫃買」→ `otc_o00.tw`。
- 追蹤海外指數、美債、原物料、匯率的槓桿 ETF 不設（benchmark 必須同市場）。
- 編輯視窗的槓桿基準下拉：基準不在觀察清單時，從全標的清單取名稱顯示（不顯示原始代號）。
- 低價反向 ETF（如 00686R 約 1 元）一檔跳動 0.01 就是約 1%，槓桿比盤中會很跳，屬報價精度限制。

## 平盤槓桿比防呆規則

- `實際槓桿比 = 標的當日漲跌幅 / benchmark 當日漲跌幅`（`nanotape/metrics.py::leverage_ratio`）。
- 當 `abs(benchmark 當日漲跌幅) < 0.15%`（`FLAT_THRESHOLD_PCT`）時回傳 `None`，UI 顯示 `--x`。
- benchmark 報價缺失、昨收為 0 也回傳 `None`。
- 改門檻只改 `FLAT_THRESHOLD_PCT` 一處。

## 欄位顯示開關（`show_trend` / `show_change`）

- 右鍵「顯示走勢圖」開關中欄（走勢線 + `{N}D %`），「顯示當日漲跌」開關右欄（漲跌徽章 + 今日高低點位置條）。左欄一律顯示。
- 面板寬度由 `row_view.row_width()` 依開關計算（全開 360、只開走勢 270、只開漲跌 256、全關 178），不再讀 `config.json` 的 `width`。
- 寬度變動時固定左上角（與高度變動一致）。
- 走勢圖關閉時「走勢區間」子選單變灰。

## 走勢區間（中欄折線，`config.json` 的 `trend_days`）

- 右鍵「走勢區間」切換近 1 / 5 / 7 / 30 日，預設 5；可選值集中在 `metrics.TREND_DAYS`，非法值回預設。
- 中欄下方文字 `{N}D ±x%` = 最後一點 / 第一點 − 1；線色跟著這個區間漲跌，不是當日漲跌。
- **5 / 7 / 30 日**（`metrics.daily_trend`）：yfinance `period="3mo"` 日 K，保留最後 40 根。最後一根是今天則以即時價覆蓋，否則（開盤中）接在尾端，再取最後 N+1 點。不足 N+1 點顯示 `--`。
- **1 日**（`metrics.intraday_trend`）：yfinance `period="5d"`、`interval="5m"`，取最後一個交易日的 5 分 K。
  - 起點：走勢日是今天 → 用報價的昨收 `prev_close`（yfinance 日 K 偶有缺日，0050.TW 就缺過，會跟當日漲跌對不上）；否則（開盤前）用日 K 中該日前一天收盤。
  - 走勢日是今天就把即時價接在尾端（收盤後＝收盤價），所以 `1D %` 與右欄當日漲跌一致。
  - 畫一條昨收參考虛線。
- 重抓頻率：日 K 每 `history_interval_sec`（3600 秒）；1 日模式下 5 分 K 盤中每 300 秒（`app.INTRADAY_INTERVAL_SEC`），收盤後同日 K 頻率。只有 1 日模式才抓 5 分 K。都在 history 執行緒，不擋報價刷新。

## 智慧節能排程

- 任一觀察清單市場處於交易時段 → 每 `fast_interval_sec`（5 秒）刷新；否則每 `slow_interval_sec`（900 秒）。
- 台股：Asia/Taipei 週一至週五 09:00–13:35。國定假日未排除（假日只是多打幾次 API，不影響正確性）。

## 主題（`config.json` 的 `theme`）

| key | 名稱 | 底 | 文字 |
|---|---|---|---|
| `light` | 淺色 | 實色 `#F6F6F8`（alpha 1 蓋住毛玻璃） | 黑字 |
| `dark` | 深色 | 實色 `#1C1C1F` | 白字 |
| `light_glass` | 淺色毛玻璃 | Popover 材質 + 白色底層 × `background_tint` | 黑字 |
| `dark_glass`（預設） | 深色毛玻璃 | HUD 材質 + 深色底層 × `background_tint` | 白字 |

- 所有顏色集中在 `theme.THEMES` 的 `Palette`，繪圖程式不得寫死顏色；漲跌色一律 `theme.direction_color(value, color_mode, pal)`。
- 淺色主題的紅／綠／琥珀用較深的色階（白底上淺色紅綠對比不足）。
- 毛玻璃主題的底層（`TintView`）alpha 取 `background_tint`（預設 0.45），用來壓住桌面顏色：深色毛玻璃放在白桌布、淺色毛玻璃放在黑桌布都要看得清楚。
- 新增主題：在 `THEMES` 加一筆 `Palette`、把 key 加進 `THEME_ORDER`，右鍵選單自動出現。

## PyObjC 主執行緒 UI 更新規範

- **所有 AppKit 物件只能在主執行緒建立與修改**（NSWindow、NSView、setNeedsDisplay、setFrame、NSMenu）。
- 網路請求一律在 `threading.Thread(daemon=True)` 中執行，完成後用 `PyObjCTools.AppHelper.callAfter(func, snapshot)` 丟回主執行緒。
- 背景執行緒只更新 `DataService` 內的資料（加鎖），**快照（`RowModel` list）一律在主執行緒的完成回呼裡現做**：背景執行緒跑的期間若觀察清單被編輯，才不會把舊順序畫回去。
- 同一種工作（報價 / 歷史）同時只跑一個，用 `_busy` 旗標避免重疊。
- 主執行緒的 `NSTimer` 加入 `NSRunLoopCommonModes`，右鍵選單開著時仍會繼續刷新。
- `NSObject` 子類別裡的純 Python 方法要加 `@objc.python_method`，避免被當成 selector。
- 視窗：`NSPanel` + `NSWindowStyleMaskBorderless | NonactivatingPanel`，`ActivationPolicyAccessory`（不出現在 Dock）。
- 圓角用 `NSVisualEffectView.maskImage`（可拉伸的圓角 NSImage），不用 layer.cornerRadius（毛玻璃邊緣會漏）。
- 編輯視窗：Accessory app 沒有選單列，但 ⌘C/⌘V/⌘A/⌘Z/⌘W 仍需 `main.py::build_main_menu` 建的 mainMenu 才會生效；開視窗前要 `NSApp.activate()` 才拿得到鍵盤焦點。
- cell-based NSTableView 在 `setDataSource_` 當下就會呼叫 data source，相關屬性要先設成 None 佔位。
- 拖曳：`setMovableByWindowBackground_(True)`，Row view `mouseDownCanMoveWindow` 回 True；`windowDidMove_` 存 `config.json` 的 `window.x` / `window.top`（存左上角，數量變動時往下長）。
