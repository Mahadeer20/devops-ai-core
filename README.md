# DevOps Intelligence Assistant

**devops-ai-core/** — A modular AI-powered DevOps assistant that queries Elasticsearch, Jenkins, Jira, and Confluence via natural language.

## Architecture

```
devops-ai-core/
├── main.py                  # Entry point (--chat | --mcp | API)
├── config.py                # Unified config for ALL modules
├── requirements.txt
├── librechat.yaml           # LibreChat endpoint config
│
├── core/                    # Shared engine
│   ├── chat_server.py       # Flask API (port 50000), module detection, routing
│   ├── ollama_client.py     # LLM client (7B→0.5B fallback, 300s timeout)
│   └── user_resolver.py     # MongoDB + OS user name lookup
│
├── elastic/                 # Elasticsearch & APM module
│   ├── router.py            # 40+ commands (logs, errors, transactions, metrics)
│   ├── elk_fetch.py         # ES query client (logs, transactions, uptime)
│   └── apm_fetch.py         # APM metrics (latency, throughput, host stats)
│
├── jenkins/                 # Jenkins CI/CD module
│   ├── router.py            # 25+ commands (builds, pipelines, nodes)
│   └── jenkins_fetch.py     # Jenkins REST API client
│
├── jira/                    # Jira project tracking module
│   ├── router.py            # Tickets, sprints, JQL, boards
│   └── jira_fetch.py        # Jira REST API client
│
├── confluence/              # Confluence wiki module
│   ├── router.py            # Pages, spaces, search, runbooks
│   └── confluence_fetch.py  # Confluence REST API client
│
├── training/                # ML fine-tuning pipeline
│   ├── elastic.jsonl        # 64 ELK training examples
│   ├── jenkins.jsonl        # 12 Jenkins examples
│   ├── jira.jsonl           # 18 Jira examples
│   ├── confluence.jsonl     # 20 Confluence examples
│   ├── devops_general.jsonl # 23 general DevOps examples
│   ├── fine_tune_cpu.py     # LoRA fine-tuning script (CPU)
│   └── requirements.txt     # Training dependencies
│
└── modelfiles/              # Ollama Modelfile definitions
    ├── Modelfile.Mcp-llama          # Qwen2.5 7B
    ├── Modelfile.qwen-local         # Qwen2.5 0.5B
    ├── Modelfile.llama-local        # Llama3.1 8B
    └── Modelfile.devops-assistant   # DevOps system prompt
```

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run as API server (port 50000)
python main.py

# Run as CLI chat
python main.py --chat

# Run as MCP tool server (port 60000)
python main.py --mcp
```

## Module Detection

The assistant automatically routes queries to the correct module based on keywords:

| Query | Module |
|-------|--------|
| "show me errors in wlesbcron" | elastic/ |
| "last jenkins build for pipeline-x" | jenkins/ |
| "my jira tickets" | jira/ |
| "search confluence for runbook" | confluence/ |
| "hello" / "thanks" | global greeting |

Prefix with module name to force routing: `elastic: cluster health`, `jenkins: build status`.

## Configuration

All settings are in `config.py`:

- **Elasticsearch**: `ES_HOST`, `ES_USER`, `ES_PASS`
- **Jenkins**: `JENKINS_URL`, `JENKINS_USER`, `JENKINS_TOKEN`
- **Jira**: `JIRA_URL`, `JIRA_USER`, `JIRA_TOKEN`
- **Confluence**: `CONFLUENCE_URL`, `CONFLUENCE_USER`, `CONFLUENCE_TOKEN`
- **Ollama**: `OLLAMA_HOST` (LLM inference)
- **MODULES_ENABLED**: Toggle each module on/off

## Infrastructure

| Component | Address |
|-----------|---------|
| DevOps AI API | your-ollama-host:50000 |
| Elasticsearch | your-elk-host:9200 |
| Jenkins | your-jenkins-host:8080 |
| Ollama | your-ollama-host:11434 |
| LibreChat | your-ollama-host:3090 |
| MongoDB | 127.0.0.1:27017 |

## Training

137 examples split across 5 JSONL files. Fine-tune with:

```bash
cd training
pip install -r requirements.txt
python fine_tune_cpu.py
```

Uses LoRA (r=8, q_proj/v_proj) on Qwen2.5-0.5B base model. CPU-only, ~2-6 hours.
