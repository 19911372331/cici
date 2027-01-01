# gyo Vision Pipeline 2.1.0

一套**配置驱动的 AI 图片视觉算法流水线框架**。用 YAML 定义处理流程，内置传统 CV 与深度学习检测节点，支持批量处理、性能分析、HTTP 推理服务。

## ✨ 特性

- **配置驱动**：YAML 定义流水线，无需改代码即可编排算法
- **10 个内置算法节点**：加载、缩放、灰度、轮廓检测、YOLO 检测、可视化、诊断报告、目标裁切、掩码生成、YOLO 预标注
- **可扩展**：写一个函数 + `@register("名字")` 即可注册新节点
- **性能分析**：纳秒级逐阶段计时，生成 HTML 可视化报告
- **本地检测工作台**：拖放图片、查看原图检测框、下载标注图和 JSON，无需安装前端依赖
- **HTTP 推理 API**：支持服务端相对路径与二进制图片上传
- **批量处理**：并行推理、递归目录、失败重试与 JSONL 结果清单
- 自动化测试覆盖流水线、命令行和 HTTP 接口

## 📦 安装

```bash
# Python 3.10+；代码与配置位于 gyo/ 子目录，先进入该目录
cd gyo
pip install -r requirements.txt

# 可选：启用深度学习检测 (yolo_detect)
pip install ultralytics

# 可选：运行测试
pip install pytest
```

## 🚀 快速开始

```bash
# 冒烟验证（合成图）
python main.py --demo

# 处理单张图片
python main.py --image path/to/photo.jpg

# 批量处理目录
python main.py --batch path/to/images/ --output results

# 在浏览器打开 http://127.0.0.1:8080/，按 Ctrl+C 停止服务
python main.py --serve

# 光照不均的浅底暗物，使用局部阈值配方，无需模型
python main.py --config configs/recipes/uneven_light.yaml --image path/to/photo.jpg
```

## 🛠 CLI 用法

| 命令 | 说明 |
|------|------|
| `--version` | 显示版本与环境信息 |
| `--list-stages` | 列出所有已注册算法节点 |
| `--diagram` | 显示当前流水线 ASCII 流程图 |
| `--describe` | 查看每个 stage 的详细说明 |
| `--check [file]` | 检查 YAML、节点名、参数签名以及缩放尺寸、掩码值、轮廓参数等，失败返回 1。省略路径时读取 `--config` 指定的文件。不会加载 YOLO 模型 |
| `--demo` | 合成图冒烟验证（默认模式） |
| `--image <path>` | 单图推理 |
| `--batch <dir>` | 批量处理目录 |
| `--recursive` | 递归扫描批处理子目录，保留相对路径 |
| `--retries <n>` | 每张失败图片额外重试 0 到 5 次，默认为 0 |
| `--manifest` | 按输入顺序将每张图片的结果写入输出目录的 manifest.jsonl |
| `--workers <n>` | 批处理线程数，设为 1 时串行处理 |
| `--profile` | 逐阶段性能分析（生成 HTML 报告） |
| `--serve` | 启动网页工作台和 HTTP 推理服务 |
| `--output <path>` | 单图模式指定可视化文件，批处理模式指定输出目录 |
| `--image-root <dir>` | HTTP 服务允许读取图片的根目录，默认为启动时的工作目录 |
| `--config <file>` | 指定配置文件（默认 `configs/default.yaml`） |

### 批处理与标注

```bash
python main.py --batch path/to/images --output results --workers 4 --recursive --retries 1 --manifest --profile
```

内置传统视觉流水线默认使用最多 4 个线程处理不同图片。默认线程数还受 CPU 数量和输入图片数量限制。显式设定的线程数最多等于图片数。
大图占用内存较多时可以指定 `--workers 1` 或 `--workers 2`。含 YOLO 或自定义节点的流水线使用单线程，避免并发调用同一模型或共享状态。
进度按文件名排序，最后显示成功图片的平均处理时间、整批用时和每秒成功处理的图片数。

