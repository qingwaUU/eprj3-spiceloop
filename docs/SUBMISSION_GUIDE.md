# SpiceLoop 参赛提交与 GitHub 推送指南

> **赛事**：嘉立创EDA AI驱动硬件开发 工具生态热身赛  
> **截止时间**：**2027年2月12日**（报名立项与作品提交均在此窗口内）  
> **统一参赛话题**：`#嘉立创EDA AI生态热身赛`  
> **推荐赛道**：**AI Agent 赛道**（单选）  

---

## 一、提交全流程总览（4 步搞定）

1. **赛前 CLI 体验**（如已完成可跳过）：打开最新版嘉立创EDA专业版，用 AI Agent + `easyeda-cli-skill` 跑通官方入门任务。
2. **报名立项**：用你本人嘉立创账号进入活动页，填写下方「二、报名立项表单一键复制内容」，提交人工审核。
3. **公开 GitHub 仓库 + 持续 Commit**：在你的 GitHub 账号新建**公开仓库** `eprj3-spiceloop`，按下方「三、推送 GitHub 的正确姿势」**完整保留 9 个分阶段 Commit 历史**（不要只传单 Commit 压缩包）。
4. **录视频 & 提交作品**：按 [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md) 录制约 3 分钟演示视频（发布到 B 站等公开平台，**简介务必包含 `#嘉立创EDA AI生态热身赛`**），回到活动页提交 **GitHub 公开仓库 URL + 视频链接**。

---

## 二、报名立项表单一键复制内容

### 基本信息
- **项目名称**：`SpiceLoop (eprj3-spiceloop) — 面向嘉立创EDA的SPICE物理仿真与闭环自愈Agent`
- **选择赛道**：`AI Agent 赛道`
- **统一话题**：`#嘉立创EDA AI生态热身赛`

### 用户任务与痛点（直接复制）
```text
传统原理图 ERC/DRC 只能检查连线、浮空与位号冲突，无法发现物理层面的致命电路错误（例如电阻过功率上电烧毁、RC 滤波截止频率偏离、LED 限流不足过流、运放单电源轨削波饱和、NE555 定时频率误差以及阻容批次容差导致的量产良率不足）。本项目面向硬件工程师、高校学生和创客，在投板打样前自动完成真实物理仿真与原地闭环调参。
```

### 嘉立创EDA CLI / `.eprj3` 真实接入方式（直接复制）
```text
1. 跨平台自动探测本机 lceda-pro / easyeda-pro 客户端（已实测 V4.1.148）、bridge doctor 状态与运行模式。
2. 双向解析与原子修改 .eprj3 文件夹工程内的 .esch2 记录流（DOCHEAD/META/CANVAS/COMPONENT/ATTR/WIRE/LINE）；每次原地修改前自动备份，修改后强制执行 `lceda-pro format validate --file <path>`（同时校验顶层 ok 与嵌套 value.ok），若出现 ERROR 自动回滚。
3. 集成无头 CLI 会话封装（open --headless / invoke --code-file），支持调用 SCH_Netlist、SCH_ManufactureData.getSimulationNetlistFile、SCH_SourcePrimitiveComponent.update（过滤保留键并等待 waitForPersistReady / waitForAllDocsConsistent）以及 SCH_Drc.check 联合门禁校验。
4. 同时封装标准 stdio JSON-RPC 2.0 MCP Server（`spiceloop mcp`）与 Agent Skill（`skill/SKILL.md`），可直接接入主流 AI 宿主。
```

### 核心目标与量化验收标准（直接复制）
```text
G1 (20%): 嘉立创EDA CLI 探测与 .eprj3/.esch2 读写校验，全部 6 个测试工程通过 `lceda-pro format validate` 零 ERROR。
G2 (15%): 第一阶段静态防呆排雷，拦截 MISSING_GND、INVALID_VALUE、FLOATING_NODE、LED_NO_CURRENT_LIMIT、TYPEC_MISSING_CC_PULLDOWN、I2C_MISSING_PULLUP。
G3 (25%): 接入真实 ngspice-47 物理求解器（非大模型盲猜），支持 OP / AC / 瞬态（含 LM358 运放与 NE555 定时器行为级 .SUBCKT 宏模型及自动过零测频）/ 蒙特卡洛容差仿真，报告显式标注 `engine: ngspice`。
G4 (25%): 闭环原地调参自愈，全部 5 个正常案例实现 Baseline FAIL -> Healed PASS（E24/E12 标准值 + 70% 热降额 + 蒙特卡洛良率 100%），输出含红/绿前后对比 SVG 波形的单文件 HTML 报告与零依赖本地 Web 工作台（`spiceloop ui`）。
G5 (15%): 异常工况安全拦截（无崩溃返回结构化诊断）+ 内置 12 家全球大模型厂商统一适配与同题基准评测脚本 `spiceloop benchmark`。
```

