# file-dupes

一个只读的通用重复文件扫描小工具：递归扫描你指定的文件夹，按文件内容找出完全相同的文件组，列出每组占用了多少空间、其中多余副本占了多少，并标出建议保留的那一份。

**它只报告结果，不会删除、移动、改名或修改任何文件。**

## 功能与安全保证

- **完全只读**：没有任何删除、移动或写入参数；不会改动你的文件，也不会在扫描目录里创建文件。
- **通用文件类型**：不限于照片，文档、压缩包、脚本、无扩展名文件等所有普通文件都会参与比较。
- **精确判重**：先按文件大小分组，再对大小相同的文件计算完整内容的 SHA-256；只有大小和 SHA-256 都相同才算重复。
- **空间占用清晰**：总体汇总重复组共占空间、多余副本数量和占用；每组单独列出“本组共占多少（几份 × 单份大小）”和“多余副本占多少”。
- **给出保留建议**：每组标出“建议保留”和“重复副本”；建议规则是修改时间最早优先，并列时文件名更短、路径更短优先。这只是建议，工具不会替你操作。
- **递归扫描多个文件夹**：可以同时传多个目录；重复传入或互相包含的目录会自动去重，每个文件只扫描一次。
- **跳过特殊项**：隐藏文件和隐藏目录（`.` 开头）、符号链接、0 字节文件，以及后缀为 `.crdownload`、`.part`、`.download` 的未完成下载不参与扫描。
- **出错不中断**：个别文件或目录无法读取时，会在标准错误里提醒并跳过，其余文件继续扫描。
- **零第三方运行时依赖**：只需要 Python 3.10 或更高版本。

## 重复判定与建议保留规则

- 只认**内容完全相同**的文件：文件名、所在文件夹、扩展名可以不同，只要字节内容和大小完全一致，就会归入同一组。
- 文件大小相同但内容不同，不算重复；本工具不做相似图片、相似文档识别。
- 重复组按“多余副本占用空间”从大到小排序；占用相同时再按“整组占用空间”、单份大小和哈希排序。
- 每组文件按以下顺序排列，排在第一的标为“建议保留”：
  1. 修改时间最早；
  2. 修改时间相同，文件名更短；
  3. 文件名长度相同，完整路径更短；
  4. 仍然相同，按路径字典序。
- 工具按路径逐个扫描普通文件，不专门识别硬链接或云盘占位文件；判断的是文件内容是否完全一致。

## 安装

需要 Python 3.10 或更高版本。

```bash
git clone https://github.com/2109588316/file-dupes.git
cd file-dupes

python3 -m venv .venv
source .venv/bin/activate  # Windows 使用 .venv\Scripts\activate

python -m pip install -e .
```

安装完成后可以直接使用 `file-dupes` 命令，也可以用 `python -m file_dupes`。如果只想安装而不改动源码，把 `python -m pip install -e .` 换成 `python -m pip install .` 即可。

## 使用方法

```bash
file-dupes ~/Downloads                       # 扫描一个文件夹
file-dupes ~/Downloads ~/Desktop/旧文件      # 同时扫描多个文件夹
python -m file_dupes ~/Downloads             # 不安装命令时在仓库目录运行
```

### 命令行选项

| 参数 | 说明 |
| --- | --- |
| `FOLDER [FOLDER ...]` | 要扫描的文件夹，至少传一个；会递归扫描子文件夹。 |
| `-h`, `--help` | 显示帮助信息。 |

输出分两部分：扫描结果和重复组打印到标准输出（stdout），无法读取项目的提醒打印到标准错误（stderr）。退出码：扫描正常完成返回 `0`（即使有部分文件读取提醒）；文件夹不存在或路径不是文件夹返回 `1`；缺少参数由命令行解析返回 `2`。

## 真实例子

下面的例子只在临时目录里创建几个假文件，不会碰真实文件夹，命令可以直接复制执行。先准备临时目录：

