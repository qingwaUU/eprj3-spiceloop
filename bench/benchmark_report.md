# SpiceLoop 多模型同题基准评测报告

## 1. 厂商汇总

| 厂商 (Provider) | 模型 (Model) | 端点 | PASS / 总数 | 异常拦截 (Case 4) | 错误/失败原因 | 完整日志 |
| --- | --- | --- | --- | --- | --- | --- |
| `moonshot` | `kimi-k3.1-pro-highspeed` | `https://www.cctq.ai/v1` | **3/3** | `STATIC_ERROR` | - | `logs/moonshot_kimi-k3.1-pro-highspeed.json` |
| `zhipu` | `glm-5.3-flashx` | `https://www.cctq.ai/v1` | **2/3** | `STATIC_ERROR` | Network error calling https://www.cctq.ai/v1 (model=glm-5.3-flashx): The read operation timed out | `logs/zhipu_glm-5.3-flashx.json` |
| `minimax` | `minimax-m3` | `https://www.cctq.ai/v1` | **3/3** | `STATIC_ERROR` | - | `logs/minimax_minimax-m3.json` |
| `physics-guided` | `physics-guided-v1` | `local://physics-guided` | **3/3** | `STATIC_ERROR` | - | `logs/physics-guided_physics-guided-v1.json` |
| `deepseek` | `deepseek-v4-pro-0813` | `https://poloai.top/v1` | **2/3** | `STATIC_ERROR` | Network error calling https://poloai.top/v1 (model=deepseek-v4-pro-0813): The read operation timed out | `logs/deepseek_deepseek-v4-pro-0813.json` |
| `qwen` | `qwen3.8-flash` | `https://poloai.top/v1` | **2/3** | `STATIC_ERROR` | Network error calling https://poloai.top/v1 (model=qwen3.8-flash): The read operation timed out | `logs/qwen_qwen3.8-flash.json` |
| `volcengine` | `doubao-1-5-pro-32k` | `https://poloai.top/v1` | **0/3** | `STATIC_ERROR` | HTTP 503 from https://poloai.top/v1 (model=doubao-1-5-pro-32k): {"error":{"code":"model_not_found","message":"No availab | `logs/volcengine_doubao-1-5-pro-32k.json` |
| `siliconflow` | `deepseek-ai/DeepSeek-V3` | `https://poloai.top/v1` | **0/3** | `STATIC_ERROR` | HTTP 503 from https://poloai.top/v1 (model=deepseek-ai/DeepSeek-V3): {"error":{"code":"model_not_found","message":"No av | `logs/siliconflow_deepseek-ai_DeepSeek-V3.json` |
| `gemini` | `gemini-3-flash` | `https://poloai.top/v1` | **1/3** | `STATIC_ERROR` | Network error calling https://poloai.top/v1 (model=gemini-3-flash): The read operation timed out | `logs/gemini_gemini-3-flash.json` |
| `openai` | `gpt-4.1-mini` | `https://poloai.top/v1` | **1/3** | `STATIC_ERROR` | - | `logs/openai_gpt-4.1-mini.json` |
| `anthropic` | `claude-haiku-4-5-20251001` | `https://poloai.top/v1` | **0/3** | `STATIC_ERROR` | HTTP 400 from https://poloai.top/v1 (model=claude-haiku-4-5-20251001): {"error":{"message":"max_tokens: Field required ( | `logs/anthropic_claude-haiku-4-5-20251001.json` |

## 2. 逐用例明细

