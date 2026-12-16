# 台股監測儀表板（每日 22:00 自動更新版）

這是一套免費、免租主機的「台股監測儀表板」，透過 **GitHub Pages + GitHub Actions** 每天週一至週五晚上 22:00（台灣時間）自動抓取證交所與櫃買中心最新公開盤後資料，並同步更新網頁。

## 3 步驟完成部署（約 3 分鐘）

### 步驟 1：上傳到 GitHub
1. 登入 GitHub，點右上角 **+** → **New repository**（名稱可填 `tw-stock-dashboard`，設為 **Public**）。
2. 將這包壓縮檔解壓縮後的所有檔案（含 `index.html`、`data.json`、`scripts/` 與 `.github/` 資料夾）上傳到這個 Repo。

### 步驟 2：開啟 GitHub Pages 與每日自動更新
1. 進入 Repo 的 **Settings** → 左側 **Pages** → Source 選 **Deploy from a branch** → Branch 選 `main`（資料夾選 `/ (root)`）→ 點 **Save**。
2. 稍等約 1 分鐘，頁面上方就會出現你的專屬網址：`https://<你的帳號>.github.io/tw-stock-dashboard/`。
3. 進入上方 **Actions** 分頁，點左側 **Daily Taiwan Stock Data Update** → 點 **Run workflow** 即可立即測試抓一次最新資料；之後系統會在每週一至週五 **22:00** 自動更新。

### 步驟 3：加到 iPhone 主畫面（像 App 一樣點開）
1. 用 iPhone 的 **Safari** 打開你的 GitHub Pages 網址。
2. 點底部「分享」圖示 → 選擇「**加入主畫面**」。
3. 以後每天點桌面圖示即可直接看到最新更新的大盤、個股與 ETF 折溢價！

## 自動抓取資料來源（免 API Key）
- **加權指數與成交金額**：證交所 `MI_INDEX`
- **上市三大法人買賣超**：證交所 `BFI82U`
- **上市／上櫃個股收盤價**：證交所 `STOCK_DAY_ALL`、櫃買中心 `tpex_mainboard_quotes`
- **全市場 ETF 市價／預估淨值／折溢價**：證交所基本市況報導 `all_etf.txt`
