# MCP + LLM Orchestration Demo

A web UI demonstrating how LLMs (Gemini, local models) use MCP tools to answer natural language math questions.

```
User: "what is 10 times factorial of 5?"
         │
         ▼
┌─────────────────────────────────────┐
│  1. MCP: Discover available tools   │
│  2. LLM: Decide which tool to call  │
│  3. MCP: Execute tool               │
│  4. LLM: Chain more calls if needed │
│  5. Return final answer             │
└─────────────────────────────────────┘
         │
         ▼
Answer: 1200
```

## Quick Start

```bash
# Install dependencies
uv pip install -r requirements.txt

# Run the web UI
python app.py
```

Open http://localhost:8000 (auto-finds free port)

## Features

- **Multiple LLMs**: Gemini 3/2.5/2.0 and local models (Qwen, Llama, Gemma via MLX)
- **Live Execution Log**: Watch tool calls happen in real-time
- **MCP Tools**: Calculator, fibonacci, primes, trig functions, and more
- **Smart Evaluate**: `evaluate("factorial(5) + fibonacci(10)")` just works

## Available MCP Tools

| Tool | Description | Example |
|------|-------------|---------|
| `add`, `subtract`, `multiply`, `divide` | Basic math | `multiply(6, 7)` |
| `factorial(n)` | n! | `factorial(5)` → 120 |
| `fibonacci(n)` | nth Fibonacci | `fibonacci(10)` → 55 |
| `fibonacci_sum(n)` | Sum of first n Fibonacci | `fibonacci_sum(10)` → 88 |
| `prime_sum(n)` | Sum of first n primes | `prime_sum(10)` → 129 |
| `nth_prime(n)` | nth prime number | `nth_prime(5)` → 11 |
| `is_prime(n)` | Check if prime | `is_prime(17)` → True |
| `power(a, b)` | a^b | `power(2, 10)` → 1024 |
| `sqrt(n)` | Square root | `sqrt(144)` → 12 |
| `evaluate(expr)` | Evaluate expression | `evaluate("sum(factorial(i) for i in range(1,6))")` |

## Architecture

```
┌─────────────────────────────────────────┐
│  CORE FUNCTIONS (_add, _fibonacci...)   │  ← Single implementation
└────────────────┬────────────────────────┘
                 │
    ┌────────────┴────────────┐
    │                         │
    ▼                         ▼
┌─────────────┐       ┌──────────────┐
│  MCP Tools  │       │MATH_FUNCTIONS│
│ (wrappers)  │       │  (registry)  │
└─────────────┘       └──────┬───────┘
                             │
                             ▼
                      ┌──────────┐
                      │ evaluate │ ← Can use ALL functions
                      └──────────┘
```

## Files

| File | Description |
|------|-------------|
| `server.py` | FastMCP server with math tools |
| `app.py` | FastAPI web UI with LLM orchestration |
| `client.py` | Simple test client |

## Models

**Cloud (Gemini)**:
- `gemini-3-pro-preview`, `gemini-3-flash-preview`
- `gemini-2.5-pro`, `gemini-2.5-flash`
- `gemini-2.0-flash`

**Local (MLX)**:
- `local:qwen2.5-7b` - Best for tool calling
- `local:llama3.1-8b` - Good
- `local:qwen2.5-3b`, `local:llama3.2-3b` - OK
- `local:gemma-2-2b` - Weak

## Environment Variables

```bash
export GOOGLE_API_KEY="your-key"  # For Gemini
```

## Example Queries

- `5 + 3 * 4` → uses evaluate with BODMAS
- `factorial of 7` → single tool call
- `10 times factorial of 5` → multi-step: factorial(5) → multiply(10, 120)
- `sum of first 10 fibonacci numbers` → fibonacci_sum(10)
- `is factorial(6) greater than prime_sum(20)?` → multi-step comparison
