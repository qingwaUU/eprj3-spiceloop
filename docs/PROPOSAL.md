# 立项申请书：SpiceLoop (`eprj3-spiceloop`)

> **赛事**：嘉立创EDA AI驱动硬件开发 工具生态热身赛  
> **赛道**：AI Agent 赛道  
> **统一参赛话题**：`#嘉立创EDA AI生态热身赛`  
> **开源协议**：Apache-2.0  

---

## 一、项目定位与核心价值

**SpiceLoop（`eprj3-spiceloop`）** 是一款面向 **嘉立创EDA 专业版（`lceda-pro`）** 与 **`.eprj3` / `.esch2`** 工程文件的开源 **SPICE 物理仿真、根因定位与原地调参闭环 Agent**。

### 要解决的真实硬件工程痛点
传统原理图 **ERC/DRC** 只能检查“有没有连线、有没有浮空、有没有位号冲突”，**完全无法发现物理层面的致命电路错误**：
- 分压电阻选得太小，静态电压看似接近 3.3V，实际贴片 0603 电阻功率高达 0.86W 上电秒烧；
- RC 低通滤波器算错阻容，截止频率偏离目标 6 倍；
- LED 驱动回路限流电阻过小，MOS 管导通瞬间电流超 90mA 击穿灯珠；
- 批次阻容容差（±5% / ±10%）导致量产良率不足。

而市面上仅把网表扔给大模型“看图猜错”的工具往往产生严重幻觉。**SpiceLoop** 将**真实物理求解器（`ngspice`）**、**数值灵敏度分析**、**E24/E12 标准器件库**、**AI 根因诊断**与 **嘉立创EDA CLI / `.eprj3` 双向闭环**深度结合：

> **读取 `.eprj3` 原理图 → 静态防呆排雷 → 自动匹配 SPICE 模型 → `ngspice` DC/AC/瞬态/蒙特卡洛仿真 → 定位根因元件与灵敏度排序 → AI 提出 E24/E12 修改方案 → 原地改写原理图 → `lceda-pro format validate` / `SCH_Drc` 门禁校验 → 重跑仿真直至 100% 达标 → 输出含对比波形的 HTML 工程报告**。

---

## 二、目标用户与使用场景

- **硬件工程师 / 嵌入式开发者**：在投板打样前自动验证电源分压、滤波、LED/MOS 驱动等关键子电路的物理指标与热降额余量。
- **电子信息类高校学生 / 创客**：避免画完板子焊接通电才冒烟，直观看到“修改前后仿真波形对比”。
- **AI Agent 生态开发者**：通过 MCP Server 或 `SKILL.md` 将 SpiceLoop 作为确定性物理验证子工具接入 Claude Code、Codex、Trae、DSH、Antigravity 等 Agent 平台。

---

## 三、嘉立创EDA CLI / Source API / `.eprj3` 真实接入方式

1. **客户端跨平台探测**：自动检测 `lceda-pro` / `easyeda-pro` 安装路径、版本（实测本机 `4.1.140`）、`doctor` 桥接状态与 `mode query` 运行模式。
2. **`.eprj3` / `.esch2` 双向解析与原子修改**：
   - 解析 `.eprj3` 文件夹工程内的 `.esch2` 记录流（`DOCHEAD`、`COMPONENT`、`ATTR`、`WIRE`、`LINE`、`PIN` 等）与 JLCEDA JSON 网表，构建标准电气连接图 `CircuitGraph`。
   - 每次原地修改前自动创建快照备份，修改后强制执行 **`lceda-pro format validate --file <path>`** 校验顶层 `ok` 与嵌套 `value.ok`，一旦出现 ERROR 自动回滚。
3. **在线 CLI / Source API 集成**：
   - 支持通过 `lceda-pro open --headless` 会话调用 `SCH_Netlist` / `SCH_ManufactureData.getSimulationNetlistFile` 导出网表。
   - 支持通过 `SCH_SourcePrimitiveComponent.update` 原地更新元件参数（严格规避保留键限制），并按规范等待 `waitForPersistReady` / `waitForAllDocsConsistent`。
   - 支持调用 `eda.sch_Drc.check(true, false, true)` 进行官方 DRC 联合门禁验证。
4. **MCP Server 与 Agent Skill 封装**：提供标准 stdio JSON-RPC 2.0 MCP 服务（`spiceloop mcp`）与 `skill/SKILL.md`，可供主流 AI 宿主直接调用。

---

## 四、核心目标与量化验收表

