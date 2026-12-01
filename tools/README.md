# 工具脚本

## build_pages.py

从 `../binlookup/data/bin.db` 重建 GitHub Pages 静态页面与 gzip 数据包。

```bash
python tools/build_pages.py
```

如果你把完整 SQLite 放在仓库的 `data/bin.db`，生成器也可以直接使用它。

## test_cardgen.py

生成符合 Luhn 结构的合成测试号：

```bash
python tools/test_cardgen.py --bin 622202 --count 3 --seed 42
python tools/test_cardgen.py --bank "中国工商银行" --type debit --count 5
python tools/test_cardgen.py --bank Revolut --count 3 --json
```

数据库路径：

- 默认：`data/bin.db`
- 可用 `--db` 指定其他 SQLite 文件。

合成号码只用于本地沙盒测试，不代表真实账户或授权凭证。
