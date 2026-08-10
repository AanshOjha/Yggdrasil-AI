# Yggdrasil AI
![](https://raw.githubusercontent.com/TonyStarkCodes/Media/refs/heads/main/banner-bg.jpg)


Yggdrasil AI is a full-stack AI workspace built with **React**, **FastAPI**, and **Azure AI Foundry**, designed to go beyond a traditional chatbot. It combines persistent conversation memory, intelligent request routing, semantic caching, document understanding, and extensible AI tooling into a production-oriented architecture.

The project focuses on building an AI application the way modern AI products are built: fast, modular, provider-agnostic, and easy to extend.

---

## [Demonstration Video](https://drive.google.com/file/d/1VrE8et63TuOTyFVrUsJpj59LURlKqv4y/view?usp=sharing)
Switch to latest version in branches to see latest development.

## Why Yggdrasil AI?
![](https://raw.githubusercontent.com/TonyStarkCodes/Media/refs/heads/main/image.png)

Unlike most AI chat applications that simply forward prompts to an LLM, Yggdrasil introduces an architecture that optimizes latency, cost, and extensibility.

### 1. Persistent AI Workspace

Conversations are stored in the database instead of relying on provider-managed memory, giving complete control over context management.

Users can:

* Continue previous conversations
* Upload documents and images
* Build long-term AI workspaces
* Remain independent of any single LLM provider

---

### 2. Skill-Based AI Routing

Instead of using one generic prompt for every request, Yggdrasil routes requests to specialized skills.

Current architecture supports specialized workflows such as:

* General Chat
* Resume Review
* Code Review
* Interview Coach
* Document Analysis

Adding a new capability only requires creating a new skill instead of rewriting the entire application.

---

### 3. Semantic Cache + BM25 Re-ranking

To reduce latency and API costs, Yggdrasil implements a two-stage intelligent caching pipeline.

**Stage 1**

* Redis + RediSearch vector similarity search

**Stage 2**

* BM25 lexical re-ranking for precision

This significantly improves cache accuracy compared to vector search alone while reducing unnecessary LLM calls.

---

### 4. Streaming Responses

Responses are streamed token-by-token, producing a responsive ChatGPT-like experience instead of waiting for the complete generation.

---

### 5. GitHub MCP Integration

Supports the Model Context Protocol (MCP), allowing AI models to interact with external tools.

Current implementation includes GitHub MCP, enabling the assistant to work with repositories through natural language while keeping the architecture open for additional MCP servers.

---

### 6. Built for Extension

The project is intentionally modular.

Future integrations can include:

* Additional LLM providers
* New AI skills
* More MCP servers
* Agent workflows
* Custom enterprise integrations

The architecture is designed so new functionality can be added with minimal changes to existing code.

---

# Features

### Performance Metrics

<div style="display: flex; gap: 10px;">
  <img src="https://raw.githubusercontent.com/TonyStarkCodes/Media/refs/heads/main/Screenshot%202026-06-27%20213149.png" title="After using Caching" alt="First Photo" width="49%" />
  <img src="https://raw.githubusercontent.com/TonyStarkCodes/Media/refs/heads/main/Screenshot%202026-06-27%20213432.png" title="BEFORE using Caching" alt="Second Photo" width="49%" />
</div>

Tracks application performance including:

* Time to First Token (TTFT)
* Total generation latency
* Redis lookup latency
* BM25 re-ranking latency
* Cache hit rate
* Token usage
* Estimated API cost
* Failure rate


## Backend

* FastAPI backend with asynchronous architecture
* PostgreSQL / SQLite using SQLAlchemy
* Redis semantic caching with RediSearch
* Dense Vector Search + BM25 re-ranking
* Streaming LLM responses
* Persistent chat history
* File uploads with Retrieval-Augmented Generation (RAG)
* Azure OpenAI / OpenAI compatible provider abstraction
* GitHub MCP integration
* Background task processing
* Real-time telemetry and performance metrics
* JWT authentication with protected API routes
* Production observability and evaluation pipeline
* Automatic AI response quality scoring
* Cost tracking and cache savings analytics
* Time-to-first-token (TTFT) monitoring
* Skill-based prompt orchestration
* Conversation rename/delete support
* Vector store powered document indexing
* Async telemetry recording for every interaction
* Failure recovery and telemetry alerting

---

# Advanced AI Observability

![](https://raw.githubusercontent.com/TonyStarkCodes/Media/refs/heads/main/Screenshot%202026-06-27%20213149.png)

Yggdrasil AI now includes a production-style observability stack for monitoring AI quality, cost, latency, and cache efficiency.

### Included Monitoring Capabilities

* AI response quality evaluations
* Hallucination detection
* Relevance and completeness scoring
* Cache hit analytics
* Token consumption tracking
* Cost estimation pipeline
* Latency distribution monitoring
* TTFT measurement
* Evaluation sampling pipeline
* Alert generation and resolution
* Historical quality snapshots
* Historical cost snapshots

### Evaluation Pipeline

The backend includes an automated evaluation worker that:

1. Samples production conversations
2. Evaluates AI responses
3. Scores correctness and helpfulness
4. Detects hallucinations
5. Stores longitudinal quality metrics
6. Generates alerts when quality degrades

This architecture is designed to mimic real-world AI production systems.


---

## Frontend

* React + TypeScript
* Vite
* Responsive chat interface
* Conversation history
* File uploads
* Real-time streamed responses

---

# Architecture Decisions

## Provider-Agnostic Conversation Memory

Instead of using OpenAI's Responses API conversation storage, Yggdrasil stores messages in its own database.

This approach provides:

* Complete ownership of conversation history
* Easier migration to Anthropic, Gemini, local models, or future providers
* Full control over memory management
* Better long-term maintainability

Although provider-managed memory requires less code, database-backed conversations make the overall architecture significantly more flexible.

---

# Supported File Types

### Documents

```
.art .bat .brf .c .cls .css .csv .diff .doc .docx .dot .eml
.es .h .hs .htm .html .hwp .hwpx .ics .ifb .java .js .json
.keynote .ksh .ltx .mail .markdown .md .mht .mhtml .mjs
.nws .odt .pages .patch .pdf .pl .pm .pot .ppa .pps .ppt
.pptx .pwz .py .rst .rtf .scala .sh .shtml .srt .sty .svg
.svgz .tex .text .txt .tsv .vcf .vtt .wiz .xla .xlb .xlc
.xlm .xls .xlsx .xlt .xlw .xml .yaml .yml
```

### Images

```
.png
.jpg
.jpeg
.webp
.gif
```

---

# Tech Stack

## Frontend

* React 18
* TypeScript
* Vite
* Context API

## Backend

* Python
* FastAPI
* SQLAlchemy
* PostgreSQL
* SQLite
* Redis
* RediSearch
* Azure AI Foundry / OpenAI
* Model Context Protocol (MCP)

---

# Running Locally

## Prerequisites

* Node.js 18+
* Python 3.10+
* Docker
* Git

## Clone

```bash
git clone https://github.com/AanshOjha/Yggdrasil-AI.git
cd Yggdrasil-AI
```

---

## Backend

```bash
cd backend

python -m venv venv

# Windows
venv\Scripts\activate

pip install -r requirements.txt
```

Create a `.env`

```env
AZURE_ENDPOINT=
AZURE_TOKEN_PROVIDER=
DEPLOYMENT_NAME=
SECRET_KEY=
DATABASE_URL=
OPENAI_API_KEY=
YGGDRASIL_PROVIDER=azure
REDIS_URL=redis://localhost:6379
```

Start PostgreSQL

```bash
docker-compose up -d
```

Run the backend

```bash
uvicorn app.main:app --reload
```

Backend:

```
http://localhost:8000
```

API Documentation:

```
http://localhost:8000/docs
```

Observability APIs:

```
http://localhost:8000/api/observability
```

---

## Frontend

```bash
cd frontend

npm install

npm run dev
```

Frontend:

```
http://localhost:5173
```

---

# Backend API Reference

All protected endpoints require:

```http
Authorization: Bearer <JWT_TOKEN>
```

---

## Authentication APIs

### Register User

```http
POST /auth/register
```

Request Body:

```json
{
  "email": "user@example.com",
  "password": "strongpassword"
}
```

---

### Login User

```http
POST /auth/login
```

Request Body:

```json
{
  "email": "user@example.com",
  "password": "strongpassword"
}
```

Response:

```json
{
  "access_token": "jwt-token",
  "token_type": "bearer"
}
```

---

### Get Current User

```http
GET /auth/me
```

---

## Conversation APIs

### Create Conversation

```http
POST /conversations
```

Request Body:

```json
{}
```

---

### Get All Conversations

```http
GET /conversations
```

---

### Rename Conversation

```http
PATCH /conversations/{conversation_id}
```

Request Body:

```json
{
  "title": "System Design Interview"
}
```

---

### Delete Conversation

```http
DELETE /conversations/{conversation_id}
```

---

## Chat APIs

### Send Message

```http
POST /chat
```

Request Body:

```json
{
  "conversation_id": "conversation-uuid",
  "message": "Review this Python code for optimization.",
  "options": {
    "temperature": 0.7,
    "max_tokens": 1000
  }
}
```

Features included automatically:

* Streaming responses
* Semantic cache lookup
* Skill routing
* Telemetry collection
* Token tracking
* Cost estimation
* TTFT monitoring

---

### Get Conversation Messages

```http
GET /chat/{conversation_id}/messages
```

---

## File APIs

### Upload File

```http
POST /files/upload
```

Content-Type:

```http
multipart/form-data
```

Form Field:

```text
file=<uploaded_file>
```

Capabilities:

* Automatic vector indexing
* Image understanding support
* Document retrieval support
* OpenAI vector store integration

---

### Get Uploaded Files

```http
GET /files
```

---

## Observability APIs

### Get System Overview

```http
GET /api/observability/overview
```

Query Parameters:

```text
lookback_days=7
```

Returns:

* Cache hit rate
* Total requests
* Token usage
* Average quality score
* Hallucination rate
* Total AI cost

---

### Get Quality Metrics

```http
GET /api/observability/quality
```

Query Parameters:

```text
lookback_hours=24
limit=100
```

---

### Get Cost Metrics

```http
GET /api/observability/cost
```

Query Parameters:

```text
lookback_hours=24
limit=100
```

---

### Get Interaction Logs

```http
GET /api/observability/interactions
```

Query Parameters:

```text
page=1
page_size=20
model=gpt-4
skill=code_review
cache_hit=true
```

---

### Get Evaluation Pipeline Status

```http
GET /api/observability/evaluations/status
```

---

### Trigger Evaluation Cycle

```http
POST /api/observability/evaluations/trigger
```

This manually triggers AI quality evaluations.

---

# Project Structure

```text
backend/
 ├── api/                # API routes
 ├── services/           # AI orchestration and telemetry
 ├── models/             # SQLAlchemy models
 ├── schemas/            # Pydantic schemas
 ├── skills/             # AI skill prompts
 ├── db/                 # Database setup
 └── config/             # Observability configuration

frontend/
 ├── components/         # UI components
 ├── pages/              # Application pages
 ├── services/           # API integrations
 ├── context/            # Authentication state
 └── assets/             # Static assets
```

---

# Current AI Skills

| Skill | Purpose |
|---|---|
| General Chat | Generic assistant conversations |
| Resume Review | Resume analysis and improvement |
| Code Review | Technical code analysis |
| Interview Coach | Mock interview and preparation |

---

# Engineering Highlights

### Semantic Caching Architecture

The cache pipeline combines:

1. Embedding similarity search
2. Redis vector retrieval
3. BM25 lexical re-ranking
4. Threshold filtering
5. Cached streaming response replay

This reduces unnecessary LLM calls while maintaining response accuracy.

### Production Telemetry

Each AI interaction records:

* Prompt metadata
* Model information
* Token usage
* Cached token usage
* Latency metrics
* TTFT metrics
* Cost estimates
* Skill selection
* Failure information
* Evaluation scores

### Provider Agnostic Design

The application is intentionally designed to support:

* Azure OpenAI
* OpenAI-compatible APIs
* Future Anthropic integration
* Future local model integration
* Multi-provider routing

---

# Roadmap

* Multi-agent workflows
* More MCP servers
* Voice conversations
* Additional LLM providers
* Advanced analytics
* Team workspaces
* Plugin ecosystem

---

# License

Licensed under the MIT License.