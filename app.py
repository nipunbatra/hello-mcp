"""Web UI for Calculator MCP Server - Educational Demo with Live Orchestration Logs"""
import asyncio
import json
import time
import os
from datetime import datetime
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from fastmcp import Client
from google import genai
from google.genai import types

app = FastAPI()

# Initialize Gemini client
gemini = genai.Client()

# Local MLX models (lazy loaded)
local_models = {}

# Available local models (HuggingFace repo)
# Larger models = better at tool calling but slower
LOCAL_MODELS = {
    "local:qwen2.5-7b": "mlx-community/Qwen2.5-7B-Instruct-4bit",  # Best for tools
    "local:llama3.1-8b": "mlx-community/Llama-3.1-8B-Instruct-4bit",  # Good
    "local:qwen2.5-3b": "mlx-community/Qwen2.5-3B-Instruct-4bit",  # OK
    "local:llama3.2-3b": "mlx-community/Llama-3.2-3B-Instruct-4bit",  # OK
    "local:gemma-2-2b": "mlx-community/gemma-2-2b-it-4bit",  # Weak
}


def get_local_model(model_name: str):
    global local_models

    if model_name not in local_models:
        if model_name not in LOCAL_MODELS:
            return None, None

        from mlx_lm import load
        repo = LOCAL_MODELS[model_name]
        model, tokenizer = load(repo)
        local_models[model_name] = (model, tokenizer)

    return local_models[model_name]


def mcp_schema_to_gemini(mcp_tool) -> types.FunctionDeclaration:
    """Convert MCP tool schema to Gemini FunctionDeclaration"""
    props = {}
    required = []

    if mcp_tool.inputSchema and "properties" in mcp_tool.inputSchema:
        for name, schema in mcp_tool.inputSchema["properties"].items():
            # Map JSON schema types to Gemini types
            type_map = {"number": "NUMBER", "string": "STRING", "integer": "INTEGER", "boolean": "BOOLEAN"}
            gemini_type = type_map.get(schema.get("type", "string"), "STRING")
            props[name] = types.Schema(type=gemini_type, description=schema.get("description", ""))

        required = mcp_tool.inputSchema.get("required", [])

    return types.FunctionDeclaration(
        name=mcp_tool.name,
        description=mcp_tool.description or "",
        parameters=types.Schema(type="OBJECT", properties=props, required=required)
    )

# Store call history and connected websockets
call_history = []
connected_clients: list[WebSocket] = []


class CalculateRequest(BaseModel):
    operation: str
    a: float
    b: float


class NaturalLanguageRequest(BaseModel):
    expression: str
    model: str = "gemini-2.0-flash"


GEMINI_MODELS = [
    # Gemini 3 series
    "gemini-3-pro-preview",
    "gemini-3-flash-preview",
    # Gemini 2.5 series
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    # Gemini 2.0 series
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
]

# All available models (Gemini + Local)
ALL_MODELS = GEMINI_MODELS + list(LOCAL_MODELS.keys())


async def broadcast_log(step: str, detail: str, level: str = "info"):
    """Send log message to all connected websocket clients"""
    msg = json.dumps({
        "type": "log",
        "timestamp": datetime.now().strftime("%H:%M:%S.%f")[:-3],
        "step": step,
        "detail": detail,
        "level": level
    })
    for ws in connected_clients:
        try:
            await ws.send_text(msg)
        except:
            pass


async def broadcast_result(call_info: dict):
    """Send final result to all connected clients"""
    msg = json.dumps({"type": "result", "call": call_info})
    for ws in connected_clients:
        try:
            await ws.send_text(msg)
        except:
            pass


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connected_clients.remove(websocket)