### 正常与异常验收用例（直接复制）
```text
- Case 1 (正常): case1_voltage_divider_overload — 12V→3.3V ADC 分压过功率与精度自愈（R1=100/R2=39 -> 24k/9.1k，V_OUT=3.299V，MC 良率 100%）
- Case 2 (正常): case2_rc_lowpass_filter — 一阶 RC 低通滤波截止频率调优（159Hz -> 995Hz，目标 1000Hz±5%，MC 良率 100%）
- Case 3 (正常): case3_led_mosfet_driver — 5V 红光 LED + AO3400 NMOS 动态 PWM 驱动限流（33Ω -> 130Ω -> 270Ω，2 轮收敛，I_LED=11.1mA）
- Case 4 (异常): case4_missing_gnd_exception — 缺参考地 GND 且存在参数 TBD，静态排雷安全拦截并返回 MISSING_GND + INVALID_VALUE 修复建议
- Case 5 (正常): case5_opamp_noninverting_gain — LM358 单电源轨削波饱和自愈（3.642V 削波 -> R1=100k→30k，V_OUT=1.9999V，MC 良率 100%）
- Case 6 (正常): case6_ne555_oscillator_timing — NE555 无稳态多谐振荡器 100Hz 调优（70.42Hz -> R2=100k→68k，104.17Hz，占空比 50.0%）
```

---

## 三、交给 Muse 或自行推送 GitHub 的正确姿势（避坑红线）

> [!WARNING]
> **官方红线**：不允许临近截止时把代码以**单个 Commit** 一次性打包上传！务必保留本仓库里已有的 **9 个分阶段 Commit 历史**（使用下面的 `.bundle` 文件即可完整保留）。

### 方法 A：直接从本机推送（推荐）
先在 GitHub 网页新建空仓库 `eprj3-spiceloop`（不要勾选 README / .gitignore / License），然后运行：
```powershell
cd C:\Users\Administrator\.gemini\antigravity\scratch\eprj3-spiceloop

# 改成你自己的 GitHub 用户名和邮箱
git config user.name "<你的GitHub用户名>"
git config user.email "<你的GitHub邮箱>"

git remote add origin https://github.com/<你的GitHub用户名>/eprj3-spiceloop.git
git push -u origin main
```

### 方法 B：交给 Muse 通过 `eprj3-spiceloop-with-history.bundle` 推送
把 `outputs/submission/eprj3-spiceloop-submission-pack.zip` 交给 Muse，并叮嘱它**务必使用里面的 `.bundle` 还原完整 Git 历史后再 push**（不要只解压 `source.zip` 当单次提交）：
```bash
git clone eprj3-spiceloop-with-history.bundle eprj3-spiceloop
cd eprj3-spiceloop
git remote add origin https://github.com/<你的GitHub用户名>/eprj3-spiceloop.git
git push -u origin main
```

> **建议加分动作**：立项通过后到 2027-02-12 截止前，如果你有 DeepSeek / 通义千问 / OpenAI / Gemini / Ollama 等模型 Key，再跑几轮 `spiceloop benchmark --cases examples --providers ...`，把真实评测日志和改进作为新的 Commit 推送到 GitHub，让持续提交记录和模型兼容性加分都更漂亮！

---

## 四、最终提交作品核对清单

- [ ] GitHub 仓库为 **Public（公开）**，评审期内全程可访问
- [ ] 提交历史包含多个真实分阶段 Commit（非单 Commit）
- [ ] `README.md` 为中文，含**目标验收表**、**≥3 个可运行测试用例**（本项目已备 6 个），且包含完整话题 **`#嘉立创EDA AI生态热身赛`**
- [ ] 演示视频公开可播放，展示真实运行输入/输出与异常处理，简介包含 **`#嘉立创EDA AI生态热身赛`**
- [ ] 使用本人嘉立创账号提交，且未误将 `.venv/`、`.tools/` 或任何 API Key 推送至仓库
