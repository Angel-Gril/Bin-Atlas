# bin-atlas

**BIN Atlas** 是一个离线优先的 BIN/IIN 查询与 Luhn 沙盒测试工具包。

- 724,073 条 BIN 记录，覆盖 228 个国家/地区。
- Luhn（Mod-10）结构校验与 CONFIRMED / PLAUSIBLE / INVALID 三态判定。
- 卡组织、卡种、卡级别、发卡行、国家、货币、坐标、预付卡、商业卡、联名卡查询。
- 按 BIN、银行、卡组织、国家/地区、卡种筛选生成**合成测试号**。
- GitHub Pages 静态查询页，数据 gzip 后按需加载，无需后端。

> 所有生成的卡号均为 BIN 前缀 + 随机尾号 + Luhn 校验位，**不对应真实账户**。
> 本工具只用于本地沙盒、支付表单和校验逻辑测试；不验证真实卡片的有效性、余额或授权状态。

## 仓库命名建议

主仓库推荐 **`bin-atlas`**：简短、易记、能表达 BIN/IIN 数据与查询能力，不暗示“真实卡验证”。

可选名称：

- `bin-atlas`（推荐）
- `card-bin-explorer`
- `iin-inspector`
- `binscope`
- `luhn-lab`

如果 `bin-atlas` 已被占用，可以用 `bin-atlas-web` 作为 Pages 仓库、`bin-atlas-data` 作为数据仓库。

## 在线页面

启用 GitHub Pages 后，地址为：

```text
https://<你的 GitHub 用户名>.github.io/bin-atlas/
```

页面支持：

- 输入完整卡号做 Luhn 校验和归属查询。
- 输入 BIN 查发卡行、国家、卡组织、卡级别、联名机构等。
- 按条件生成沙盒测试号。

## 本地运行

不需要安装依赖。使用任意静态 HTTP 服务：

```bash
cd docs
python -m http.server 8000
```

打开 <http://127.0.0.1:8000/>。

直接用浏览器打开 `docs/index.html` 也可以运行，但部分浏览器会限制 `fetch` 读取本地 gzip 文件，推荐用 HTTP 服务。

## 从源数据重建页面

完整 SQLite 已压缩为 `data/bin.db.gz`（约 24 MB）。需要运行本地 CLI 或重建页面时先解压：

```bash
python tools/decompress_db.py
```

然后从源数据重建页面：

```bash
python tools/build_pages.py
```

它会生成：

- `docs/index.html`
- `docs/data/binpack.json.gz`

## 目录结构

```text
bin-atlas/
├─ docs/
│  ├─ index.html
│  ├─ .nojekyll
│  └─ data/
│     └─ binpack.json.gz
├─ tools/
│  └─ build_pages.py
├─ .github/workflows/pages.yml
├─ README.md
├─ LICENSE-CODE
├─ LICENSE-DATA.md
└─ THIRD_PARTY_NOTICES.md
```

## 部署到 GitHub

```bash
git init
git add .
git commit -m "Initial release"
git branch -M main
git remote add origin https://github.com/<你的 GitHub 用户名>/bin-atlas.git
git push -u origin main
```

然后在 GitHub 仓库中：

1. **Settings → Pages**。
2. Source 选择 **GitHub Actions**。
3. 等待 `.github/workflows/pages.yml` 执行完成。

## 数据与许可

- **代码**：MIT，见 `LICENSE-CODE`。
- **数据**：默认按 **GPL-3.0** 处理，见 `LICENSE-DATA.md`。
- 数据来源、用途和许可说明见 `THIRD_PARTY_NOTICES.md`。

特别说明：OpenBIIN 使用 GPL-3.0，NDT-BIN-Database 使用 MIT。不同来源的数据不要统一宣称为 MIT 发布；公开分发前请复核各源条款和署名要求。

完整 SQLite 文件较大时，建议放在 GitHub Release 或 Git LFS，不要直接塞进普通 Git 历史。

## 测试号说明

`test_cardgen.py` 与页面生成器只产生**符合 Luhn 结构的合成号码**，不是实际 PAN，不包含 CVV、有效期或授权信息。不要把它们用于真实支付通道或未获授权的卡验证平台。