@app.post("/calculate")
async def calculate(req: CalculateRequest):
    start_time = time.time()

    # Step 1: Receive request
    await broadcast_log("REQUEST", f"Received HTTP POST /calculate", "info")
    await broadcast_log("PARSE", f"Operation: {req.operation}, Arguments: a={req.a}, b={req.b}", "info")
    await asyncio.sleep(0.1)  # Small delay for visual effect

    # Step 2: Initialize MCP Client
    await broadcast_log("MCP_INIT", "Creating MCP Client connection to server.py", "info")
    await asyncio.sleep(0.1)

    async with Client("server.py") as client:
        await broadcast_log("MCP_CONNECT", "Connected via stdio transport (spawned subprocess)", "success")
        await asyncio.sleep(0.1)

        # Step 3: Build MCP request
        mcp_request = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {
                "name": req.operation,
                "arguments": {"a": req.a, "b": req.b}
            }
        }
        await broadcast_log("MCP_REQUEST", f"Building JSON-RPC request", "info")
        await broadcast_log("MCP_REQUEST", json.dumps(mcp_request, indent=2), "code")
        await asyncio.sleep(0.1)

        # Step 4: Send to server
        await broadcast_log("MCP_SEND", f"Sending request to MCP server...", "info")

        try:
            result = await client.call_tool(req.operation, {"a": req.a, "b": req.b})
            end_time = time.time()

            # Step 5: Parse response
            await broadcast_log("MCP_RECV", "Received response from MCP server", "success")

            if hasattr(result, 'content') and result.content:
                output = result.content[0].text if hasattr(result.content[0], 'text') else str(result.content[0])
            elif hasattr(result, 'text'):
                output = result.text
            else:
                output = str(result)

            mcp_response = {"content": [{"type": "text", "text": output}]}
            await broadcast_log("MCP_RESPONSE", json.dumps(mcp_response, indent=2), "code")
            await asyncio.sleep(0.1)

            # Step 6: Return result
            duration_ms = (end_time - start_time) * 1000
            await broadcast_log("COMPLETE", f"Result: {output} (took {duration_ms:.0f}ms)", "success")

            call_info = {
                "timestamp": datetime.now().isoformat(),
                "tool": req.operation,
                "input": {"a": req.a, "b": req.b},
                "output": output,
                "duration_ms": duration_ms,
                "status": "success",
                "mcp_request": mcp_request,
                "mcp_response": mcp_response
            }
            call_history.insert(0, call_info)
            if len(call_history) > 50:
                call_history.pop()

            await broadcast_result(call_info)
            return {"result": output, "call": call_info}

        except Exception as e:
            await broadcast_log("ERROR", str(e), "error")
            call_info = {
                "timestamp": datetime.now().isoformat(),
                "tool": req.operation,
                "input": {"a": req.a, "b": req.b},
                "error": str(e),
                "status": "error"
            }
            call_history.insert(0, call_info)
            await broadcast_result(call_info)
            return {"error": str(e), "call": call_info}


@app.get("/tools")
async def list_tools():
    async with Client("server.py") as client:
        tools = await client.list_tools()
        return [{
            "name": t.name,
            "description": t.description,
            "inputSchema": t.inputSchema
        } for t in tools]


@app.get("/history")
async def get_history():
    return call_history[:20]


@app.get("/models")
async def get_models():
    return ALL_MODELS


@app.delete("/history")
async def clear_history():
    call_history.clear()
    return {"status": "cleared"}


