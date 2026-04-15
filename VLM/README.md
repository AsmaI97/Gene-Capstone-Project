# Sehhati AI Pipeline

A production-ready AI-powered medical lab report analysis pipeline. Upload a lab report image and get fully structured JSON data extracted using Vision Language Models (VLM).

## Features

- **VLM-Powered Extraction** — Uses Llama 4 Scout 17B via Groq to analyze lab report images and extract structured data
- **Generic Lab Report Schema** — Handles any lab report type (CBC, metabolic panels, lipid panels, thyroid, urinalysis, and more)
- **Structured JSON Output** — Returns validated, well-structured JSON with patient info, metadata, and all test results grouped by panel
- **YAML + Jinja2 Prompts** — Maintainable prompt templates with variable injection
- **Comprehensive Validation** — Image type, size, and content validation with detailed error responses
- **OpenAI-Compatible API** — Swappable VLM provider (Groq, OpenAI, or any compatible endpoint)

## Tech Stack

- **FastAPI** — Async web framework
- **OpenAI SDK** — VLM client (OpenAI-compatible, pointed at Groq)
- **Pydantic** — Schema validation and DTOs
- **Jinja2 + YAML** — Prompt templating engine
- **uv** — Fast Python package manager

## Getting Started

### Prerequisites

Before you start, you need these installed on your machine:

- **Python 3.14+** — The programming language. Check if you have it by running `python3 --version` in your terminal
- **uv** — A fast Python package manager (think of it as a helper that installs everything for you)
- **A Groq API key** — This is like a password that lets our app talk to the AI model

### Step-by-Step Setup (From Scratch)

**1. Install uv (the package manager)**

Open your terminal and paste this:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then restart your terminal (close it and open it again) so the `uv` command works.

To check it installed correctly:

```bash
uv --version
```

You should see something like `uv 0.11.x`.

**2. Get a Groq API key**

1. Go to [console.groq.com](https://console.groq.com)
2. Sign up / log in
3. Go to **API Keys** in the sidebar
4. Click **Create API Key**
5. Copy the key — it starts with `gsk_...`
6. Save it somewhere, you'll need it in step 5

**3. Clone (download) the project**

```bash
git clone https://github.com/MajidRaimi/sehhati-ai-pipeline.git
cd sehhati-ai-pipeline
```

This downloads the project and moves you inside the project folder.

**4. Create the virtual environment and install dependencies**

```bash
uv sync
```

That's it! This single command does two things:
- Creates an isolated Python environment (`.venv/` folder) so this project's packages don't mess with your other Python projects
- Installs all the packages the project needs (FastAPI, OpenAI SDK, etc.)

**5. Create the environment file (your secret config)**

Create a file called `.env` in the project root folder:

```bash
touch .env
```

Open it in any text editor and paste this (replace `your-groq-api-key-here` with the key from step 2):

```env
OPENAI_API_KEY=your-groq-api-key-here
OPENAI_BASE_URL=https://api.groq.com/openai/v1
VLM_MODEL=meta-llama/llama-4-scout-17b-16e-instruct
VLM_MAX_TOKENS=8192
VLM_TEMPERATURE=0.1
```

> **Important:** Never share this file or commit it to GitHub. It contains your secret API key.

**6. Start the server**

```bash
uv run python main.py
```

You should see:

```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete.
```

The API is now running on your machine!

**7. Check that it works**

Open a **new terminal tab** (keep the server running in the first one) and run:

```bash
curl http://localhost:8000/ping
```

You should see: `pong`

**8. Try analyzing a lab report**

Option A — Open `http://localhost:8000/docs` in your browser. You'll see a nice interactive page where you can upload an image and test the API.

Option B — Use curl in your terminal:

```bash
curl -X POST http://localhost:8000/vlm/analyze \
  -F "image=@path/to/your/lab_report.jpg"
```

Replace `path/to/your/lab_report.jpg` with the actual path to your lab report image.

The API accepts JPEG, PNG, WebP, TIFF, and BMP images (max 10MB).

### Stopping the Server

Press `Ctrl + C` in the terminal where the server is running.

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Status check |
| `GET` | `/health` | Health check |
| `GET` | `/ping` | Returns "pong" |
| `POST` | `/vlm/analyze` | Upload lab report image for analysis |

### Usage

```bash
curl -X POST http://localhost:8000/vlm/analyze \
  -F "image=@lab_report.jpg"
```

Interactive docs available at `http://localhost:8000/docs`.

## Project Structure

```
app/
├── __init__.py              # FastAPI app + router registration
├── config.py                # Environment-driven configuration
├── prompts/
│   ├── __init__.py          # Jinja2 + YAML prompt engine
│   └── templates/
│       └── lab_report.yaml  # VLM extraction prompt template
├── routers/
│   └── vlm.py               # /vlm/analyze endpoint
├── schemas/
│   └── vlm.py               # Pydantic DTOs (LabReportData, TestResult, etc.)
└── services/
    ├── image.py              # Image validation & persistence
    └── vlm.py                # VLM client & analysis logic
```

## License

Private — All rights reserved.
