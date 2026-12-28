# GitHub 共享操作

程式碼位於私人 repository，OM2M 1.4.1 IN-CSE Image 已發佈至私人 GitHub Container Registry：

- Repository：https://github.com/20040813apple-cyber/onem2m-semantic-group-manager
- Package：ghcr.io/20040813apple-cyber/onem2m-in-cse:1.4.1

## 組員取得環境

請先接受 Repository 邀請，並確認 Package 對組員具有讀取權限（可繼承已連結 Repository 的存取權限）。使用自己的 PAT (classic)，只需 read:packages 權限用於下載 Image，不要共享管理者 Token。

```bash
git clone -b feature/dynamic-group-management https://github.com/20040813apple-cyber/onem2m-semantic-group-manager.git
cd onem2m-semantic-group-manager
docker login ghcr.io
test -f .env || cp .env.example .env
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml up -d
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml exec app python -m scripts.verify_platform
```

共享 Compose 預設使用上述 Image；也可設定 OM2M_IMAGE 覆寫版本。正式重現建議記錄 Image digest，而非僅使用可變 tag。目前已確認 Package 發佈，組員的讀取權限及全新電腦啟動流程仍待驗證。

主機 8080 被占用時可在 .env 設定 OM2M_PORT=18080。各自電腦的 OM2M 資源及資料庫互相獨立。

## 維護與安全

- 後續更新使用個人分支與 Pull Request。
- 發佈新 Image 前確認 OM2M、課程套件及依賴的再散布授權，檢查內容、憑證及資料；不要從執行中的容器 commit。
- 不上傳 .env、Token、om2m-product、資料庫或未審查的測試原始 JSON。
- 若無法取得共享 Image，可依 README 使用本機 Lab product 自行建置。