async def run_with_local_llm(req: NaturalLanguageRequest, mcp_client, mcp_tools):
    """Run query with local MLX model - MULTI-STEP tool calling loop"""
    from mlx_lm import generate
    import re

    model, tokenizer = get_local_model(req.model)
    if model is None:
        raise ValueError(f"Local model {req.model} not found")

    await broadcast_log("LOCAL_LOAD", f"Loaded {req.model}", "success")

    # Build tool descriptions
    tool_list = []
    for t in mcp_tools:
        params = t.inputSchema.get("properties", {}) if t.inputSchema else {}
        param_str = ", ".join(f"{k}: {v.get('type', 'any')}" for k, v in params.items())
        tool_list.append(f"{t.name}({param_str}) - {t.description}")
    tools_text = "\n".join(tool_list)

    all_calls = []
    max_steps = 5

    for step in range(max_steps):
        # Build prompt based on whether we have previous results
        if all_calls:
            history = "\n".join([f"  {c['tool']}({c['args']}) = {c['result']}" for c in all_calls])
            prompt_text = f"""Results so far:
{history}

Question: {req.expression}
If done, respond: {{"answer": NUMBER}}
If need more: {{"tool": "name", "args": {{...}}}}
JSON only:"""
        else:
            prompt_text = f"""You are a calculator. Call ONE tool per response.

Tools:
{tools_text}

IMPORTANT: Use "evaluate" for expressions with multiple operations or functions!
Arguments must be NUMBERS, never strings like "sqrt(144)".

Examples:
Q: 5 times 3
A: {{"tool": "multiply", "args": {{"a": 5, "b": 3}}}}

Q: factorial of 5
A: {{"tool": "factorial", "args": {{"n": 5}}}}

Q: sqrt of 144 times 5
A: {{"tool": "evaluate", "args": {{"expression": "sqrt(144) * 5"}}}}

Q: 10 plus factorial of 4
A: {{"tool": "evaluate", "args": {{"expression": "10 + factorial(4)"}}}}

Q: {req.expression}
A:"""

        messages = [{"role": "user", "content": prompt_text}]
        if hasattr(tokenizer, 'apply_chat_template'):
            prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        else:
            prompt = f"User: {prompt_text}\nAssistant:"

        await broadcast_log("LLM_CALL", f"[Step {step+1}] Generating...", "info")

        response = generate(model, tokenizer, prompt=prompt, max_tokens=1024, verbose=False)
        response = response.replace("<eos>", "").replace("<end_of_turn>", "").strip()

        await broadcast_log("LLM_RAW", response[:150], "code")

        # Parse JSON
        try:
            response_clean = re.sub(r'```json\s*', '', response)
            response_clean = re.sub(r'```', '', response_clean).strip()

            try:
                # Only take first JSON object (model sometimes outputs multiple)
                first_json = response_clean.split('\n')[0].strip()
                parsed = json.loads(first_json)
            except:
                # Fallback: find first complete JSON object
                match = re.search(r'(\{[^}]+\})', response_clean)
                if match:
                    parsed = json.loads(match.group(1))
                else:
                    raise ValueError("No JSON")

            # Check for final answer
            if "answer" in parsed:
                await broadcast_log("FINAL", f"Answer: {parsed['answer']}", "success")
                return str(parsed["answer"]), all_calls

            # Execute tool
            if "tool" in parsed and "args" in parsed:
                fn_name = parsed["tool"]
                fn_args = parsed["args"]

                await broadcast_log("LLM_DECISION", f"Call: {fn_name}({json.dumps(fn_args)})", "success")
                await broadcast_log("MCP_EXEC", f"Executing {fn_name}...", "info")

                result = await mcp_client.call_tool(fn_name, fn_args)
                if hasattr(result, 'content') and result.content:
                    output = result.content[0].text if hasattr(result.content[0], 'text') else str(result.content[0])
                else:
                    output = str(result)

                await broadcast_log("MCP_RESULT", f"→ {output}", "success")
                all_calls.append({"tool": fn_name, "args": fn_args, "result": output})
                continue  # Loop for next step

        except Exception as e:
            await broadcast_log("PARSE_ERR", str(e), "error")
            break

    # Return last result
    final = all_calls[-1]["result"] if all_calls else response[:50]
    await broadcast_log("FINAL", f"Answer: {final}", "success")
    return final, all_calls


