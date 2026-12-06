
# Web Research Agent

An AI-powered web research agent built with Python, Ollama, Qwen, and Tavily. It combines local LLM inference with web search capabilities to retrieve, analyze, and summarize information, generating contextual responses based on real-world data.

## Overview

Web Research Agent explores how AI agents can interact with external information sources and use Large Language Models (LLMs) to process and understand retrieved content.

Instead of relying exclusively on the model's internal knowledge, the agent searches the web, collects relevant results, and provides that information as context to the language model before generating a response.

## Technologies

- **Python** – Main programming language.
- **Ollama** – Runs language models locally.
- **Qwen 2.5** – LLM used for job information enrichment.
- **BGE-M3** – Local embeddings used to compare resumes and vacancies semantically.
- **Tavily API** – Web search and information retrieval.
- **Playwright** – Planned integration for browser automation and web interaction.
- **Django Templates** – Server-side HTML rendering and dynamic page generation.
- **HTMX** – Adds dynamic interactions and asynchronous requests directly through HTML attributes.

## How It Works

1. **User Query:** Receives a question or search request.
2. **Web Search:** Uses Tavily to search for relevant information.
3. **Information Retrieval:** Collects titles, descriptions, and relevant search results.
4. **Context Processing:** Organizes retrieved information into context for the LLM.
5. **AI Processing:** Ollama runs Qwen to analyze the context and generate a response.
6. **Output:** Returns an answer based on the retrieved information.

## Architecture

```text
User Query
    |
    v
Python Application
    |
    v
Tavily Web Search
    |
    v
Search Results
    |
    v
Context Processing
    |
    v
Ollama + Qwen 2.5 | OR | BGE-M3 
    |
    v
Generated Response
```

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com/)
- [Tavily API Key](https://tavily.com/)

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/RafaelJP13/nillow-job-ai-research-agent.git

cd nillow-job-ai-research-agent
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate the environment:

**Windows:**
```bash
.venv\Scripts\activate
```

**Linux/macOS:**
```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install ollama tavily-python
```

### 4. Download the Qwen model

```bash
ollama pull qwen2.5:1.5b
```

For resume-to-vacancy matching, also download the Portuguese-capable embedding model:

```bash
ollama pull bge-m3
```

The model can be changed with `OLLAMA_EMBEDDING_MODEL` in `.env`.

### 5. Configure the API key

Set your Tavily API key as an environment variable:

**Windows PowerShell:**
```powershell
$env:TAVILY_API_KEY="your_api_key"
```

**Linux/macOS:**
```bash
export TAVILY_API_KEY="your_api_key"
```

## Running the Project

Make sure Ollama is running locally, then execute:

```bash
python main.py
```

## Project Goals

- Explore AI agent development using Python.
- Experiment with locally hosted Large Language Models.
- Integrate LLMs with external APIs and information sources.
- Understand information retrieval and RAG concepts.
- Develop practical AI automation solutions.

## Future Improvements

- Browser automation with Playwright.
- Improved information extraction and source validation.
- Conversation memory.
- Multi-step autonomous research workflows.
- Structured responses with source references.
- Support for additional local and cloud-based LLMs.

## License

This project is open-source and available for educational and experimental purposes.
