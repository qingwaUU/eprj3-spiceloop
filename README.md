# SpiceLoop (`eprj3-spiceloop`)

> **面向嘉立创EDA专业版（`.eprj3` / `.esch2`）的全自动 SPICE 物理仿真、根因定位与原地调参闭环 AI Agent**  
> **统一参赛话题**：`#嘉立创EDA AI生态热身赛`  
> **参赛赛道**：AI Agent 赛道  
> **开源协议**：Apache-2.0  

---

## 一、为什么需要 SpiceLoop？

传统原理图 **ERC / DRC** 只能检查“是否连线、是否浮空、位号是否冲突”，**无法发现物理层面的致命电路错误**：

- **电阻过功率烧毁**：12V → 3.3V ADC 分压用了 `100Ω / 39Ω`（0603, 0.1W 额定），静态电压看似接近 3.3V，实际功耗高达 **0.86W**，通电即冒烟；
- **滤波器截止频率偏离**：RC 低通滤波器误选 `10kΩ / 100nF`，实测 `-3dB` 截止频率 `159Hz`，偏离目标 `1000Hz` 逾 6 倍；
- **LED / MOSFET 驱动过流**：5V 红光 LED 误用 `33Ω` 限流电阻，导通瞬间电流超 **90mA** 击穿灯珠；
- **批次容差良率不足**：阻容 ±5% / ±10% 分布导致量产一致性超差。

**SpiceLoop** 拒绝让大模型“凭感觉猜电路”，而是构建了一条 **确定性物理仿真 + 灵敏度梯度 + AI 根因诊断 + 嘉立创EDA 门禁闭环**：

```mermaid
flowchart LR
    A[".eprj3 / .esch2 原理图"] --> B["Stage 1: 静态防呆排雷"]
    B -->|致命错误| X["安全拦截并输出修复建议"]
    B -->|通过| C["自动 SPICE 建模"]
    C --> D["ngspice 物理仿真<br/>OP / AC / TRAN / Monte Carlo"]
    D --> E["指标评估 + 降额检查 + 灵敏度排序"]
    E -->|未达标| F["AI Agent / 物理梯度<br/>提出 E24/E12 补丁"]
    F --> G["原子改写 .esch2<br/>+ lceda-pro format validate 门禁"]
    G -->|校验失败| R["自动回滚"]
    G -->|校验通过| D
    E -->|全部达标| H["HTML 报告 (SVG 对比波形)<br/>+ 可复现 JSON 日志"]
```

---

## 二、核心目标验收表

| 编号 | 核心目标 | 完成状态 | 验收证明 |
| --- | --- | --- | --- |
| G1 | 嘉立创EDA CLI (`lceda-pro`) 探测、`.eprj3`/`.esch2` 解析与 `format validate` 门禁 | ✅ 已实现 | `spiceloop doctor`、`tests/test_eda.py` |
| G2 | Stage-1 静态防呆排雷（缺地、无效参数、浮空、LED 无限流、Type-C CC、I2C 上拉等） | ✅ 已实现 | `case4_missing_gnd_exception`、`tests/test_static_guard.py` |
| G3 | 真实 `ngspice` 批处理仿真引擎（OP / AC / TRAN / Monte Carlo N=30） | ✅ 已实现 | 所有报告显式标注 `engine: ngspice` |
| G4 | 闭环原地调参自愈（Baseline FAIL → Healed PASS + E24/E12 + 70% 热降额 + SVG 波形 HTML 报告） | ✅ 已实现 | Case 1 / Case 2 / Case 3 全自动闭环收敛 |
| G5 | 12 家全球大模型厂商统一适配与同题基准评测 + MCP Server + Agent Skill | ✅ 已实现 | `spiceloop benchmark`、`spiceloop mcp`、`skill/SKILL.md` |

---

## 三、快速安装与环境自检

### 1. 环境要求
- Windows 10/11（亦支持 macOS / Linux）
- Python >= 3.10
- **嘉立创EDA专业版桌面客户端** V4.1.70+（推荐 V4.1.118+，已实测 V4.1.140 / V4.1.148）
- **必须安装真实 `ngspice`**：

