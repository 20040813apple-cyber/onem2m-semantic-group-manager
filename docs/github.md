# GitHub 共享操作

## 1. 共用程式碼

建議建立 private repository `onem2m-semantic-group-manager`，邀請組員為 collaborator。先在自己的 Git 設定作者名稱及 GitHub 帳號信箱（可使用 GitHub 提供的 noreply 信箱），再從 repo root 執行：

```bash
git status
git add .
git commit -m "Complete week 1 OM2M platform and group control"
git remote add origin https://github.com/OWNER/onem2m-semantic-group-manager.git
git push -u origin main
```

OWNER 換成實際 GitHub 帳號；若 remote 已存在，先用 git remote -v 確認。不要上傳 .env、token、om2m-product、資料庫或未審查的測試原始 JSON。GitHub repository 僅含程式碼、設定範例及已整理的驗證紀錄。

## 2. 共用 OM2M Image（選用）

現有 Image 名稱為 code-om2m（可先用 docker compose images 確認）。如果希望組員不必另外匯入原本的 IN-CSE product，可在確認 OM2M、內含依賴及課程套件的再散布授權、授權文件與責任後，將經審查的映像發佈至 GitHub Container Registry（GHCR）。請勿將現有執行中的容器 commit 成映像，以免包含資料庫及實驗資料。

在確認授權及目的地之後，使用 GitHub CLI 或 Docker 標準登入互動方式，勿將 token 寫入程式碼或 .env。以下為需要替換 OWNER 的指令範例：

```bash
docker tag code-om2m ghcr.io/OWNER/onem2m-in-cse:1.4.1-week1
docker push ghcr.io/OWNER/onem2m-in-cse:1.4.1-week1
```

使用 private package，確認組員具備讀取權限，並記下 push 的 image digest；正式重現時使用 digest 而非可變 tag。此檔案提供操作規劃，尚未實際發佈映像。

## 3. 組員取得環境

若已有授權的共享 Image：

```bash
git clone https://github.com/OWNER/onem2m-semantic-group-manager.git
cd onem2m-semantic-group-manager
export OM2M_IMAGE=ghcr.io/OWNER/onem2m-in-cse:1.4.1-week1
docker compose -f docker-compose.shared.yml up -d
docker compose -f docker-compose.shared.yml exec app python -m scripts.verify_platform
docker compose -f docker-compose.shared.yml exec app python -m scripts.demo_group
```

私人 package 必須先登入並取得讀取權限。主機 8080 已占用時，可在 .env 中設定 OM2M_PORT=18080；容器內部仍用 8080。此方式只共享映像與程式，而不是兩台電腦的即時 OM2M 資源。

若暫無共享 Image，組員按照 README 的本機 product 匯入流程，使用相同版本的合法 OM2M 編譯成果自行 build。