| 厂商 (Provider) | 模型 (Model) | 用例 | 状态 | 收敛轮数 | 补丁 Diff | 仿真引擎 | format validate | 耗时(ms) | 备注 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `moonshot` | `kimi-k3.1-pro-highspeed` | `case1_voltage_divider_overload` | **PASS** | 2 | `R1: 100 -> 9.1k, R2: 39 -> 3.6k, R1: 9.1k -> 24k, R2: 3.6k -> 9.1k` | `ngspice` | PASS | 108671 |  |
| `moonshot` | `kimi-k3.1-pro-highspeed` | `case2_rc_lowpass_filter` | **PASS** | 1 | `R1: 10k -> 1.6k` | `ngspice` | PASS | 20507 |  |
| `moonshot` | `kimi-k3.1-pro-highspeed` | `case3_led_mosfet_driver` | **PASS** | 1 | `R1: 33 -> 270` | `ngspice` | PASS | 38380 |  |
| `moonshot` | `kimi-k3.1-pro-highspeed` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 6 |  |
| `zhipu` | `glm-5.3-flashx` | `case1_voltage_divider_overload` | **ERROR** | 0 | `-` | `-` | - | 0 | Network error calling https://www.cctq.ai/v1 (model=glm-5.3-flashx): The read op |
| `zhipu` | `glm-5.3-flashx` | `case2_rc_lowpass_filter` | **PASS** | 1 | `R1: 10k -> 1.6k` | `ngspice` | PASS | 21132 |  |
| `zhipu` | `glm-5.3-flashx` | `case3_led_mosfet_driver` | **PASS** | 1 | `R1: 33 -> 330` | `ngspice` | PASS | 34736 |  |
| `zhipu` | `glm-5.3-flashx` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 7 |  |
| `minimax` | `minimax-m3` | `case1_voltage_divider_overload` | **PASS** | 1 | `R1: 100 -> 2.4k, R2: 39 -> 910` | `ngspice` | PASS | 90750 |  |
| `minimax` | `minimax-m3` | `case2_rc_lowpass_filter` | **PASS** | 1 | `R1: 10k -> 1.6k` | `ngspice` | PASS | 25886 |  |
| `minimax` | `minimax-m3` | `case3_led_mosfet_driver` | **PASS** | 1 | `R1: 33 -> 270` | `ngspice` | PASS | 26954 |  |
| `minimax` | `minimax-m3` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 14 |  |
| `physics-guided` | `physics-guided-v1` | `case1_voltage_divider_overload` | **PASS** | 1 | `R1: 100 -> 24k, R2: 39 -> 9.1k` | `ngspice` | PASS | 7907 |  |
| `physics-guided` | `physics-guided-v1` | `case2_rc_lowpass_filter` | **PASS** | 1 | `R1: 10k -> 1.6k` | `ngspice` | PASS | 12212 |  |
| `physics-guided` | `physics-guided-v1` | `case3_led_mosfet_driver` | **PASS** | 2 | `R1: 33 -> 130, R1: 130 -> 270` | `ngspice` | PASS | 17709 |  |
| `physics-guided` | `physics-guided-v1` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 15 |  |
| `deepseek` | `deepseek-v4-pro-0813` | `case1_voltage_divider_overload` | **ERROR** | 0 | `-` | `-` | - | 0 | Network error calling https://poloai.top/v1 (model=deepseek-v4-pro-0813): The re |
| `deepseek` | `deepseek-v4-pro-0813` | `case2_rc_lowpass_filter` | **PASS** | 1 | `R1: 10k -> 1.6k` | `ngspice` | PASS | 70791 |  |
| `deepseek` | `deepseek-v4-pro-0813` | `case3_led_mosfet_driver` | **PASS** | 1 | `R1: 33 -> 330` | `ngspice` | PASS | 89868 |  |
| `deepseek` | `deepseek-v4-pro-0813` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 16 |  |
| `qwen` | `qwen3.8-flash` | `case1_voltage_divider_overload` | **PASS** | 1 | `R1: 100 -> 24k, R2: 39 -> 9.1k` | `ngspice` | PASS | 60311 |  |
| `qwen` | `qwen3.8-flash` | `case2_rc_lowpass_filter` | **PASS** | 1 | `R1: 10k -> 1.6k` | `ngspice` | PASS | 30546 |  |
| `qwen` | `qwen3.8-flash` | `case3_led_mosfet_driver` | **ERROR** | 0 | `-` | `-` | - | 0 | Network error calling https://poloai.top/v1 (model=qwen3.8-flash): The read oper |
| `qwen` | `qwen3.8-flash` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 15 |  |
| `volcengine` | `doubao-1-5-pro-32k` | `case1_voltage_divider_overload` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 503 from https://poloai.top/v1 (model=doubao-1-5-pro-32k): {"error":{"code" |
| `volcengine` | `doubao-1-5-pro-32k` | `case2_rc_lowpass_filter` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 503 from https://poloai.top/v1 (model=doubao-1-5-pro-32k): {"error":{"code" |
| `volcengine` | `doubao-1-5-pro-32k` | `case3_led_mosfet_driver` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 503 from https://poloai.top/v1 (model=doubao-1-5-pro-32k): {"error":{"code" |
| `volcengine` | `doubao-1-5-pro-32k` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 16 |  |
| `siliconflow` | `deepseek-ai/DeepSeek-V3` | `case1_voltage_divider_overload` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 503 from https://poloai.top/v1 (model=deepseek-ai/DeepSeek-V3): {"error":{" |
| `siliconflow` | `deepseek-ai/DeepSeek-V3` | `case2_rc_lowpass_filter` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 503 from https://poloai.top/v1 (model=deepseek-ai/DeepSeek-V3): {"error":{" |
| `siliconflow` | `deepseek-ai/DeepSeek-V3` | `case3_led_mosfet_driver` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 503 from https://poloai.top/v1 (model=deepseek-ai/DeepSeek-V3): {"error":{" |
| `siliconflow` | `deepseek-ai/DeepSeek-V3` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 16 |  |
| `gemini` | `gemini-3-flash` | `case1_voltage_divider_overload` | **ERROR** | 0 | `-` | `-` | - | 0 | Network error calling https://poloai.top/v1 (model=gemini-3-flash): The read ope |
| `gemini` | `gemini-3-flash` | `case2_rc_lowpass_filter` | **ERROR** | 0 | `-` | `-` | - | 0 | Network error calling https://poloai.top/v1 (model=gemini-3-flash): The read ope |
| `gemini` | `gemini-3-flash` | `case3_led_mosfet_driver` | **PASS** | 1 | `R1: 33 -> 240` | `ngspice` | PASS | 77917 |  |
| `gemini` | `gemini-3-flash` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 15 |  |
| `openai` | `gpt-4.1-mini` | `case1_voltage_divider_overload` | **FAIL** | 2 | `R1: 100 -> 1.6k, R2: 39 -> 270, R1: 1.6k -> 9.1k` | `ngspice` | PASS | 26409 |  |
| `openai` | `gpt-4.1-mini` | `case2_rc_lowpass_filter` | **FAIL** | 2 | `R1: 10k -> 270, R1: 270 -> 24k` | `ngspice` | PASS | 29666 |  |
| `openai` | `gpt-4.1-mini` | `case3_led_mosfet_driver` | **PASS** | 1 | `R1: 33 -> 270` | `ngspice` | PASS | 16495 |  |
| `openai` | `gpt-4.1-mini` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 14 |  |
| `anthropic` | `claude-haiku-4-5-20251001` | `case1_voltage_divider_overload` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 400 from https://poloai.top/v1 (model=claude-haiku-4-5-20251001): {"error": |
| `anthropic` | `claude-haiku-4-5-20251001` | `case2_rc_lowpass_filter` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 400 from https://poloai.top/v1 (model=claude-haiku-4-5-20251001): {"error": |
| `anthropic` | `claude-haiku-4-5-20251001` | `case3_led_mosfet_driver` | **ERROR** | 0 | `-` | `-` | - | 0 | HTTP 400 from https://poloai.top/v1 (model=claude-haiku-4-5-20251001): {"error": |
| `anthropic` | `claude-haiku-4-5-20251001` | `case4_missing_gnd_exception` | **STATIC_ERROR** | 0 | `-` | `-` | - | 15 |  |
