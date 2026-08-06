# 红色印章去除工具

去除图片中的红色印章/红色水印，同时保留印章下方被覆盖的文字（如学号、姓名等）。

## 快速开始

```bash
# 安装依赖
pip install numpy opencv-python-headless

# 基本用法
python remove_red_seal.py 图片.jpg

# 指定输出路径
python remove_red_seal.py 图片.jpg 输出.jpg

# 批量处理目录（递归）
python remove_red_seal.py --dir ./photos

# 批量处理 + 指定输出目录
python remove_red_seal.py --dir ./photos -O ./cleaned
```

## 离线打包（无需网络）

已预打包 Windows 版本，解压即用：

```bash
# 解压
tar xzf seal-remover-win.tar.gz

# Windows CMD 运行
run.bat 图片.jpg
run.bat --dir ./photos
```

首次运行自动创建 venv、安装 wheel，后续秒启动。需要 Python 3.12+ 64位。

## 功能概览

| 模式 | 用法 | 说明 |
|------|------|------|
| 单文件处理 | `python remove_red_seal.py 图片.jpg` | 处理一张图片 |
| 批量处理 | `python remove_red_seal.py --dir ./photos` | 递归处理目录下所有图片 |
| 分析印章 | `python remove_red_seal.py 图片.jpg -a` | 分析印章特征，给出建议参数 |
| 提交样例 | `python remove_red_seal.py --sample 印章图.jpg` | 自动分析并保存最优参数 |
| 查看参数 | `python remove_red_seal.py --show-params` | 显示当前保存的参数 |
| 恢复默认 | `python remove_red_seal.py --reset` | 清除保存的参数 |

## 工作流程

### 1. 先提交样例（推荐）

挑一张代表性印章图片作为样本，自动分析并保存参数：

```bash
python remove_red_seal.py --sample 印章样本.jpg
```

输出内容包括：

- 图片尺寸和红色像素统计（>5, >10, >20, >30, >50 各阈值像素数）
- 印章中心区域 BGR 颜色
- 最红像素 BGR 和最大红度值
- 背景色
- 印章类型判断和建议参数

参数保存到 `~/.hermes/seal_params.json`，后续所有处理自动使用。

### 2. 批量/单文件处理

提交样例后直接处理即可，无需每次指定参数：

```bash
# 批量处理整个目录（递归查找 jpg/jpeg/png/bmp/tiff/webp）
python remove_red_seal.py --dir ./photos

# 输出到指定目录，保留子目录结构
python remove_red_seal.py --dir ./photos -O ./cleaned

# 单文件处理
python remove_red_seal.py 图片.jpg
```

批量模式输出格式：`原文件名_cleaned.扩展名`

### 3. 微调参数

如果自动参数不够理想，手动覆盖：

```bash
python remove_red_seal.py 图片.jpg -b 6.0 -m 1.3 -e 2
```

CLI 显式参数 > 已保存参数 > 默认值。

## 参数说明

### 检测参数

| 参数 | 默认 | 说明 |
|------|------|------|
| `-r`, `--red-threshold` | 5 | 红色检测阈值。`R - max(G,B)` 超过此值判定为红色。**越小检测越多**，也更容易误伤 |
| `-d`, `--dark-threshold` | 60 | 文字保护阈值。`max(R,G,B)` 低于此值的像素视为文字，不修改。**越小保护越少** |

### 形态学参数

| 参数 | 默认 | 说明 |
|------|------|------|
| `-c`, `--morph-close` | 3 | 形态学闭合迭代次数。连接邻近印章碎片、填充小孔。设为 0 跳过 |
| `-e`, `--morph-dilate` | 0 | 形态学膨胀迭代次数。**用于细笔划印章**，将分散的红色笔划连成一片。设为 0 跳过 |
| `-k`, `--kernel-size` | 5 | 形态学核大小。控制膨胀/闭合的作用半径 |
| `-f`, `--feather` | 7 | 边缘羽化半径。越大过渡越平滑，设为 0 不羽化 |

### 亮度参数

| 参数 | 默认 | 说明 |
|------|------|------|
| `-b`, `--boost-cap` | 5.0 | 亮度提升上限倍数。越大印章区域越白。范围建议 2.0~8.0 |
| `-m`, `--boost-mid` | 1.2 | 中间灰度二次提亮系数。1.0 不额外提亮。范围建议 1.0~1.5 |

## 印章类型与参数指南

### 类型一：淡色大面积印章（学籍卡、证明文件）

**特征：**
- 淡红色半透明覆盖，R 仅比 G/B 高 20~40
- 印章覆盖大面积，边缘模糊

**推荐参数（默认即可）：**
```bash
python remove_red_seal.py image.jpg
```

如果印章残留灰色较重，调大亮度：
```bash
python remove_red_seal.py image.jpg -b 6.0 -m 1.3
```

---

### 类型二：细笔划亮红印章（印章文字、五角星图案）

**特征：**
- 亮红色细线条，R 远高于 G/B（差 100+）
- 印章由分散的红色笔划组成，不连片

**推荐参数：**
```bash
python remove_red_seal.py image.jpg -e 2 -k 3 -c 1 -m 1.3
```

**为什么这样调：**
- `-e 2`：膨胀 2 次连接分散的红色笔划
- `-k 3`：较小的核，精准连接细线
- `-c 1`：轻量闭合填充碎片间小孔
- `-m 1.3`：额外提亮中间灰色

如果去除不干净，加大膨胀：
```bash
python remove_red_seal.py image.jpg -e 3 -k 5 -c 2
```

---

### 类型三：极淡印章

**特征：**
- 几乎看不见的浅红色，R 只比 G/B 高 5~15

**推荐参数：**
```bash
python remove_red_seal.py image.jpg -r 2 -c 1 -b 6.0
```

---

### 类型四：深色暗红印章

**特征：**
- 暗红色，所有通道都较低，文字和印章颜色接近

**推荐参数：**
```bash
python remove_red_seal.py image.jpg -r 8 -d 50 -b 4.0
```

---

## 调参流程

```
1. --sample       → 提交样本，自动分析并保存参数
2. 批量/单文件    → 直接处理，查看效果
3. 不满意则调整:
   - 印章残留多      → 降低 -r，增加 -c / -e
   - 文字丢失        → 提高 -d，减小 -e
   - 印章区不够白    → 加大 -b / -m
   - 边缘过渡生硬    → 加大 -f
   - 非印章区被误改  → 提高 -r，减小 -c / -e
4. --reset        → 不满意可重置参数
```

## 原理

```
R 通道 ──→ 检测红度 (R - max(G,B) > 阈值)
                │
                ├── 红色区域 ──→ 形态学处理 ──→ 羽化
                │
G 通道 ──→ 文字检测 (max(R,G,B) < 暗度阈值) ──→ 保护
                │
                └── 印章非文字区 ──→ G通道重建 + 亮度提升 ──→ 输出
```

红色印章主要影响 RGB 的 R 通道，对 G 和 B 影响较小。印章下的黑色文字在所有通道都会降低亮度。因此利用 G 通道信息可以"透视"红色覆盖层，还原下方内容。
