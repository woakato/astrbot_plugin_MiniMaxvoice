<div align="center">

# astrbot_plugin_MiniMaxvoice

_MiniMax 语音合成插件（TTS + 音色克隆）_

[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![AstrBot](https://img.shields.io/badge/AstrBot-4.0%2B-orange.svg)](https://github.com/AstrBotDevs/AstrBot)

</div>

---

## 1. 介绍

`astrbot_plugin_MiniMaxvoice` 用于把 AstrBot 文本输出转换成语音输出，底层调用 [MiniMax](https://platform.minimaxi.com/) 的语音合成 API。

支持三种调用方式：

1. 指令转语音：手动输入命令立即合成语音。
2. 自动转语音：Bot 正常回复文本时，按概率自动转成语音发出。
3. 工具调用：LLM 工具调用时，MiniMax TTS 作为 LLM 工具的语音接口。

此外还支持：
- **音色快速复刻**：上传一段音频，即可克隆音色，获得自定义 Voice ID。
- **Settings 界面上传音频**：直接在插件配置界面上传音频文件进行音色克隆，无需在聊天中发送。
- **Token Plan 支持**：支持 MiniMax 按量计费和 Token Plan 订阅两种认证模式。
- **多音色切换**：通过关键词或 LLM 判别情绪，自动切换不同音色和情绪参数。
- **语音缓存**：相同参数的请求直接复用本地缓存，减少 API 调用。

---

## 2. 安装

### 2.1 获取 MiniMax API Key

插件支持两种认证模式：

#### 按量计费模式（默认）
1. 注册 [MiniMax 开放平台](https://platform.minimaxi.com/) 账号
2. 完成个人或企业认证
3. 在 `账户管理 > 接口密钥` 中创建 API Key

#### Token Plan 订阅模式
1. 访问 [Token Plan 订阅页面](https://platform.minimaxi.com/subscribe/token-plan) 购买订阅
2. 在 `订阅管理 > Token Plan` 中获取**订阅 Key**
3. 在插件配置中将认证模式切换为「Token Plan」

> **注意**：订阅 Key 与按量计费 API Key 不可互换，请根据实际使用模式选择正确的方式。

### 2.2 安装 AstrBot 插件

在 AstrBot 插件市场搜索 `astrbot_plugin_MiniMaxvoice` 并安装。

---

## 3. 快速开始

### 3.1 在 AstrBot 面板配置插件

路径：`插件管理 -> astrbot_plugin_MiniMaxvoice -> 操作 -> 插件配置`

至少确认以下三项：

1. `api.auth_mode`：选择认证模式（按量计费 或 Token Plan）
2. `api.api_key`：填入对应的 API Key 或订阅 Key
3. `default_params.voice_id`：音色ID（默认 `male-qn-qingse`，可在[系统音色列表](https://platform.minimaxi.com/docs/faq/system-voice-id)查看更多）
4. `enabled`：总开关打开

### 3.2 验证是否可用

在聊天中发送：

```text
mm说 你好，我是语音测试
```

若收到语音消息，说明链路已打通。

---

## 4. 命令与调用方式

| 命令 | 别名 | 说明 |
| ----- | ----- | ----- |
| `mm说 <文本>` | `minimax说`、`MM说` | 手动触发 TTS。启用缓存时，同参数请求会优先复用本地音频 |
| `mm试听 <voice_id> [文本]` | `minimax试听`、`MM试听` | 试听指定音色，可附带自定义文本 |
| `mm克隆 <voice_id>` | `minimax克隆`、`MM克隆` | 从附带的音频文件克隆音色，获得自定义 Voice ID |
| 概率调用（无命令） | - | Bot 回复阶段按概率自动转语音。触发条件：插件启用、命中概率、消息链全为纯文本、文本长度不超过最大长度 |
| 工具调用（无命令） | LLM Tool | 供模型工具调用的 TTS 接口，由 bot 自行决定是否需要转语音 |

---

## 5. 音色克隆

MiniMax 提供音色快速复刻能力，使用您的语料进行音色复刻，得到自定义 Voice ID。

### 方式一：Settings 界面上传（推荐）

1. 在插件配置页面找到「音色克隆音频上传」配置项
2. 上传音频文件（mp3/m4a/wav，10秒~5分钟，不超过20MB）
3. 在「音色克隆设置」中填写 `voice_id`（自定义音色ID）
4. 可选：填写 `prompt_text`（示例音频文本，增强克隆效果）
5. 确保 `auto_clone` 开启，保存配置
6. 插件启动/重载时会自动执行克隆操作

### 方式二：聊天命令克隆

1. 在聊天中发送一段音频文件（mp3/m4a/wav，10秒~5分钟，不超过20MB）
2. 同时发送命令：`mm克隆 MyVoice001`
3. 等待克隆完成后，插件会返回试听音频和 Voice ID
4. 将获得的 Voice ID 填写到插件配置的 `default_params.voice_id` 中，或添加到 `voice_storage` 音色列表

### voice_id 命名规则

- 长度范围 [8, 256]
- 首字符必须为英文字母
- 允许数字、字母、`-`、`_`
- 末位字符不可为 `-`、`_`

---

## 6. 情绪功能说明

插件支持两种音色参数匹配方式：

1. **关键词匹配**：当文本包含某个音色条目的任一关键词时，使用该条目的音色参数。
2. **LLM 判别**：开启 `judge.enabled_llm` 后，先让 LLM 判断情绪，再映射到对应音色条目。

优先级：

1. 若开启 LLM 判别，则优先使用 LLM 结果；
2. 若 LLM 不可用或未匹配成功，则回退到关键词匹配。

MiniMax TTS 原生支持情绪参数（`emotion`），可选值：`happy`、`sad`、`angry`、`fearful`、`disgusted`、`surprised`、`calm`、`fluent`、`whisper`。留空时模型自动判断。

首次加载时会自动导入内置音色条目（如"温柔 / 开心 / 生气"）到 `voice_storage`。

---

## 7. 配置速查

### 7.1 基础配置

| 字段 | 说明 | 建议/取值 |
| --- | --- | --- |
| `enabled` | 插件总开关 | 填写好 API Key 后开启 |
| `api.auth_mode` | 认证模式 | `paygo`（按量计费）或 `token_plan`（Token Plan 订阅） |
| `api.api_key` | API Key / 订阅 Key | 必填，根据认证模式填写对应的 Key |
| `api.base_url` | API 基础 URL | 默认 `https://api.minimaxi.com` |
| `api.group_id` | Group ID | 可选，旧版 API 需要 |
| `api.timeout` | API 请求超时时间（秒） | 默认 60 |

### 7.2 音色克隆配置

| 字段 | 说明 | 建议/取值 |
| --- | --- | --- |
| `clone_audio_files` | 上传的克隆音频文件 | 在配置界面直接上传，支持 mp3/m4a/wav |
| `clone_settings.voice_id` | 克隆音色ID | 自定义，需符合命名规则 |
| `clone_settings.prompt_text` | 示例音频文本 | 可选，增强克隆效果 |
| `clone_settings.auto_clone` | 启动时自动克隆 | 开启后插件启动时自动执行克隆 |

### 7.3 自动转语音配置（`auto`）

| 字段 | 说明 | 建议/取值 |
| --- | --- | --- |
| `only_llm_result` | 只处理 LLM 生成的回复 | 建议 `true` |
| `tts_prob` | 自动转语音概率 | `0 ~ 1`，例如 `0.15` |
| `max_msg_len` | 自动转语音的最大文本长度 | 超过该值不转语音 |

### 7.4 默认 TTS 参数（`default_params`）

| 字段 | 说明 | 建议/取值 |
| --- | --- | --- |
| `model` | 语音模型 | `speech-02-hd`（稳定）/ `speech-2.8-hd`（最新） |
| `voice_id` | 音色ID | 系统音色或克隆音色ID |
| `speed` | 语速 | `0.5 ~ 2.0`，`1.0` 为原速 |
| `vol` | 音量 | `0 ~ 10`，`1.0` 为默认 |
| `pitch` | 语调 | `-12 ~ 12`，`0` 为原音调 |
| `emotion` | 情绪 | 留空为自动判断 |
| `audio_format` | 输出音频格式 | `mp3` / `wav` / `flac` / `pcm` |
| `sample_rate` | 采样率 | `32000` |
| `language_boost` | 语言增强 | 可选 `auto`、`Chinese`、`English` 等 |

### 7.5 情绪判别配置（`judge` + `voice_storage`）

| 字段 | 说明 | 建议/取值 |
| --- | --- | --- |
| `judge.enabled_llm` | 是否启用 LLM 判别情绪 | 不开则仅走关键词匹配 |
| `judge.provider_id` | 用于情绪判别的模型提供商 ID | 留空时跟随当前会话模型 |
| `voice_storage[].name` | 音色名称 | 建议唯一，便于识别 |
| `voice_storage[].keywords` | 触发关键词列表 | 文本包含任一关键词即命中 |
| `voice_storage[].voice_id` | 该音色使用的 MiniMax Voice ID | 可与默认音色不同 |
| `voice_storage[].emotion` | 该音色的情绪参数 | 如 `happy`、`angry`、`calm` 等 |
| `voice_storage[].speed/vol/pitch` | 该音色下的语速/音量/语调 | 用于塑造语气差异 |

### 7.6 缓存配置（`cache`）

| 字段 | 说明 | 建议/取值 |
| --- | --- | --- |
| `cache.enabled` | 是否启用参数级缓存 | 建议开启；同参数请求可直接复用本地缓存 |
| `cache.expire_hours` | 缓存过期时间（小时） | `0` 表示永不过期；大于 `0` 时按缓存文件修改时间判定 |
| `cache.path` | 缓存保存目录 | 支持相对/绝对路径；默认 `data/plugins_data/astrbot_plugin_MiniMaxvoice/audio` |

---

## 8. 常见问题与排查

### 8.1 提示"合成失败"

优先检查：

1. `api.api_key` 是否正确填写；
2. MiniMax 账户是否已完成个人或企业认证；
3. MiniMax 账户余额是否充足；
4. `default_params.voice_id` 是否为有效的音色ID。

### 8.2 自动模式没有触发

常见原因：

1. `tts_prob` 太低；
2. 回复文本超过 `max_msg_len`；
3. 回复里包含图片/语音等非纯文本片段；
4. `only_llm_result=true` 且该消息不是 LLM 输出。

### 8.3 音色克隆失败

常见原因：

1. 音频文件格式不支持（需 mp3/m4a/wav）；
2. 音频时长不足 10 秒或超过 5 分钟；
3. 音频文件超过 20MB；
4. voice_id 不符合命名规则或与已有ID重复；
5. 账户未完成认证。

---

## 📌 注意事项

- 本插件需要 MiniMax 开放平台的 API Key，请确保账户已注册并认证。
- 复刻得到的音色若 7 天内未正式调用，系统会删除该音色。
- 系统音色列表请参考 [MiniMax 官方文档](https://platform.minimaxi.com/docs/faq/system-voice-id)。
