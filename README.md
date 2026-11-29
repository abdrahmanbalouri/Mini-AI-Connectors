# mini-ai-connectors

A simple AI assistant that connects to company tools and retrieves information.
Everything runs locally using free technologies.

## Folder structure

```
mini-ai-connectors/
├── server.py      # FastAPI company API + MCP server
├── agent.py       # MCP client + Ollama agent + SQLite memory
├── README.md
└── .gitignore
```

`memory.db` is created automatically when you run the agent.

## Technologies

Python, FastAPI, Ollama, MCP, Pydantic, SQLite, httpx.

## Concepts implemented

1. REST API — simple API endpoints.
2. FastAPI — company API.
3. Async Python — async/await.
4. Connectors — agent connects to company data via httpx.
5. Function Calling — AI chooses which tool to sue.
6. Pydantic — validates tool inputs.
7. MCPS erver — exposes tools through MCP.
8. MCP Client — calls MCP tools.
9. Memory — saves conversation history in SQLite.
10. Error Handling — handles errors and API timeouts.

## Tools

Only two simple tools:
- `get_employee(id)`
- `get_policy(name)`

Fake company data is used.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install fastapi uvicorn pydantic httpx "mcp<2"

# Install Ollama (https://ollama.com), then pull a free local model:
ollama pull llama3.2
```

## How to run

Terminal 1 (company API):
```bash
source .venv/bin/activate
python server.py
```

Terminal 2 (Ollama, if not already running):
```bash
ollama serve
```

Terminal 3 (agent):
```bash
source .venv/bin/activate
python agent.py
```

Example session:
```
> Who is employee 1?
Employee 1 is Ahmed, who is an Engineer in the IT department.
> What is leave policy?
The leave policy is 20 days of annual leave.
> exit
```

## Code

### server.py

```python
import sys
import httpx
from fastapi import FastAPI
from pydantic import BaseModel
from mcp.server.fastmcp import FastMCP

app = FastAPI()
mcp = FastMCP("company")

employees = {
    1: {"id": 1, "name": "Ahmed", "role": "Engineer", "dept": "IT"},
    2: {"id": 2, "name": "Fatima", "role": "HR Manager", "dept": "HR"},
}
policies = {
    "leave": "20 days annual leave.",
    "remote": "Remote work 2 days per week.",
}


class EmpIn(BaseModel):
    id: int


class PolIn(BaseModel):
    name: str


@app.get("/employee/{eid}")
async def get_employee_api(eid: int):
    data = employees.get(eid)
    if not data:
        return {"error": "not found"}
    return data


@app.get("/policy/{name}")
async def get_policy_api(name: str):
    text = policies.get(name)
    if not text:
        return {"error": "not found"}
    return {"name": name, "text": text}


@mcp.tool()
async def get_employee(id: int) -> str:
    """Get employee by id."""
    try:
        inp = EmpIn(id=id)
        async with httpx.AsyncClient() as client:
            r = await client.get(
                f"http://127.0.0.1:8000/employee/{inp.id}", timeout=5
            )
            return r.text
    except Exception as e:
        return f"error: {e}"


@mcp.tool()
async def get_policy(name: str) -> str:
    """Get company policy by name. Names: leave, remote."""
    try:
        inp = PolIn(name=name)
        async with httpx.AsyncClient() as client:
            r = await client.get(
                f"http://127.0.0.1:8000/policy/{inp.name}", timeout=5
            )
            return r.text
    except Exception as e:
        return f"error: {e}"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "mcp":
        mcp.run()
    else:
        import uvicorn

        uvicorn.run(app, host="0.0.0.0", port=8000)
```

### agent.py

```python
import asyncio, json, sqlite3, sys
import httpx
from mcp import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters

DB = "memory.db"

