[README.md](https://github.com/user-attachments/files/30607855/README.md)
# gyo Vision Pipeline

一套**配置驱动的 AI 图片视觉算法流水线框架**。用 YAML 定义处理流程，内置传统 CV 与深度学习检测节点，支持批量处理、性能分析、HTTP 推理服务。

## ✨ 特性

- **配置驱动**：YAML 定义流水线，无需改代码即可编排算法
- **9 个内置算法节点**：加载、缩放、灰度、轮廓检测、YOLO 检测、可视化、诊断报告、目标裁切、掩码生成
- **可扩展**：写一个函数 + `@register("名字")` 即可注册新节点
- **性能分析**：纳秒级逐阶段计时，生成 HTML 可视化报告
- **HTTP 推理 API**：零额外依赖，开箱即用
- **批量处理**：目录级批量推理 + 进度输出
- **58 个单元测试**，核心模块全覆盖

## 📦 安装

```bash
# Python 3.10+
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
python main.py --batch path/to/images/

# 使用预置配方
python main.py --config configs/recipes/full_analysis.yaml --demo
```

## 🛠 CLI 用法

| 命令 | 说明 |
|------|------|
| `--version` | 显示版本与环境信息 |
| `--list-stages` | 列出所有已注册算法节点 |
| `--diagram` | 显示当前流水线 ASCII 流程图 |
| `--describe` | 查看每个 stage 的详细说明 |
| `--check` | 校验配置文件 |
| `--demo` | 合成图冒烟验证（默认模式） |
| `--image <path>` | 单图推理 |
| `--batch <dir>` | 批量处理目录 |
| `--profile` | 逐阶段性能分析（生成 HTML 报告） |
| `--serve` | 启动 HTTP 推理服务 |
| `--output <path>` | 覆盖可视化输出路径 |
| `--config <file>` | 指定配置文件（默认 `configs/default.yaml`） |

### HTTP 推理服务

```bash
python main.py --serve --port 8080
```

```bash
# 健康检查
curl http://localhost:8080/health

# 图片推理
curl -X POST http://localhost:8080/infer \
  -H "Content-Type: application/json" \
  -d '{"image": "path/to/photo.jpg"}'
```

返回 JSON：
```json
{
  "detections": [
    {"label": "object", "score": 0.95, "box": [85.0, 305.0, 196.0, 416.0]}
  ],
  "count": 1,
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
  - contour_propose: { min_area: 500 }        # 传统 CV 目标候选框
  # - yolo_detect: { model: yolov8n.pt, conf: 0.25 }  # 深度学习检测
  - visualize: { out: outputs/vis.jpg }       # 可视化
  - report: { out: outputs/report.jpg }       # 诊断报告
```

### 预置配方（`configs/recipes/`）

| 文件 | 用途 |
|------|------|
| `object_detection.yaml` | 标准目标检测 |
| `crop_pipeline.yaml` | YOLO 检测 + 自动裁切 |
| `full_analysis.yaml` | 检测 + 报告 + 掩码 + 裁切 |
| `debug_profile.yaml` | 调试分析（适合 `--profile`） |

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

## 🏗 架构

```
main.py                      CLI 入口（12 个模式）
│
├── vision_core/             核心框架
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
├── configs/
│   ├── default.yaml
│   └── recipes/            # 预置配方
├── vision_core/            # 核心框架
├── vision_stages/          # 算法节点
├── vision_data/            # 数据工具
└── tests/                  # 58 个单元测试
```

## 📄 许可

MIT License
