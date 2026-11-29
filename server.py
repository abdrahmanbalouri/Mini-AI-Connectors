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
