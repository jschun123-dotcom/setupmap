"""MCP 의 JSON-RPC 부분. 두 서버가 함께 쓴다: mcp_server(HTTP, 통째로 맡기기), tools_server(이 PC 의 표준 입출력, 도구 열)."""

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")  # PlayMCP 지원 범위 2025-03-26~2025-11-25


def handle(msg, tools, call, name, version, instructions):
    """요청 하나 → 응답 dict, 알림이면 None. call(툴 이름, 인자) → (글, 오류인가) 또는 (글, 오류인가, 칸).

    칸(사전)이 있으면 structuredContent 로 함께 준다. 이것이 있으면 글을 버리는 AI 도구가 있어 칸 쪽에도 글 전체를 text 로 넣는다."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return error(msg.get("id") if isinstance(msg, dict) else None, -32600, "잘못된 JSON-RPC 요청")
    if "id" not in msg:
        return None
    mid, method, params = msg["id"], msg["method"], msg.get("params") or {}
    if not isinstance(params, dict):
        return error(mid, -32602, "params는 객체여야 함")
    if method == "initialize":
        want = params.get("protocolVersion")
        return ok(mid, {"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0],
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": name, "title": "안개지도", "version": version}, "instructions": instructions})
    if method == "ping":
        return ok(mid, {})
    if method == "tools/list":
        return ok(mid, {"tools": tools})
    if method == "tools/call":
        tool, args = params.get("name"), params.get("arguments") or {}
        if not isinstance(tool, str):          # 배열·객체 이름은 집합 조회에서 TypeError(연결 끊김)
            return error(mid, -32602, "툴 이름(name)은 글자여야 함")
        if tool not in {t["name"] for t in tools}:
            return error(mid, -32602, f"없는 툴: {tool}")
        if not isinstance(args, dict):
            return error(mid, -32602, "arguments는 객체여야 함")
        text, is_error, *fields = call(tool, args)
        return ok(mid, {"content": [{"type": "text", "text": text}], "isError": is_error,
                        **({"structuredContent": {"text": text, **fields[0]}} if fields and fields[0] else {})})
    return error(mid, -32601, f"없는 메서드: {method}")


def ok(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def error(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}