> [!IMPORTANT]
> **SpiceLoop 默认强制要求真实 `ngspice` 物理求解器**（如 `ngspice-47`）。若未安装 `ngspice`，`spiceloop analyze` / `heal` / `benchmark` 会**直接返回 `status: SIM_ERROR` 并明确报错退出**，绝不会悄悄回退并输出假 `PASS`。（仅在明确调试纯线性阻容电路时，才可显式传入 `--allow-fallback`。）

### 2. 安装步骤
```powershell
git clone <your-repo-url>
cd eprj3-spiceloop

python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"

# 自动下载并配置官方便携版 ngspice 64 位求解器（存放于 .tools/ngspice/，不进入 Git）
.\.venv\Scripts\spiceloop setup-ngspice

# 自检 lceda-pro CLI 与 ngspice 状态
.\.venv\Scripts\spiceloop doctor
```

---

## 四、6 个可直接运行的测试案例

> 所有案例 `.esch2` 文件均已通过真实 `lceda-pro format validate --file <path>` 校验（**0 ERROR**）。  
> 运行时建议使用 `--out-dir` 输出到副本目录，避免污染 `examples/` 原始基线文件。  
> 也可以直接启动零依赖交互工作台 **`.\.venv\Scripts\spiceloop ui`**（默认 `http://127.0.0.1:8765/`），一键点选任意案例查看实时 SVG 对比波形报告。

### Case 1：12V → 3.3V 分压电路过功率与精度自愈（DC OP + 热降额 + Monte Carlo）
```powershell
.\.venv\Scripts\spiceloop heal examples/case1_voltage_divider_overload `
  --spec examples/case1_voltage_divider_overload/spec.yaml `
  --out-dir outputs/demo/case1 `
  --report outputs/demo/case1_report.html `
  --json outputs/demo/case1_trace.json
```
- **预期结果**：初始 `R1=100Ω / R2=39Ω` 过热烧毁且 MC 良率不足 → 自动搜索 E24 `24k / 9.1k` → `V_OUT≈3.299V`、`P(R1)/P(R2)<0.004W`、**Monte Carlo 良率 100%**。

### Case 2：一阶 RC 低通滤波器截止频率调优（AC 扫频 + 双曲线 Bode 图）
```powershell
.\.venv\Scripts\spiceloop heal examples/case2_rc_lowpass_filter `
  --spec examples/case2_rc_lowpass_filter/spec.yaml `
  --out-dir outputs/demo/case2 `
  --report outputs/demo/case2_report.html `
  --json outputs/demo/case2_trace.json
```
- **预期结果**：初始 `fc≈159Hz` → 自动调参为 E24 `1.6kΩ` → `fc≈995Hz`、**Monte Carlo 良率 100%**。

### Case 3：5V 红光 LED + AO3400 NMOS PWM 驱动限流自愈（动态瞬态方波）
```powershell
.\.venv\Scripts\spiceloop heal examples/case3_led_mosfet_driver `
  --spec examples/case3_led_mosfet_driver/spec.yaml `
  --out-dir outputs/demo/case3 `
  --report outputs/demo/case3_report.html `
  --json outputs/demo/case3_trace.json
```
- **预期结果**：初始 `R1=33Ω` 过流 >80mA → 2 轮收敛至 `270Ω` → `I_LED≈11.1mA`、`P(R1)<0.07W`，报告含动态 PWM 脉冲电流波形对比。

### Case 4：异常工况安全拦截（缺 GND + 无效参数 `TBD`）
```powershell
.\.venv\Scripts\spiceloop heal examples/case4_missing_gnd_exception `
  --spec examples/case4_missing_gnd_exception/spec.yaml `
  --out-dir outputs/demo/case4 `
  --report outputs/demo/case4_report.html `
  --json outputs/demo/case4_trace.json
```
- **预期结果**：无崩溃返回退出码 `2` 与 `status: STATIC_ERROR`，精准检出 `MISSING_GND` 与 `INVALID_VALUE`。

