# 可选数据目录

完整的 `bin.db` 文件较大，不建议直接提交到普通 Git 历史。

你可以选择：

- 作为 GitHub Release 附件发布；
- 使用 Git LFS；
- 仅提交 `docs/data/binpack.json.gz`，供 Pages 使用。

`tools/test_cardgen.py` 默认读取此目录下的 `bin.db`。
