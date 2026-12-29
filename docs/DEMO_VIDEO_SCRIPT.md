# SpiceLoop 3 分钟参赛演示视频分镜脚本

> **统一参赛话题**：`#嘉立创EDA AI生态热身赛`  
> **建议时长**：2 分 40 秒 ～ 3 分 10 秒  
> **录制方式**：电脑录屏 + 语音解说（无需出镜、无需专业剪辑）  

---

## 第 1 幕：痛点与项目定位（0:00 – 0:25）
- **画面**：打开 [README.md](file:///C:/Users/Administrator/.gemini/antigravity/scratch/eprj3-spiceloop/README.md) 顶部架构图，再切到浏览器中的 `case1_report.html` 概览。
- **解说词**：
  > “大家好，我是 **SpiceLoop（`eprj3-spiceloop`）** 的作者，参加的是 **#嘉立创EDA AI生态热身赛** AI Agent 赛道。画原理图时，ERC 只能查连线有没有漏，查不出‘电阻通电烧毁、滤波偏频、运放削波、555 频率不准’这些物理错误。SpiceLoop 把 **嘉立创EDA专业版 CLI / `.eprj3`** 和 **真实 `ngspice-47` 物理仿真引擎** 接进闭环，做到先仿真排雷、定位根因、原地改写 `.esch2`、强制过 `lceda-pro format validate`，再重跑验证到 100% 达标。”

## 第 2 幕：环境自检 & 启动零依赖工作台（0:25 – 0:50）
- **画面**：终端运行：
  ```powershell
  .\.venv\Scripts\spiceloop doctor
  .\.venv\Scripts\spiceloop ui
  ```
  浏览器自动打开 `http://127.0.0.1:8765/`，展示右上角绿色 `lceda-pro 4.1.148 ✓` 与 `ngspice 已就绪 ✓` 徽章，以及左侧 12 家大模型厂商下拉菜单。
- **解说词**：
  > “运行 `spiceloop doctor`，自动识别本机 `lceda-pro 4.1.148` 和便携版 `ngspice-47`。执行 `spiceloop ui` 即可打开零依赖本地工作台，内置 12 家全球大模型厂商统一适配和免 Key 的确定性 `physics-guided` 物理梯度模式。”

## 第 3 幕：现场闭环演示 — Case 1 分压过功率 + MC 100% 良率（0:50 – 1:25）
- **画面**：在工作台选中 `case1_voltage_divider_overload`，点击「闭环自愈」，展示报告页：
  - 修复前 `R1=100Ω, R2=39Ω`（0603 功耗利用率 >1000%，上电即烧，MC 良率 `93.3%`）
  - 自动替换为标准 E24 `R1=24k, R2=9.1k`（功耗降到 3.2mW，`V_OUT=3.299V`，蒙特卡洛良率 **100%**，`format validate: PASS`）
- **解说词**：
  > “看 Case 1，12V 转 3.3V ADC 分压，初始用了 100Ω 和 39Ω，功耗超标 10 倍。SpiceLoop 用 `ngspice` 算出真实功耗后，直接搜索最居中的 E24 组合 `24k / 9.1k`，一轮把输出拉到 `3.299V`，蒙特卡洛良率达到 100%，并且通过 `lceda-pro format validate` 零报错校验。”

## 第 4 幕：硬核模拟/定时演示 — Case 5 LM358 削波 & Case 6 NE555 100Hz（1:25 – 2:10）
- **画面**：
  1. 点击 `case5_opamp_noninverting_gain` → 「闭环自愈」：展示单电源 5V LM358 从削波饱和 `~3.65V` 自动调优至 `2.0V` 无削波放大（100% 良率）。
  2. 点击 `case6_ne555_oscillator_timing` → 「闭环自愈」：呼应赛事 555 主题，展示红/绿双曲线方波叠加波形，自动测频并从 ~71Hz 调优收敛到 **100Hz ± 8%**。
- **解说词**：
  > “除了阻容，我们还内置了 `LM358` 运放和 `NE555` 定时器行为级 `.SUBCKT` 宏模型。Case 5 自动识别并消除运放单电源削波；Case 6 呼应赛事 555 入门主题，直接用瞬态过零测频把方波频率从 71Hz 精准调优到 100Hz，报告里红线是修复前、绿线是修复后。”

## 第 5 幕：异常拦截与同题评测收尾（2:10 – 2:45）
- **画面**：
  1. 点击 `case4_missing_gnd_exception`：展示安全拦截 `STATIC_ERROR`（`MISSING_GND`、`INVALID_VALUE`），不崩溃、不乱改文件。
  2. 打开 `outputs/bench/benchmark_report.md` 展示 6 个案例总表与 `README.md` 里的复现命令。
- **解说词**：
  > “遇到缺 GND 或参数写着 `TBD` 的异常工程，第一阶段静态防呆会直接拦截并给出修复建议，绝不崩溃。项目还附带 `spiceloop benchmark` 同题评测脚本和 MCP Server / Agent Skill，欢迎大家试用反馈，记得带话题 `#嘉立创EDA AI生态热身赛`，谢谢！”
