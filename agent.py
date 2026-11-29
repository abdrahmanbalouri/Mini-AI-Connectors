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