```bash
export DEMO=$(mktemp -d)
python3 - <<'PY'
import os
from datetime import datetime
from pathlib import Path

root = Path(os.environ["DEMO"])
files = {
    "报告.pdf": ("same-report-content", datetime(2026, 12, 1, 10, 0)),
    "报告 (1).pdf": ("same-report-content", datetime(2026, 12, 2, 10, 0)),
    "旧下载/报告 (2).pdf": ("same-report-content", datetime(2026, 12, 3, 10, 0)),
    "资料包.zip": ("same-zip-content", datetime(2026, 11, 20, 10, 0)),
    "资料包 - 副本.zip": ("same-zip-content", datetime(2026, 11, 21, 10, 0)),
    "其他.pdf": ("diff-report-content", datetime(2026, 12, 4, 10, 0)),
    "notes.txt": ("unique-notes", datetime(2026, 12, 5, 10, 0)),
    "下载中.zip.part": ("same-zip-content", datetime(2026, 12, 6, 10, 0)),
    ".DS_Store": ("same-report-content", datetime(2026, 12, 7, 10, 0)),
}
for name, (content, moment) in files.items():
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    timestamp = moment.timestamp()
    os.utime(path, (timestamp, timestamp))
PY
```

运行扫描：

```bash
file-dupes "$DEMO"
```

输出（`/tmp/...` 的临时路径会因机器而异）：

```text
重复文件扫描结果（只读，不会删除、移动或修改任何文件）
扫描文件夹：
  /tmp/file-dupes-demo.e2mwab
扫描文件：7 个（共 120 B）

建议保留规则：修改时间最早；并列时文件名更短、路径更短优先
发现 2 组重复文件：涉及 5 个文件，重复组共占 89 B，其中多余副本 3 个、占 54 B

第 1 组：3 份相同文件，每份 19 B
  本组共占 57 B（3 份 × 19 B），其中多余副本 2 份、占 38 B
  SHA-256：4fc82b0cbc4ef911…
  [建议保留] /tmp/file-dupes-demo.e2mwab/报告.pdf（修改时间 2026-12-01 10:00:00）
  [重复副本] /tmp/file-dupes-demo.e2mwab/报告 (1).pdf（修改时间 2026-12-02 10:00:00）
  [重复副本] /tmp/file-dupes-demo.e2mwab/旧下载/报告 (2).pdf（修改时间 2026-12-03 10:00:00）

第 2 组：2 份相同文件，每份 16 B
  本组共占 32 B（2 份 × 16 B），其中多余副本 1 份、占 16 B
  SHA-256：ca812c53fdf3b91a…
  [建议保留] /tmp/file-dupes-demo.e2mwab/资料包.zip（修改时间 2026-11-20 10:00:00）
  [重复副本] /tmp/file-dupes-demo.e2mwab/资料包 - 副本.zip（修改时间 2026-11-21 10:00:00）

提示：本工具只读扫描，只列出重复组和建议保留副本，不会删除、移动或修改任何文件。
```

结果说明：

- 共扫描 7 个文件。`报告.pdf`、`报告 (1).pdf`、`旧下载/报告 (2).pdf` 内容完全相同，是第 1 组；本组三份共占 57 B，其中两份多余副本占 38 B，最早修改的 `报告.pdf` 被标为“建议保留”。
- `资料包.zip` 和 `资料包 - 副本.zip` 是第 2 组，两份共占 32 B，多余副本占 16 B。
- `其他.pdf` 和 `报告.pdf` 大小都是 19 B，但内容不同，所以没有被误判为重复。
- `下载中.zip.part` 是未完成下载，`.DS_Store` 是隐藏文件，都不参与扫描；`notes.txt` 只有一份，不是重复。
- 两组重复文件合计占 89 B，其中多余副本 3 个、占 54 B；运行结束后，临时目录里的文件、内容和修改时间都没有任何变化。

`SHA-256` 一行只显示哈希前 16 位方便阅读；判重时内部比较的是完整 SHA-256。

## 开发与测试

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
```

测试全部在临时目录中进行，不会读取真实文件夹，也不包含私人文件。覆盖所有文件类型递归扫描、隐藏项/符号链接/空文件/未完成下载跳过、重叠与重复目录去重、精确重复与“同大小不同内容”区分、每组与总体占用统计、建议保留排序、只读快照校验、哈希读取失败提醒、CLI 输出、退出码和参数错误。当前测试结果：`27 passed`。

## 项目结构

```text
file-dupes/
├── src/file_dupes/
│   ├── __init__.py        # 包导出
│   ├── __main__.py        # python -m file_dupes 入口
│   ├── cli.py             # 命令行参数、输出格式化
│   └── core.py            # 扫描、SHA-256 计算、重复分组与占用统计
├── tests/
│   ├── test_cli.py
│   └── test_core.py
├── pyproject.toml
└── README.md
```