### Case 5：LM358 同相放大器单电源削波饱和自愈（行为级 `.SUBCKT`）
```powershell
.\.venv\Scripts\spiceloop heal examples/case5_opamp_noninverting_gain `
  --spec examples/case5_opamp_noninverting_gain/spec.yaml `
  --out-dir outputs/demo/case5 `
  --report outputs/demo/case5_report.html `
  --json outputs/demo/case5_trace.json
```
- **预期结果**：单电源 5V 下初始 `11x` 增益发生轨削波（实测 `~3.65V`）→ 自动搜寻最优 E24 反馈比至 `4.0x` → `V_OUT≈2.00V`、**Monte Carlo 良率 ≥ 95%**。

### Case 6：NE555 无稳态多谐振荡器频率调优（100Hz，呼应赛事 555 主题）
```powershell
.\.venv\Scripts\spiceloop heal examples/case6_ne555_oscillator_timing `
  --spec examples/case6_ne555_oscillator_timing/spec.yaml `
  --out-dir outputs/demo/case6 `
  --report outputs/demo/case6_report.html `
  --json outputs/demo/case6_trace.json
```
- **预期结果**：初始 `R1=1k / R2=100k / C1=100nF`（约 `71Hz`）→ 自动瞬态过零测频并调优 `R2` → 方波频率收敛至 `100Hz ± 8%`，报告展示红/绿方波叠加对比。

---

## 五、12 家全球大模型厂商同题评测

SpiceLoop 内置统一适配层，可在**同一版本、同一测试集（Cases 1–4）**下评测以下 12 家厂商：

| Provider 标识 | 厂商 | 环境变量 | 默认模型 |
| --- | --- | --- | --- |
| `deepseek` | DeepSeek | `DEEPSEEK_API_KEY` | `deepseek-chat` |
| `qwen` | 阿里通义千问 | `DASHSCOPE_API_KEY` | `qwen-plus` |
| `zhipu` | 智谱 GLM | `ZHIPU_API_KEY` | `glm-4-plus` |
| `moonshot` | 月之暗面 Kimi | `MOONSHOT_API_KEY` | `moonshot-v1-8k` |
| `volcengine` | 火山方舟豆包 | `ARK_API_KEY` | `doubao-1-5-pro-32k` |
| `minimax` | MiniMax | `MINIMAX_API_KEY` | `MiniMax-Text-01` |
| `siliconflow` | 硅基流动 | `SILICONFLOW_API_KEY` | `deepseek-ai/DeepSeek-V3` |
| `openai` | OpenAI | `OPENAI_API_KEY` | `gpt-4o-mini` |
| `anthropic` | Anthropic Claude | `ANTHROPIC_API_KEY` | `claude-3-5-sonnet-20241022` |
| `gemini` | Google Gemini | `GEMINI_API_KEY` | `gemini-2.5-flash` |
| `grok` | xAI Grok | `XAI_API_KEY` | `grok-2-latest` |
| `ollama` | Ollama 本地模型 | `OLLAMA_BASE_URL` | `qwen2.5:7b` |

运行评测命令：
```powershell
# 离线零 API Key 回归基准
.\.venv\Scripts\spiceloop benchmark --cases examples --providers physics-guided --out-dir outputs/bench

# 多厂商同题对比（先配置对应厂商 API Key 环境变量）
.\.venv\Scripts\spiceloop benchmark --cases examples --providers physics-guided,deepseek,qwen,openai,gemini --out-dir outputs/bench
```
评测产出：`outputs/bench/benchmark_results.json` 与 `outputs/bench/benchmark_report.md`。

---

## 六、MCP Server 与 Agent Skill 接入

- **启动 MCP 服务**（stdio JSON-RPC 2.0，暴露 `spiceloop_doctor` / `spiceloop_analyze` / `spiceloop_heal`）：
  ```powershell
  .\.venv\Scripts\spiceloop mcp
  ```
- **Agent Skill**：仓库内置 [skill/SKILL.md](skill/SKILL.md)，兼容 Claude Code、Antigravity、Codex、Trae、DSH 等支持 `SKILL.md` 的 Agent 平台。

---

## 七、运行自动化测试

```powershell
.\.venv\Scripts\pytest -v
```

---

## 致谢与话题
`#嘉立创EDA AI生态热身赛`
