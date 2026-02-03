# Agentic Modernization Framework

A comprehensive Python CLI-based multi-agent system for autonomous legacy code modernization using LangGraph, MCP protocol, and specialized agents.

## Features

- **CLI Entry Point**: Single command (`modernize start`) to initiate modernization
- **Multi-Agent System**: Architect, Developer, and Validator agents working in coordination
- **Parallel Execution**: Git Worktree-based parallel processing for independent modules
- **MCP Protocol**: Standardized tool interoperability for extensibility
- **Quality Gates**: SonarQube, OWASP Dependency-Check, and Playwright integration
- **Human-in-the-Loop**: Approval gates for critical decisions

## Installation

```bash
pip install -e .
```

For development:
```bash
pip install -e ".[dev]"
```

## Quick Start

```bash
# Start modernization process
modernize start --repo /path/to/legacy-src --docs /path/to/docs --config strategy.yaml

# Analyze codebase only (discovery phase)
modernize analyze --repo /path/to/legacy-src

# Check running job status
modernize status
```

## Configuration

Create a `modernization-strategy.yaml` file:

```yaml
target_architecture: microservices
target_framework: spring-boot-3
parallel_agents: 3

quality_gates:
  coverage_threshold: 80
  complexity_threshold: 15
  duplication_threshold: 3

tools:
  sonarqube:
    url: http://localhost:9000
    token: ${SONAR_TOKEN}
  
  owasp:
    fail_on_cvss: 7.0
```

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    CLI Harness (Typer)                   │
├─────────────────────────────────────────────────────────┤
│                  LangGraph Orchestrator                  │
├────────────┬────────────┬────────────┬─────────────────┤
│  Architect │  Developer │  Validator │   Dispatcher    │
│   Agent    │   Agent    │   Agent    │                 │
├────────────┴────────────┴────────────┴─────────────────┤
│                    MCP Protocol Layer                    │
├────────────┬────────────┬────────────┬─────────────────┤
│ Filesystem │ LSP Client │ SonarQube  │   Playwright    │
└────────────┴────────────┴────────────┴─────────────────┘
```

## Requirements

- Python 3.11+
- Docker (for sandboxed execution)
- Git (for worktree management)
- OpenAI API key or compatible LLM

## License

MIT License
