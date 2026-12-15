# Mono · 个人员工

**把对话留下，让事情向前。** Mono 是一个面向个人工作空间的会议助手。它基于 DeerFlow 2.1，支持保存会议记录、整理问题、执行后续任务，并在多个会话间延续个人记忆。

> 本仓库采用 [Personal Study License 1.0](LICENSE)，仅供个人学习和私下实验。它是源码可见项目，不是 OSI 定义的开源软件；禁止商用、盈利性运营及对外提供服务。第三方组件按各自许可证授权，详见 [第三方说明](THIRD_PARTY_NOTICES.md)。

## 界面预览

<p align="center">
  <img src="docs/screenshots/workspace.png" alt="Mono 个人工作空间：会议记录、助手回复与问题视图" width="49%" />
  <img src="docs/screenshots/realtime-call.png" alt="Mono 连续语音通话界面预览，使用模拟通话状态" width="49%" />
</p>

| 工作空间 | 连续语音 |
| --- | --- |
| 示例会议数据展示多人笔记和语音服务切换。 | 语音通话界面预览展示实时状态与转写；截图使用模拟状态，不采集麦克风。 |

## 功能

- **记录即任务**：输入问题、会议记录或普通陈述；每条内容都会先保存，再进入独立 Run。
- **个人记忆**：跨会话检索个人记忆；只有实际保存成功后，助手才会确认记住内容。
- **语音交互**：支持语音转写确认和连续通话；挂断、停止播放与停止任务彼此独立。
- **问题回顾**：从会话记录提取问题作为展示视图，不会阻塞原始任务。
- **工作空间隔离**：账号、会话、Run、checkpoint 和文件访问都按服务器端会话与归属校验。
- **Hinter 管理**：管理员可授权 Hinter 管理员，通过目录维护公开提示和私有备注；私有备注不会进入用户或 Agent 上下文。

## 语音服务

工作台输入框上方可以切换默认配置、豆包语音或 MOSS-Live。选择适用于当前页面的通话、实时听写和回复朗读。服务端仅向浏览器返回是否已配置，缺少密钥时不会自动切换到其他云服务。