TOOLS = [
    {"type": "function", "function": {"name": "get_employee", "description": "Get employee by id", "parameters": {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}}},
    {"type": "function", "function": {"name": "get_policy", "description": "Get company policy by name. Names: leave, remote.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
]


def init_db():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS messages(role TEXT, content TEXT)")
    con.commit()
    con.close()


def save_msg(role, content):
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("INSERT INTO messages(role, content) VALUES (?, ?)", (role, content))
    con.commit()
    con.close()


def load_history():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("SELECT role, content FROM messages")
    rows = cur.fetchall()
    con.close()
    out = []
    for r in rows:
        out.append({"role": r[0], "content": r[1]})
    return out


async def call_mcp(tool_name, args):
    params = StdioServerParameters(command=sys.executable, args=["server.py", "mcp"])
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                res = await session.call_tool(tool_name, args)
                if res.content:
                    return res.content[0].text
                return ""
    except Exception as e:
        return f"error: {e}"


async def ask_ollama(messages):
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                "http://127.0.0.1:11434/api/chat",
                json={"model": "llama3.2", "messages": messages, "tools": TOOLS, "stream": False},
            )
            return r.json()
    except Exception as e:
        return {"error": str(e)}


async def main():
    init_db()
    print("Ask something (type exit to quit)")
    while True:
        q = input("> ")
        if q == "exit":
            break
        save_msg("user", q)
        messages = load_history()
        data = await ask_ollama(messages)
        if "error" in data:
            print("ollama error:", data["error"])
            continue
        msg = data.get("message", {})
        tool_calls = msg.get("tool_calls")
        if tool_calls:
            for tc in tool_calls:
                name = tc["function"]["name"]
                args = tc["function"]["arguments"]
                if isinstance(args, str):
                    args = json.loads(args)
                result = await call_mcp(name, args)
                save_msg("tool", result)
                messages.append({"role": "tool", "content": result})
            data2 = await ask_ollama(messages)
            final = data2.get("message", {}).get("content", "")
            save_msg("assistant", final)
            print(final)
        else:
            final = msg.get("content", "")
            save_msg("assistant", final)
            print(final)


if __name__ == "__main__":
    asyncio.run(main())
```

## Function explanations

### server.py

1. `get_employee_api(eid)`
   - Darija: هذا endpoint REST يأخذ id الموظف ويبحث في fake data. إذا ما لقاه يعيد error، وإذا لقاه يعيد معلوماته.
   - Input: `eid` (int)
   - Output: dict
   - Example: `GET /employee/1` → `{"id":1,"name":"Ahmed","role":"Engineer","dept":"IT"}`

2. `get_policy_api(name)`
   - Darija: يأخذ اسم السياسة ويبحث في fake data. إذا ما لقاه يعيد error.
   - Input: `name` (str)
   - Output: dict
   - Example: `GET /policy/leave` → `{"name":"leave","text":"20 days annual leave."}`

3. `get_employee(id)` (MCP tool)
   - Darija: أداة MCP. تتحقق من input بـ Pydantic، ثم تطلب من REST API معلومات الموظف عن طريق httpx (connector).
   - Input: `id` (int)
   - Output: str (JSON)
   - Example: `get_employee(2)` → `'{"id":2,"name":"Fatima",...}'`

4. `get_policy(name)` (MCP tool)
   - Darija: أداة MCP. تتحقق من input بـ Pydantic، ثم تطلب من REST API معلومات السياسة.
   - Input: `name` (str)
   - Output: str (JSON)
   - Example: `get_policy("leave")` → `'{"name":"leave","text":"20 days annual leave."}'`

### agent.py

1. `init_db()`
   - Darija: ينشئ جدول messages في SQLite إذا ما كان موجود (memory).
   - Input: none
   - Output: none
   - Example: `init_db()` creates `memory.db`

2. `save_msg(role, content)`
   - Darija: يحفظ رسالة (user/assistant/tool) في SQLite.
   - Input: `role` (str), `content` (str)
   - Output: none
   - Example: `save_msg("user", "Who is employee 1?")`

3. `load_history()`
   - Darija: يقرأ كل الرسائل من SQLite ويعيدها list لـ Ollama (memory).
   - Input: none
   - Output: list of dict
   - Example: `[{"role":"user","content":"..."}]`

4. `call_mcp(tool_name, args)`
   - Darija: MCP Client. يشغل server.py في وضع mcp، يهيئ session، وينادي الأداة (MCP Client).
   - Input: `tool_name` (str), `args` (dict)
   - Output: str
   - Example: `await call_mcp("get_employee", {"id":1})`

5. `ask_ollama(messages)`
   - Darija: يرسل messages و tools إلى Ollama (function calling). يعيد JSON. يعالج أخطاء timeout (error handling).
   - Input: `messages` (list)
   - Output: dict
   - Example: `await ask_ollama([...])` → `{"message": {...}}`

6. `main()`
   - Darija: الحلقة الرئيسية: يقرأ سؤال المستخدم، يحفظه، يسأل Ollama، إذا اختار tool ينادي MCP، ثم يحفظ Answer (async Python).
   - Input: none (CLI)
   - Output: none (prints answer)
   - Example: run `python agent.py`

## Difference: REST API vs MCP vs Function Calling

- **REST API**: A way for programs to talk over HTTP using endpoints (GET/POST).
  Example: `GET /employee/1` returns employee data. The company API is a REST API.

- **MCP (Model Context Protocol)**: A standard protocol that lets an AI agent discover and call tools from an MCP server.
  Example: The MCP server exposes `get_employee` and `get_policy`; the MCP client calls them.

- **Function Calling**: An LLM capability where the model decides which function/tool to call and with what arguments, based on the user's question.
  Example: User asks "Who is employee 1?" → Ollama returns a tool call `get_employee(id=1)` → the app runs it → returns the result to the model → model answers.

In short: REST API exposes data, MCP exposes tools in a standard way, and Function Calling lets the AI choose the right tool.