@app.post("/parse")
async def parse_natural_language(req: NaturalLanguageRequest):
    """Agentic loop: LLM calls MCP tools multiple times until done"""
    await broadcast_log("NL_INPUT", f'User: "{req.expression}"', "info")

    try:
        async with Client("server.py") as mcp_client:
            # Step 1: Discover tools from MCP server
            await broadcast_log("MCP_DISCOVER", "Connecting to MCP server...", "info")
            mcp_tools = await mcp_client.list_tools()
            tool_names = [t.name for t in mcp_tools]
            await broadcast_log("MCP_TOOLS", f"Found: {json.dumps(tool_names)}", "success")

            # Check if using local model
            if req.model.startswith("local:"):
                final_result, all_calls = await run_with_local_llm(req, mcp_client, mcp_tools)

                call_info = {
                    "timestamp": datetime.now().isoformat(),
                    "tool": "multi-step",
                    "input": {"expression": req.expression},
                    "output": final_result,
                    "steps": all_calls,
                    "status": "success",
                    "mcp_request": {"steps": len(all_calls)},
                    "mcp_response": {"result": final_result}
                }
                call_history.insert(0, call_info)
                await broadcast_result(call_info)
                return {"result": final_result, "call": call_info}

            # Step 2: Convert MCP tools to Gemini format
            gemini_tools = [types.Tool(function_declarations=[
                mcp_schema_to_gemini(t) for t in mcp_tools
            ])]

            # Step 3: Agentic loop - keep calling tools until Gemini gives final answer
            messages = [types.Content(role="user", parts=[types.Part(text=req.expression)])]
            max_iterations = 10
            final_result = None
            all_calls = []

            for i in range(max_iterations):
                await broadcast_log("LLM_CALL", f"[Step {i+1}] Sending to {req.model}...", "info")

                response = gemini.models.generate_content(
                    model=req.model,
                    contents=messages,
                    config=types.GenerateContentConfig(tools=gemini_tools)
                )

                candidate = response.candidates[0]
                parts = candidate.content.parts

                # Check for function calls
                function_calls = [p for p in parts if hasattr(p, 'function_call') and p.function_call]

                if function_calls:
                    # Add assistant's response to conversation
                    messages.append(candidate.content)

                    # Execute each function call via MCP
                    function_responses = []
                    for fc_part in function_calls:
                        fn_call = fc_part.function_call
                        args = dict(fn_call.args)

                        await broadcast_log("LLM_DECISION", f"Call: {fn_call.name}({json.dumps(args)})", "success")

                        # Execute via MCP
                        await broadcast_log("MCP_EXEC", f"Executing {fn_call.name}...", "info")
                        result = await mcp_client.call_tool(fn_call.name, args)

                        if hasattr(result, 'content') and result.content:
                            output = result.content[0].text if hasattr(result.content[0], 'text') else str(result.content[0])
                        else:
                            output = str(result)

                        await broadcast_log("MCP_RESULT", f"→ {output}", "success")

                        all_calls.append({"tool": fn_call.name, "args": args, "result": output})

                        # Build function response
                        function_responses.append(types.Part(function_response=types.FunctionResponse(
                            name=fn_call.name,
                            response={"result": output}
                        )))

                    # Add function results to conversation
                    messages.append(types.Content(role="user", parts=function_responses))

                else:
                    # No more function calls - get final text response
                    text_parts = [p for p in parts if hasattr(p, 'text') and p.text]
                    if text_parts:
                        final_result = text_parts[0].text
                        await broadcast_log("FINAL", f"Answer: {final_result}", "success")
                    break

            if final_result is None:
                final_result = all_calls[-1]["result"] if all_calls else "No result"
                await broadcast_log("FINAL", f"Answer: {final_result}", "success")

            call_info = {
                "timestamp": datetime.now().isoformat(),
                "tool": "multi-step",
                "input": {"expression": req.expression},
                "output": final_result,
                "steps": all_calls,
                "status": "success",
                "mcp_request": {"steps": len(all_calls)},
                "mcp_response": {"result": final_result}
            }
            call_history.insert(0, call_info)
            await broadcast_result(call_info)

            return {"result": final_result, "call": call_info}

    except Exception as e:
        import traceback
        await broadcast_log("ERROR", f"{str(e)}\n{traceback.format_exc()}", "error")
        return {"error": str(e)}