- 豆包沿用本地 `.env` 的 `VOLCENGINE_API_KEY`。默认服务继续读取 `VOICE_ASR_PROVIDER` 和 `VOICE_TTS_PROVIDER`。
- [MOSS-Live 1.1](https://platform.moss.cn/en/docs/reference/moss-live) 使用单独的 API Key。本机从仓库根目录运行时可将密钥单独存入 `.runtime/secrets/moss-api-key`，文件权限建议为 600，刷新页面即可。Docker 部署可在本地 `.env` 配置 `MOSS_API_KEY` 后重新创建 API 容器。请勿把密钥填入示例文件、浏览器或 Git。
- MOSS-Live 通过服务端 WebSocket 接收 16 kHz 单声道音频，使用确认转写生成笔记和任务。为避免双重回复，只播放经 Mono 授权的文字，通过单独的 MOSS-Live 会话流式朗读。转写与朗读可能产生并发会话费用，分句音频边界按接收进度估算。当前仅接入语音。

## 多人会议 · Mono

在输入框上方勾选 **多人会议 · Mono**，征得参会者同意后点击电话按钮。单人通话和可编辑语音输入维持原来的行为。使用独立会议会话有助于避免将其他话题带入上下文。

| 会议发言 | Mono 的行为 |
| --- | --- |
| 小王负责回归，周五上线。 | 保存转写和音频，在问题视图的实时笔记中整理负责人、时间等信息。 |
| 我们问问 Mono 吧。 | 仅记录，继续播放当前回答。 |
| Mono！ | 尝试播放「我在」，接下来 4 秒内可接一句请求。有说话人标识时要求一致。 |
| Mono，刚才谁负责上线？ | 选取相关会议原话供 Agent 核对，排队执行并在通话中播报。 |
| Mono，分析上季度销量趋势并生成报告。 | 先提示需要较长时间，再由现有 Agent 按可用工具和权限执行。挂断后仍可在会话查看结果。 |

- 浏览器采集当前麦克风的单声道输入。远端会议声音需要实际进入该输入。没有独立音轨或声纹认证，任何被麦克风收录的人都可能以当前账号发起任务。多人抢话时建议在同一句开头说「Mono，帮我……」。
- 本地和火山语音通话均支持 WebSocket 参数 `?mode=mono`。仅最终分句参与唤醒判断。称呼、问句、请求和转述等规则依赖转写质量，可能误判。仅记录的分句返回 `status=recorded` 和空 `run_id`。
- 除即时规则笔记外，每通电话最多每 10 秒向已配置的输入预处理模型发起一次后台预测，输入为一段参会者发言，最多 1800 字符。只接受能从发言中逐字找到的候选答案。预测不执行工具，失败时保留规则笔记。回答时在最近 30 条可见记录中选取最多 4 个候选片段。
- 根据请求长度、关键词和本会话未完成任务估算时长。预计不超过 10 秒使用简短回执，超过则使用较长提示。估算不保证完成时间。语音合成或缓存不可用时请查看文字状态。

## 快速开始

### 环境要求

- Docker Desktop 或 Docker Engine，支持 Docker Compose v2
- 首次构建至少 **8 GB 可用磁盘空间**
- 可访问容器镜像和模型服务所需的网络

### 启动

```sh
# 可选：配置外部模型或语音服务；默认配置使用本地 Ollama 模型
cp .env.example .env
# 编辑 .env 后启动
./scripts/docker-up.sh
```

首次启动时，脚本会在终端中提示设置管理员登录名和密码。凭据只保存在本机被 Git 忽略的 `.runtime/` 目录中。打开 **http://127.0.0.1:8818**，注册账号并登录；初始管理员首次登录需要修改密码。

停止容器但保留数据库和应用数据：

```sh
./scripts/docker-down.sh
```

## 配置与文档

| 文档 | 内容 |
| --- | --- |
| [个人员工部署](docs/personal-employee-deployment.md) | 完整配置、开发部署、数据备份与恢复、管理员恢复和旧数据迁移 |
| [火山实时语音](docs/volcengine-voice.md) | 语音服务配置、协议与通话处理 |
| [输入预处理](docs/input-preprocessing.md) | 语音有效性检查、语言识别与回答语言策略 |
| [技术实现](docs/technical-implementation.md) | 系统组件与技术实现说明 |
| [Agent 工具](docs/agent-tools.md) | 可用工具与集成方式 |

服务提供 OpenAPI 文档 `/docs`、进程健康检查 `/healthz` 和依赖就绪检查 `/readyz`。

## 本地开发

开发环境使用 Python 3.12、Node.js 22、pnpm 10、uv 和 Docker Compose。

```sh
python3 scripts/setup-employee.py
docker compose -p duet-employee -f compose.yaml -f compose.local.yaml up -d --wait mysql
./scripts/build.sh
./scripts/start.sh
```

`scripts/start.sh` 会在前台启动本地服务；访问地址仍为 **http://127.0.0.1:8818**。

### 目录结构

| 路径 | 用途 |
| --- | --- |
| `backend/app/employee/` | 账号、权限、MySQL 持久化、Agent 运行时与 worker |
| `frontend/src/employee/` | 登录、权限管理、工作空间与语音交互 |
| `runtime/` | 锁定的运行依赖、Agent 配置与版本化 Skills |
| `vendor/deerflow/` | DeerFlow 上游源码归档、许可证与来源信息 |
| `docs/` | 部署、语音、API 和技术文档 |
| `openspec/` | 功能规格与实施记录 |

## 范围与限制

- 摘要模式尚未开放，请求会返回 `422`。
- 实时语音云服务需要配置具备相应权限的 API Key；未配置时应用不会显示为已连接。
- 本仓库保留部分退役功能的源码作为迁移参考；新流量不再进入旧问答决策图、逐题审核和 SQLite/Markdown Wiki 流程。

## 许可证

本项目原创部分按 [Personal Study License 1.0](LICENSE) 授权。该许可限制商业使用及对外服务，因此本项目不应被称为 OSI 认证的开源项目。第三方代码和模型资产不受该许可替代，使用前请阅读 [第三方说明](THIRD_PARTY_NOTICES.md)。
