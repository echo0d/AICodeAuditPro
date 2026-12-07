# AI Code Audit Pro

基于https://github.com/xy200303/AiCodeAudit项目改进

## 安装说明

1. 克隆项目到本地：
```bash
git clone https://github.com/echo0d/AICodeAuditPro.git
cd AICodeAuditPro
```

2. 安装依赖：
```bash
pip install -r requirements.txt
```

## 使用方法

### 命令行参数

```bash
python main.py -d <target_dir> -o <output_dir> -b <batch_size>
```

参数说明：
- `-d`：目标项目目录路径（默认："./演示项目/openssh-9.9p1"）
- `-o`：输出文件目录（默认："./output"）
- `-b`：并发处理数量（默认：100）

### 示例

```bash
# 使用默认参数审计示例项目
python main.py

# 指定目标目录和输出目录
python main.py -d ./your-project -o ./audit-results

# 调整并发数量
python main.py -d ./your-project -b 50
```

## 输出结果

审计完成后，在输出目录中会生成以下文件：
- `<project_md5>.graphml`：项目依赖关系图
- `<project_md5>_审计结果.log`：详细的审计报告

项目依赖关系图可以用`PyVis.py`生成为`html`文件

## 配置文件

项目配置在`config.yaml`文件中，可以根据需要调整相关参数。

支持切换提供商；一次命令使用一套模型配置。这里按接口协议适配，而不是给每个厂商复制客户端。

| `provider` | 接口 | 说明 |
| --- | --- | --- |
| `openai`、`qwen`、`glm`、`deepseek` | OpenAI Chat Completions | 共用适配器，可通过 `base_url` 覆盖默认地址 |
| `openai_compatible` | OpenAI Chat Completions | 接入网关或其他兼容服务，必须设置 `base_url` |
| `anthropic` | Claude Messages | 需要额外安装 `anthropic` |
| `azure` | Azure 部署接口 | 使用 `AsyncAzureOpenAI`，需配置 endpoint 和 api_version |

### 配置方式

原有 `llm` 字段保持兼容。例如使用 DeepSeek：

```yaml
llm:
  provider: deepseek
  api_key_env: DEEPSEEK_API_KEY
  base_url: https://api.deepseek.com
  model: deepseek-chat
  max_tokens: 4000
  input_chunk_chars: 4000
  timeout: 60
  max_retries: 2
```

运行前设置环境变量：

```bash
export DEEPSEEK_API_KEY="你的 API 密钥"
python main.py -d ./your-project
```

`api_key_env` 指定密钥环境变量名称，设置后优先且只读取该变量。不设置时，先使用 `api_key`，为空则读取 `<PROVIDER>_API_KEY`；Azure 使用 `AZURE_OPENAI_API_KEY`。例如 Qwen 可设置 `api_key_env: DASHSCOPE_API_KEY`。切换提供商时应同步修改模型名、密钥及地址，不能只改 `provider`。

`max_tokens` 是输出 token 上限；`input_chunk_chars` 是源文件切块的字符数，并非 token 数。两者独立，切块默认值为 4000 字符。目前未实现完整的模型上下文预算检查，审计路径与提示词也会占用输入空间。

部分 OpenAI 兼容模型要求 `max_completion_tokens`，可配置 `token_parameter: max_completion_tokens`；默认仍发送 `max_tokens`。此选项适用于 OpenAI 兼容接口和 Azure；Claude 固定使用其原生 `max_tokens` 参数。

Qwen 默认地址为中国大陆的 DashScope 兼容接口；其他地域、网关或专用套餐请根据服务文档显式配置 `base_url`。兼容接口的参数和模型能力仍以实际服务为准。

### Claude 配置

```bash
pip install anthropic
```

```yaml
llm:
  provider: anthropic
  api_key_env: ANTHROPIC_API_KEY
  model: <你的 Claude 模型 ID>
  max_tokens: 4000
```

适配器合并 system 消息，并提取所有文本内容块；没有 system 消息时不发送该字段。

### Azure 配置

```yaml
llm:
  provider: azure
  api_key_env: AZURE_OPENAI_API_KEY
  endpoint: https://<资源名称>.openai.azure.com
  api_version: <资源支持的 API 版本>
  model: <你的部署名称>
  max_tokens: 4000
```

Azure 直接使用 `openai` 包，无需安装 `azure-openai`。这里的 `azure` 适配器用于带 `api-version` 的部署接口；如果使用 Azure OpenAI v1 的兼容接口，选择 `openai_compatible` 并配置相应的 v1 `base_url`。

### 验证适配器

安装项目依赖和可选的 `anthropic` 后运行：

```bash
python -m unittest discover -s tests -v
```

测试使用本地 HTTP mock，不调用模型服务。覆盖兼容接口请求、Azure 部署路径、Claude 消息转换、配置校验、密钥来源、空响应和截断输出。正式审计仍需使用自己的服务配置进行联调。