加上 `--profile` 后，批处理在输出目录生成 `profile.html`，按节点统计调用次数、失败次数、平均和最长耗时，并列出前 20 条错误。
多线程计时可以重叠，比较批处理速度时请看每秒处理的图片数。单图和演示模式的报告仍在 `outputs/profile.html`。

批处理默认写入输入目录下的 `output/`，也可用 `--output` 指定与输入目录不同的目录。
内置输出节点保留原文件名及扩展名。例如 `a.jpg` 和 `a.png` 分别生成 `a.jpg_vis.jpg` 和 `a.png_vis.jpg`。
启用报告、掩码和裁切后，默认格式下还会生成 `a.jpg_report.jpg`、`a.jpg_mask.png` 和 `a.jpg_crops/`。
单张失败后继续处理其余图片。没有可处理图片或任一图片失败时，退出码为 1。

`--recursive`、`--retries` 和 `--manifest` 可分别配合 `--batch` 使用，默认均关闭。

- 递归扫描会跳过本次输出目录和符号链接。输入 `A/1.png` 和 `B/1.png` 的可视化结果分别保存在 `results/A/1.png_vis.jpg` 和 `results/B/1.png_vis.jpg`。递归模式不允许输出目录包含输入目录。
- 每次重试都从第一个节点重新运行，已落盘的结果不会回滚。若自定义节点有外部副作用，请先确认能否重复执行。性能报告统计全部尝试的节点调用，每张图片仅按最终状态计一次。
- `manifest.jsonl` 使用 UTF-8，每行一条 JSON 记录。整批处理结束后替换上次清单，包括最终失败的图片。字段为相对路径 `source`、成功标志 `ok`、尝试次数 `attempts`、累计耗时 `elapsed_ms`、框数 `count`、错误信息 `error` 和成功时的输出文件 `artifacts`。相对输出路径以命令启动目录为基准。

### 批量生成 YOLO 预标注

```bash
python main.py --batch images --config configs/recipes/prelabel.yaml --output results
```

该配方用传统轮廓生成候选框，不需要模型权重。请在训练前人工复核类别和框的位置。
批量导出按图片扩展名分目录，`a.jpg` 和 `a.png` 的预标注分别写到 `results/labels/jpg/a.txt` 和 `results/labels/png/a.txt`。
单图导出沿用 `out_dir/<图片主文件名>.txt`。准备训练集时需保证图片与标注的相对路径对应。

`yolo_labels` 节点和 `export_yolo_labels` 函数默认仅映射 `{"object": 0}`。多类别时请传入完整的 `class_ids`，例如 `{"cat": 0, "dog": 1}`。
只接受非负整数类别编号。有效框含未映射类别时会报错并保留原文件。
默认可重复导出相同内容，已有不同标注时报错。只有显式设置 `overwrite: true` 才会替换不同的标注。
没有有效框时不写标签，若原文件已存在，流水线节点会提示复核。

### 检测报告与坐标

`visualize` 和 `report` 使用 Pillow 绘制标签。启动时会查找微软雅黑、苹方、Noto Sans CJK 或文泉驿字体。
如果没有找到，统计面板使用英文。需要显示中文类别时，可在运行前指定支持中文的字体，例如在 PowerShell 中运行

```powershell
$env:GYO_FONT = "C:\Windows\Fonts\msyh.ttc"
python main.py --demo
```

报告只统计与图片有交集的有效框，按数量显示前 10 个类别，剩余类别合并为“其他类别”。
轮廓候选框不参与模型置信度计算。类别分布中的百分比表示该类占所有可见框的比例。

默认配置使用 `polarity: auto`，根据图像边缘多数像素的明暗判断背景，适合背景包围目标的场景。
目标占据大部分边缘时建议显式指定 `dark`（浅底暗物）或 `light`（深底亮物）。旧配置不写该参数时沿用 `dark`。

检测框采用左闭右开、上闭下开的 `[x1, y1, x2, y2]` 坐标。
可视化、裁切和掩码会先截取与图片相交的部分，再将起点向下、终点向上取整。
YOLO 标注使用裁剪后的浮点坐标归一化，跳过无效框。若无有效框，导出函数返回 `None` 并保留原文件。

### 光照不均时的轮廓检测