@app.get("/", response_class=HTMLResponse)
async def home():
    return """
<!DOCTYPE html>
<html>
<head>
    <title>MCP Calculator - Live Orchestration Demo</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: 'SF Mono', Consolas, monospace; background: #0d1117; color: #c9d1d9; min-height: 100vh; }
        .header { background: linear-gradient(135deg, #238636 0%, #1f6feb 100%); padding: 20px; text-align: center; }
        .header h1 { color: #fff; font-size: 1.5em; font-weight: 600; }
        .header p { color: rgba(255,255,255,0.8); margin-top: 5px; font-size: 14px; }

        .container { max-width: 1400px; margin: 0 auto; padding: 20px; display: grid; grid-template-columns: 320px 1fr 1fr; gap: 15px; }

        .panel { background: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 15px; }
        h2 { color: #58a6ff; margin-bottom: 12px; font-size: 13px; text-transform: uppercase; letter-spacing: 1px; }

        .calc-section input { width: 100%; padding: 10px; border: 1px solid #30363d; border-radius: 6px; background: #0d1117; color: #fff; font-size: 16px; margin-bottom: 8px; font-family: inherit; }
        .ops { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-bottom: 12px; }
        .op-btn { padding: 12px; border: 2px solid #30363d; border-radius: 6px; background: #0d1117; color: #c9d1d9; font-size: 18px; cursor: pointer; transition: all 0.15s; }
        .op-btn:hover { border-color: #58a6ff; }
        .op-btn.selected { border-color: #238636; background: rgba(35,134,54,0.2); color: #3fb950; }
        .execute-btn { width: 100%; padding: 12px; border: none; border-radius: 6px; background: #238636; color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
        .execute-btn:hover { background: #2ea043; }
        .execute-btn:disabled { opacity: 0.5; cursor: not-allowed; }
        .result-box { margin-top: 12px; padding: 15px; background: #0d1117; border: 1px solid #30363d; border-radius: 6px; text-align: center; }
        .result-value { font-size: 28px; font-weight: bold; color: #58a6ff; }

        .nl-section { margin-bottom: 15px; }
        .nl-section input { width: 100%; padding: 12px; border: 1px solid #30363d; border-radius: 6px; background: #0d1117; color: #fff; font-size: 14px; margin-bottom: 8px; font-family: inherit; }
        .nl-section input:focus { border-color: #8957e5; outline: none; }
        .model-select { width: 100%; padding: 10px; border: 1px solid #30363d; border-radius: 6px; background: #0d1117; color: #8b949e; font-size: 12px; margin-bottom: 8px; font-family: inherit; }
        .nl-btn { background: #8957e5; }
        .nl-btn:hover { background: #a371f7; }
        .nl-hint { font-size: 11px; color: #8b949e; margin-top: 6px; }
        .examples { margin-top: 12px; }
        .examples-label { font-size: 11px; color: #8b949e; margin-bottom: 6px; }
        .example-chips { display: flex; flex-wrap: wrap; gap: 6px; }
        .chip { background: #21262d; border: 1px solid #30363d; padding: 4px 10px; border-radius: 12px; font-size: 11px; cursor: pointer; color: #c9d1d9; }
        .chip:hover { border-color: #58a6ff; color: #58a6ff; }
        .manual-section { margin-top: 15px; border: 1px solid #30363d; border-radius: 6px; padding: 10px; }
        .manual-section summary { cursor: pointer; color: #8b949e; font-size: 12px; }
        .manual-section[open] summary { margin-bottom: 10px; }

        .tools-section { margin-top: 15px; }
        .tool-card { background: #0d1117; border: 1px solid #30363d; border-radius: 6px; padding: 10px; margin-bottom: 8px; font-size: 12px; }
        .tool-name { color: #d2a8ff; font-weight: bold; }
        .tool-desc { color: #8b949e; margin-top: 3px; }

        /* Live Log Panel */
        .log-panel { }
        .log-container { max-height: 600px; overflow-y: auto; background: #0d1117; border: 1px solid #30363d; border-radius: 6px; padding: 10px; }
        .log-entry { padding: 6px 8px; margin-bottom: 4px; border-radius: 4px; font-size: 12px; display: flex; gap: 10px; align-items: flex-start; }
        .log-entry.info { background: rgba(56,139,253,0.1); border-left: 3px solid #58a6ff; }
        .log-entry.success { background: rgba(35,134,54,0.1); border-left: 3px solid #3fb950; }
        .log-entry.error { background: rgba(248,81,73,0.1); border-left: 3px solid #f85149; }
        .log-entry.code { background: #161b22; border-left: 3px solid #8b949e; }
        .log-time { color: #8b949e; min-width: 75px; }
        .log-step { color: #d2a8ff; min-width: 100px; font-weight: bold; }
        .log-detail { color: #c9d1d9; white-space: pre-wrap; word-break: break-all; }
        .log-entry.code .log-detail { color: #7ee787; font-size: 11px; }
        .clear-btn { margin-top: 10px; padding: 8px; border: 1px solid #30363d; border-radius: 4px; background: transparent; color: #8b949e; cursor: pointer; font-size: 12px; }
        .clear-btn:hover { border-color: #58a6ff; color: #58a6ff; }

        /* History Panel */
        .history-panel { }
        .history-container { max-height: 600px; overflow-y: auto; }
        .call-item { background: #0d1117; border: 1px solid #30363d; border-radius: 6px; padding: 12px; margin-bottom: 10px; font-size: 12px; }
        .call-item.success { border-left: 3px solid #3fb950; }
        .call-item.error { border-left: 3px solid #f85149; }
        .call-header { display: flex; justify-content: space-between; margin-bottom: 8px; }
        .call-tool { color: #d2a8ff; font-weight: bold; }
        .call-meta { color: #8b949e; }
        .flow-diagram { display: flex; align-items: center; gap: 8px; margin: 10px 0; flex-wrap: wrap; }
        .flow-box { padding: 6px 10px; border-radius: 4px; font-size: 11px; }
        .flow-client { background: #1f6feb; color: #fff; }
        .flow-arrow { color: #8b949e; font-size: 10px; }
        .flow-server { background: #238636; color: #fff; }
        .flow-result { background: #8957e5; color: #fff; }
        .json-block { background: #0d1117; border: 1px solid #30363d; border-radius: 4px; padding: 8px; font-size: 10px; overflow-x: auto; margin-top: 6px; white-space: pre-wrap; }
        .json-key { color: #7ee787; }
        .json-string { color: #a5d6ff; }
        .json-number { color: #79c0ff; }
        .section-label { color: #8b949e; font-size: 10px; text-transform: uppercase; letter-spacing: 0.5px; margin: 8px 0 4px 0; }
        .steps-list { background: #0d1117; border: 1px solid #30363d; border-radius: 4px; padding: 8px; margin-bottom: 8px; }
        .step-item { font-size: 11px; color: #7ee787; font-family: monospace; padding: 2px 0; }

        .status-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 6px; }
        .status-dot.connected { background: #3fb950; animation: pulse 2s infinite; }
        .status-dot.disconnected { background: #f85149; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }
    </style>
</head>
<body>
    <div class="header">
        <h1>MCP + LLM Orchestration Demo</h1>
        <p>Compare how different LLMs (Gemini, local models) use MCP tools</p>
    </div>

    <div class="container">
        <div class="panel">
            <h2>Natural Language Query</h2>
            <div class="nl-section">
                <input type="text" id="nlInput" placeholder="e.g., what is 25% of 100?" onkeypress="if(event.key==='Enter')parseNL()">
                <select id="modelSelect" class="model-select"></select>
                <button class="execute-btn nl-btn" onclick="parseNL()">Ask LLM</button>
                <div class="nl-hint">MCP tools → LLM decides → MCP executes</div>
                <div class="examples">
                    <div class="examples-label">Easy:</div>
                    <div class="example-chips">
                        <span class="chip" onclick="setQuery(this)">5 + 3 * 4</span>
                        <span class="chip" onclick="setQuery(this)">factorial of 7</span>
                        <span class="chip" onclick="setQuery(this)">2 to the power of 16</span>
                    </div>
                    <div class="examples-label" style="margin-top:8px;">Medium:</div>
                    <div class="example-chips">
                        <span class="chip" onclick="setQuery(this)">factorial(5) plus factorial(4)</span>
                        <span class="chip" onclick="setQuery(this)">square root of 144 times 5</span>
                        <span class="chip" onclick="setQuery(this)">sum of first 15 fibonacci numbers</span>
                        <span class="chip" onclick="setQuery(this)">what is 20% of factorial(6)</span>
                    </div>
                    <div class="examples-label" style="margin-top:8px;">Hard:</div>
                    <div class="example-chips">
                        <span class="chip" onclick="setQuery(this)">factorial(5) divided by fibonacci(10)</span>
                        <span class="chip" onclick="setQuery(this)">2^10 minus factorial(7) plus 100</span>
                        <span class="chip" onclick="setQuery(this)">is factorial(6) greater than fibonacci_sum(12)?</span>
                        <span class="chip" onclick="setQuery(this)">the 12th fibonacci times pi</span>
                    </div>
                    <div class="examples-label" style="margin-top:8px;">Insane:</div>
                    <div class="example-chips">
                        <span class="chip" onclick="setQuery(this)">factorial of the 7th fibonacci number</span>
                        <span class="chip" onclick="setQuery(this)">sum of factorials from 1 to 5</span>
                        <span class="chip" onclick="setQuery(this)">how many times does factorial(5) fit into 2^15?</span>
                        <span class="chip" onclick="setQuery(this)">sqrt of (factorial(6) + fibonacci(15))</span>
                    </div>
                </div>
            </div>

            <details class="manual-section">
                <summary>Manual Input (Direct MCP)</summary>
                <div class="calc-section">
                    <input type="number" id="numA" placeholder="First number" value="42">
                    <input type="number" id="numB" placeholder="Second number" value="8">
                    <div class="ops">
                        <button class="op-btn selected" data-op="add">+</button>
                        <button class="op-btn" data-op="subtract">-</button>
                        <button class="op-btn" data-op="multiply">x</button>
                        <button class="op-btn" data-op="divide">/</button>
                    </div>
                    <button class="execute-btn" id="execBtn" onclick="calculate()">Execute</button>
                    <div class="result-box">
                        <div class="result-value" id="result">-</div>
                    </div>
                </div>
            </details>

            <div class="tools-section">
                <h2>MCP Tools</h2>
                <div id="tools"></div>
            </div>
        </div>

        <div class="panel log-panel">
            <h2><span class="status-dot" id="wsStatus"></span>Live Execution Log</h2>
            <div class="log-container" id="logContainer"></div>
            <div style="display:flex;gap:8px;margin-top:10px;">
                <button class="clear-btn" onclick="clearLogs()">Clear</button>
                <button class="clear-btn" onclick="copyTrace()">Copy Trace</button>
            </div>
        </div>

        <div class="panel history-panel">
            <h2>Call History</h2>
            <div class="history-container" id="history"></div>
            <button class="clear-btn" onclick="clearHistory()">Clear History</button>
        </div>
    </div>

    <script>
        let selectedOp = 'add';
        let ws = null;

        function connectWebSocket() {
            const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
            ws = new WebSocket(`${protocol}//${location.host}/ws`);

            ws.onopen = () => {
                document.getElementById('wsStatus').className = 'status-dot connected';
            };

            ws.onclose = () => {
                document.getElementById('wsStatus').className = 'status-dot disconnected';
                setTimeout(connectWebSocket, 2000);
            };

            ws.onmessage = (event) => {
                const data = JSON.parse(event.data);
                if (data.type === 'log') {
                    addLogEntry(data);
                } else if (data.type === 'result') {
                    document.getElementById('result').textContent = data.call.output ?? data.call.error;
                    document.getElementById('execBtn').disabled = false;
                    loadHistory();
                }
            };
        }

        function addLogEntry(log) {
            const container = document.getElementById('logContainer');
            const entry = document.createElement('div');
            entry.className = `log-entry ${log.level}`;
            entry.innerHTML = `
                <span class="log-time">${log.timestamp}</span>
                <span class="log-step">${log.step}</span>
                <span class="log-detail">${escapeHtml(log.detail)}</span>
            `;
            container.appendChild(entry);
            container.scrollTop = container.scrollHeight;
        }

        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        function clearLogs() {
            document.getElementById('logContainer').innerHTML = '';
        }

        function setQuery(el) {
            document.getElementById('nlInput').value = el.textContent;
            parseNL();
        }

        function copyTrace() {
            const logs = document.querySelectorAll('.log-entry');
            const trace = Array.from(logs).map(l => {
                const time = l.querySelector('.log-time')?.textContent || '';
                const step = l.querySelector('.log-step')?.textContent || '';
                const detail = l.querySelector('.log-detail')?.textContent || '';
                return `${time} [${step}] ${detail}`;
            }).join('\\n');
            navigator.clipboard.writeText(trace).then(() => {
                alert('Trace copied to clipboard!');
            });
        }

        async function clearHistory() {
            await fetch('/history', { method: 'DELETE' });
            loadHistory();
        }

        document.querySelectorAll('.op-btn').forEach(btn => {
            btn.onclick = () => {
                document.querySelectorAll('.op-btn').forEach(b => b.classList.remove('selected'));
                btn.classList.add('selected');
                selectedOp = btn.dataset.op;
            };
        });

        async function calculate() {
            const a = parseFloat(document.getElementById('numA').value);
            const b = parseFloat(document.getElementById('numB').value);
            document.getElementById('execBtn').disabled = true;
            document.getElementById('result').textContent = '...';

            fetch('/calculate', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({operation: selectedOp, a, b})
            });
        }

        async function parseNL() {
            const expr = document.getElementById('nlInput').value.trim();
            const model = document.getElementById('modelSelect').value;
            if (!expr) return;

            document.getElementById('result').textContent = '...';

            const res = await fetch('/parse', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({expression: expr, model: model})
            });
            const data = await res.json();

            if (data.error && !data.call) {
                document.getElementById('result').textContent = data.error;
            }
        }

        async function loadModels() {
            const res = await fetch('/models');
            const models = await res.json();
            document.getElementById('modelSelect').innerHTML = models.map(m =>
                `<option value="${m}">${m}</option>`
            ).join('');
        }

        function formatJson(obj) {
            return JSON.stringify(obj, null, 2)
                .replace(/"([^"]+)":/g, '<span class="json-key">"$1"</span>:')
                .replace(/: "([^"]+)"/g, ': <span class="json-string">"$1"</span>')
                .replace(/: (-?\\d+\\.?\\d*)/g, ': <span class="json-number">$1</span>');
        }

        async function loadTools() {
            const res = await fetch('/tools');
            const tools = await res.json();
            document.getElementById('tools').innerHTML = tools.map(t => {
                const params = t.inputSchema?.properties ? Object.keys(t.inputSchema.properties).join(', ') : '';
                return `
                <div class="tool-card">
                    <div class="tool-name">${t.name}(${params})</div>
                    <div class="tool-desc">${t.description}</div>
                </div>
            `}).join('');
        }

        async function loadHistory() {
            const res = await fetch('/history');
            const history = await res.json();
            document.getElementById('history').innerHTML = history.length === 0
                ? '<p style="color:#8b949e;text-align:center;padding:40px;">No calls yet</p>'
                : history.map(c => {
                const inputStr = c.input.expression
                    ? `"${c.input.expression}"`
                    : `${c.input.a}, ${c.input.b}`;
                const stepsHtml = c.steps ? c.steps.map(s =>
                    `<div class="step-item">${s.tool}(${JSON.stringify(s.args)}) → ${s.result}</div>`
                ).join('') : '';
                return `
                <div class="call-item ${c.status}">
                    <div class="call-header">
                        <span class="call-tool">${c.tool}(${inputStr})</span>
                        <span class="call-meta">${c.duration_ms?.toFixed(0) || '-'}ms</span>
                    </div>
                    ${stepsHtml ? `<div class="section-label">Tool Calls</div><div class="steps-list">${stepsHtml}</div>` : ''}
                    <div class="flow-diagram">
                        <span class="flow-box flow-client">Client</span>
                        <span class="flow-arrow">→</span>
                        <span class="flow-box flow-server">MCP</span>
                        <span class="flow-arrow">→</span>
                        <span class="flow-box flow-result">${String(c.output ?? c.error).substring(0, 50)}</span>
                    </div>
                    <div class="section-label">Request</div>
                    <pre class="json-block">${c.mcp_request ? formatJson(c.mcp_request) : 'N/A'}</pre>
                    <div class="section-label">Response</div>
                    <pre class="json-block">${c.mcp_response ? formatJson(c.mcp_response) : formatJson({error: c.error})}</pre>
                </div>
            `}).join('');
        }

        connectWebSocket();
        loadModels();
        loadTools();
        loadHistory();
    </script>
</body>
</html>
"""

if __name__ == "__main__":
    import uvicorn
    import socket

    def find_free_port(start=8000, end=8100):
        for port in range(start, end):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex(('localhost', port)) != 0:
                    return port
        return start

    port = find_free_port()
    print(f"\n  Open: http://localhost:{port}\n")
    uvicorn.run(app, host="0.0.0.0", port=port)