| 编号 | 核心目标 | 量化验收标准 | 权重 |
| --- | --- | --- | --- |
| G1 | 嘉立创EDA CLI 与 `.eprj3` 真实集成 | 自动探测 `lceda-pro`；解析 `.eprj3`/`.esch2`；所有修改通过 `format validate` 校验且零 ERROR | 20% |
| G2 | 第一阶段静态防呆排雷 | 准确拦截 `MISSING_GND`、`INVALID_VALUE`、`LED_NO_CURRENT_LIMIT`、`TYPEC_MISSING_CC_PULLDOWN`、`I2C_MISSING_PULLUP` 等高频隐患 | 15% |
| G3 | 真实 `ngspice` 多域物理仿真引擎 | 自动生成并执行 DC 工作点、AC 扫频、瞬态响应、蒙特卡洛容差仿真（N=30），报告显式标注 `engine: ngspice` | 25% |
| G4 | AI 根因定位与闭环原地自愈 | 3 个正常测试案例全部实现 **Baseline FAIL → Healed PASS**（指标达标、功率满足 70% 降额、E24/E12 标准值），自动生成 diff 与前后对比 SVG 波形 HTML 报告 | 25% |
| G5 | 异常处理与多模型兼容评测 | 异常案例无崩溃、返回结构化诊断；内置 **12 家全球大模型厂商**统一适配层与同题同版本评测脚本 `spiceloop benchmark` | 15% |

---

## 五、正常与异常验收用例

| 用例 | 类型 | 初始缺陷 | 预期验收结果 |
| --- | --- | --- | --- |
| **Case 1**: `case1_voltage_divider_overload` | 正常闭环 | 12V→3.3V ADC 分压，`R1=100Ω / R2=39Ω`（0603, 0.1W 额定），功耗超标烧毁且电压偏高 | `ngspice` DC+MC 检出超功率与偏差 → 自动替换为低功耗 E24 阻值 → `V_OUT` 在 `3.3V ± 3%`、`P(R1)/P(R2) < 0.07W`、良率 ≥95% |
| **Case 2**: `case2_rc_lowpass_filter` | 正常闭环 | 一阶 RC 低通滤波，`R1=10kΩ / C1=100nF`（`fc≈159Hz`），目标 `1000Hz ± 5%` | `ngspice` AC 扫频检出 `-3dB` 截止频率偏差 → 自动调参为标准 E24 `1.6kΩ` → `fc≈995Hz` 达标，输出红/绿双曲线 Bode 图 |
| **Case 3**: `case3_led_mosfet_driver` | 正常闭环 | 5V 红光 LED + `AO3400` NMOS 驱动，`R1=33Ω`（0603）导致过流 (~90mA) 与过功率 | `ngspice` 瞬态仿真检出过流/过热 → 自动替换为 E24 限流电阻 → `I_LED ∈ [8mA, 15mA]`、`P(R1) < 0.07W` |
| **Case 4**: `case4_missing_gnd_exception` | 异常处理 | 原理图缺少 `GND` 参考节点且存在无效参数 `TBD` | 静态排雷阶段安全拦截，不崩溃、不乱改文件，输出含 `MISSING_GND` 与 `INVALID_VALUE` 修复建议的结构化 JSON/HTML |
| **Case 5**: `case5_opamp_noninverting_gain` | 正常闭环 | 单电源 5V `LM358` 同相放大器，`11x` 增益发生轨削波饱和（`~3.65V`） | 行为级 `.SUBCKT LM358` 检出削波 → 自动搜索 E24 反馈比至 `4.0x` → `V_OUT≈2.00V`、蒙特卡洛良率 ≥ 95% |
| **Case 6**: `case6_ne555_oscillator_timing` | 正常闭环 | `NE555` 无稳态多谐振荡器（呼应赛事 555 主题），初始约 `71Hz` | 行为级 `.SUBCKT NE555` + 瞬态过零测频 → 自动调优 `R2` 至目标 `100Hz ± 8%`，输出双曲线方波叠加对比图 |

---

## 六、10+ 全球大模型厂商统一基准评测计划

SpiceLoop 内置 `spiceloop benchmark` 框架，使用**同一项目版本、同一测试集（Cases 1–4）、同一评估器**适配 12 家全球主流厂商：

1. DeepSeek (`deepseek`)
2. 阿里通义千问 (`qwen`)
3. 智谱 GLM (`zhipu`)
4. 月之暗面 Kimi (`moonshot`)
5. 火山方舟豆包 (`volcengine`)
6. MiniMax (`minimax`)
7. 硅基流动 SiliconFlow (`siliconflow`)
8. OpenAI (`openai`)
9. Anthropic Claude (`anthropic`)
10. Google Gemini (`gemini`)
11. xAI Grok (`grok`)
12. 本地 Ollama (`ollama`)

同时内置零 API Key 的确定性物理梯度求解模式（`physics-guided`），用于 CI 回归测试与离线演示。每个厂商运行后输出包含模型名/版本、输入输出、收敛轮数、最终指标与校验结果的完整可复现 JSON 日志。