默认 `method: otsu` 沿用全局阈值。遇到背景亮度渐变时，可在 `configs/recipes/uneven_light.yaml` 基础上调整以下参数。该配方适合浅底暗物，若是暗底亮物，将 `polarity` 改为 `light`。

| 参数 | 配方取值 | 作用 |
|------|------|------|
| `method` | `adaptive` | 用局部高斯加权均值作阈值基准 |
| `window` | 51 | 局部窗口边长，3 到 255 的奇数，单位为处理后的像素 |
| `contrast` | 7 | 与局部均值的灰度差阈值，1 到 255 的整数，调高会减少弱对比度响应 |
| `morphology` | 3 | 先开运算去小噪点，再闭运算连接窄缝，0 关闭或使用 3 到 31 的奇数 |
| `max_area_ratio` | 0.8 | 外轮廓面积占整幅图的比例上限 |
| `min_fill` | 0.25 | 外轮廓面积与外接矩形面积之比的下限，过大会过滤细长或凹形目标 |

轮廓节点只输出候选区域。该配方在带噪点和亮度渐变的合成图上做过回归测试，应用到实际图片时请检查漏检和误检。

### 网页工作台与 HTTP 推理服务

运行 `python main.py --serve` 后打开 [本地工作台](http://127.0.0.1:8080/)。点击“开始检测”即可试用内置示例，也可以拖入图片。序号与右侧明细逐一对应。取消“显示检测框”可以查看原图，下载的 PNG 仍包含框。导出 JSON 可取得原图坐标和服务端输出路径。若设置了令牌，在“访问令牌”中填写令牌值即可。

工作台通过 `POST /upload` 发送原始文件字节。接口只接受静态 JPG、PNG、BMP、WebP，限制为 10 MiB、1600 万像素以及单边 8192 像素。服务在内存中解码并按 EXIF 方向校正，不另存上传原件。配置中的报告、裁切等产物仍会写入磁盘。服务端计时从上传图解码后开始。

```bash
curl http://127.0.0.1:8080/upload -H "Content-Type: application/octet-stream" --data-binary "@photo.jpg"
```

默认监听 `127.0.0.1`。请选择存放输入图片的目录，使用相对于该目录的路径请求推理。
`POST /infer` 请求体使用 JSON，最大 64 KiB。支持 JPG、JPEG、PNG、BMP 和 WebP。
若设置环境变量 `GYO_API_TOKEN`，请求 `/infer` 或 `/upload` 时须添加 `Authorization: Bearer <令牌>`。
监听非本机地址时必须设置该变量。服务使用明文 HTTP，跨网络使用时请通过 HTTPS 反向代理访问。

```bash
python main.py --serve --port 8080 --image-root path/to/images
```

```bash
# 健康检查
curl http://localhost:8080/health

# 图片推理
curl -X POST http://localhost:8080/infer \
  -H "Content-Type: application/json" \
  -d '{"image": "photo.jpg"}'
```

返回的 `box` 使用原图像素坐标，顺序为 `[x1, y1, x2, y2]`。`original_size` 为原图宽高，`scale` 为处理后宽高分别与原图宽高的比值。
每次调用生成独立的 `request_id`。例如配置中的 `outputs/vis.jpg` 会写到 `outputs/requests/<request_id>/vis.jpg`。
保留的结果不会自动清理，长期运行时请监控输出目录的磁盘占用。若不需要保存图片，可以移除配置中的输出节点。
轮廓候选框带有 `is_proposal: true`，此时 `score` 保留兼容值 1.0，不能解释为置信度。
```json
{
  "detections": [
    {"label": "object", "score": 1.0, "is_proposal": true, "box": [85.0, 305.0, 196.0, 416.0]}
  ],
  "request_id": "5dad3900c60641e689f2c5027e99451b",
  "count": 1,
  "original_size": [640, 480],
  "scale": [1.0, 1.0],
  "elapsed_ms": 28.7,
  "artifacts": {}
}
```

## ⚙️ 配置 DSL

`configs/default.yaml`：

```yaml
# 每个元素是 {stage名: 参数}，按顺序执行
pipeline:
  - load: {}
  - resize: { max_side: 1280 }                # 等比缩放
  - contour_propose: { min_area: 500, polarity: auto }
  # - yolo_detect: { model: yolov8n.pt, conf: 0.25 }  # 深度学习检测
  - visualize: { out: outputs/vis.jpg }       # 可视化
  - report: { out: outputs/report.jpg }       # 诊断报告
```

### 预置配方（`configs/recipes/`）

| 文件 | 用途 |
|------|------|
| `uneven_light.yaml` | 光照不均的浅底暗物，局部阈值和形态学去噪 |
| `object_detection.yaml` | 传统轮廓与 YOLO 联合检测，需 ultralytics |
| `crop_pipeline.yaml` | YOLO 检测 + 自动裁切 |
| `full_analysis.yaml` | 检测 + 报告 + 掩码 + 裁切，需 ultralytics |
| `debug_profile.yaml` | 调试分析（适合 `--profile`） |
| `prelabel.yaml` | 无需模型的预标注与可视化 |

## 🧠 内置算法节点

| 节点 | 类别 | 说明 |
|------|------|------|
| `load` | IO | 从路径加载图片（兼容中文路径） |
| `visualize` | IO | 绘制检测框并保存 |
| `resize` | 预处理 | 等比缩放至最长边 |
| `grayscale` | 预处理 | 彩色转灰度 |
| `contour_propose` | 传统 CV | 连通域目标候选框提取 |
| `yolo_detect` | 深度学习 | YOLO 目标检测（需 ultralytics） |
| `report` | 诊断 | 统计面板 + 检测结果报告图 |
| `crop_detections` | 数据利用 | 裁切每个目标为独立图片 |
| `mask` | 数据利用 | 生成二值掩码（分割标注） |
| `yolo_labels` | 数据利用 | 导出 YOLO 格式预标注 |

## 🏗 架构

```
main.py                      CLI 与 HTTP 入口
│
├── web/index.html           本地检测工作台
├── vision_core/             核心框架
│   ├── batch.py             批处理与结果清单
│   ├── upload.py            上传图片解码
│   ├── types.py             VisionItem 不可变数据协议
│   ├── stage.py             Stage 注册表（线程安全）
│   ├── pipeline.py          线性编排 + 配置校验
│   └── profiler.py          性能分析器（HTML 报告）
│
├── vision_stages/           内置算法节点
│   ├── io.py / preprocess.py / classical.py / detection.py / advanced.py
│
├── vision_data/             数据工具
│   ├── collect.py           图片归档采集（manifest.csv）
│   └── annotate.py          YOLO 格式标注导出
│
└── configs/                 流水线配置
```

### 核心数据流

```
Image → Stage1 → Stage2 → ... → VisionItem(结果)
         │         │
         └─────────┴─► detections / artifacts / meta
```

每个 stage 接收 `VisionItem`，返回新的 `VisionItem`（不可变，`with_()` 生成新实例）。

## 🔌 扩展新节点

在 `vision_stages/` 下新建文件（或加入现有文件）：

```python
from vision_core.stage import register, Stage
from vision_core.types import VisionItem

@register("my_stage")          # 注册名 = YAML 中使用的名字
def my_stage(param: int = 1) -> Stage:
    def _run(item: VisionItem) -> VisionItem:
        # 处理逻辑...
        return item.with_(artifacts={**item.artifacts, "my_result": "..."})
    return _run
```

然后在 YAML 中引用：

```yaml
pipeline:
  - load: {}
  - my_stage: { param: 42 }
```

## ✅ 测试

```bash
# 全部测试
python -m pytest tests/ -v

# 指定模块
python -m pytest tests/test_advanced.py -v

# 覆盖率
pip install pytest-cov
python -m pytest tests/ --cov=vision_core --cov=vision_stages --cov-report=term
```

## 📁 项目结构

```
gyo/
├── main.py
├── requirements.txt
├── web/                    # 本地检测工作台
├── configs/
│   ├── default.yaml
│   └── recipes/            # 预置配方
├── vision_core/            # 核心框架
├── vision_stages/          # 算法节点
├── vision_data/            # 数据工具
└── tests/                  # 单元测试和集成测试
```

## 📄 许可

MIT License
