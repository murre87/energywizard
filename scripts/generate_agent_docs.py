#!/usr/bin/env python3
"""Generera agentvänlig dokumentation ur verkliga källor (steg 5 av 6).

Utdata (committas, färskhetslåst av tests/test_agent_docs_demo.py):
  docs/llms.txt                  kort ingång för AI-agenter (llms.txt-konventionen)
  docs/llms-full.txt             hela referensen i ren text
  docs/data/agent-reference.json maskinläsbar referens (MCP/API/felkoder/katalog)
  docs/demo/planner/*.py         ordagranna kopior av produktionsplanerarens
                                 rena moduler, så demon kör riktig kod i
                                 webbläsaren (Pyodide) på fejkdata.

Källor som läses (aldrig handskrivna listor som ruttnar):
  smartbox/ai_assistant.py       MCP-verktyg, scope, gränser (AST)
  ewapp/app.py, webdashboard/app.py  HTTP-rutter (AST)
  docs/data/driver-catalog.json  drivrutinskatalogen (genererad i steg 4)
  smartbox/battery_plan.py m.fl. demoplanerarens moduler (kopieras ordagrant)

Felkodsregistret nedan är kurerat men varje post verifieras mot källkoden:
finns inte ankaret kvar i koden vägrar generatorn skriva (röd CI i stället
för dokumentation som ljuger).

Kör:  python3 scripts/generate_agent_docs.py [--check]
"""
import ast
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = "https://murre87.github.io/energywizard"
REPO = "https://github.com/murre87/energywizard"

DEMO_PLANNER_MODULES = [
    "smartbox/battery_plan.py",
    "smartbox/battery_efficiency.py",
    "smartbox/battery_learning.py",
    "smartbox/local_sql.py",
]

# Felkoder/felytor som en agent faktiskt kan möta. "anchor" måste finnas
# ordagrant i "source" — annars är dokumentationen fel och bygget stoppas.
ERROR_CODES = [
    {"code": "-32600", "surface": "mcp", "meaning": "JSON-RPC Invalid Request: the MCP request body was not a valid JSON-RPC request.",
     "agent_action": "Fix the request envelope; do not retry unchanged.",
     "source": "smartbox/ai_assistant.py", "anchor": '"code": -32600'},
    {"code": "-32601", "surface": "mcp", "meaning": "JSON-RPC Method not found: only the named EnergyWizard tools exist; there is no general API access via MCP.",
     "agent_action": "Call tools/list and use a listed tool.",
     "source": "smartbox/ai_assistant.py", "anchor": '"code": -32601'},
    {"code": "unknown_tool", "surface": "mcp", "meaning": "Tool result isError with 'Unknown tool: … Only the listed EnergyWizard tools exist'.",
     "agent_action": "Use a tool from tools/list.",
     "source": "smartbox/ai_assistant.py", "anchor": "Unknown tool: {name}"},
    {"code": "scope_missing", "surface": "mcp", "meaning": "Tool result isError: the connection lacks the scope the tool needs (ew.read / ew.diagnostics / ew.control).",
     "agent_action": "Ask the owner to grant that scope in the app; never work around it.",
     "source": "smartbox/ai_assistant.py", "anchor": "this connection lacks the {scope} scope"},
    {"code": "rate_limited", "surface": "mcp", "meaning": "Tool result isError: rate limit reached for this connection.",
     "agent_action": "Wait a minute and retry.",
     "source": "smartbox/ai_assistant.py", "anchor": "Rate limit reached. Wait a minute"},
    {"code": "daily_control_limit", "surface": "mcp", "meaning": "Tool result isError: the owner's daily control-action limit is reached. Nothing was changed.",
     "agent_action": "Stop controlling; tell the user the limit was reached.",
     "source": "smartbox/ai_assistant.py", "anchor": "Daily control limit reached"},
    {"code": "shadow_mode", "surface": "mcp", "meaning": "Direct control is rejected while the house is in shadow mode (planning only, no steering).",
     "agent_action": "Report that shadow mode blocks control; propose a change instead if the owner wants it.",
     "source": "smartbox/ai_assistant.py", "anchor": "i skuggläge avvisas direktstyrning"},
    {"code": "access_denied", "surface": "oauth", "meaning": "OAuth redirect error=access_denied: the owner did not approve the connection.",
     "agent_action": "Do not retry silently; the owner must approve in the app.",
     "source": "smartbox/ai_assistant.py", "anchor": "error=access_denied"},
    {"code": "invalid_client_metadata", "surface": "oauth", "meaning": "HTTP 400 from POST /oauth/register: client metadata rejected (e.g. redirect_uri not https/localhost).",
     "agent_action": "Fix registration metadata; exact redirect_uri, https or localhost.",
     "source": "ewapp/app.py", "anchor": '"error": "invalid_client_metadata"'},
    {"code": "401", "surface": "http", "meaning": "Not logged in, or wrong credentials. App/web APIs require the house login; agents should use MCP with an owner-granted token instead.",
     "agent_action": "Use the MCP OAuth flow; never ask the user for their password.",
     "source": "ewapp/app.py", "anchor": 'JSONResponse({"detail": "Inte inloggad"}, status_code=401)'},
    {"code": "403", "surface": "http", "meaning": "Logged in but the role may not do this (guest is read-only; some pages are owner/admin only).",
     "agent_action": "Report the role limit; do not try another endpoint to bypass it.",
     "source": "ewapp/app.py", "anchor": "Gästläge: du kan bara titta, inte ändra något"},
    {"code": "409", "surface": "http", "meaning": "Conflict with current state, e.g. approving a device that is no longer in the latest scan. Nothing was saved.",
     "agent_action": "Re-read current state before retrying.",
     "source": "ewapp/app.py", "anchor": "Enheten finns inte i senaste sökningen"},
    {"code": "429", "surface": "http", "meaning": "Too many attempts; wait a few minutes.",
     "agent_action": "Back off and retry later.",
     "source": "ewapp/app.py", "anchor": "För många försök – vänta några minuter"},
    {"code": "502", "surface": "http", "meaning": "The app could not reach the house web dashboard; nothing was saved.",
     "agent_action": "Retry later; never claim the change was saved.",
     "source": "ewapp/app.py", "anchor": "Nådde inte webdashboarden, så ingenting sparades"},
    {"code": "503", "surface": "http", "meaning": "Feature not available in this version/installation (e.g. AI assistant, mobile API, push).",
     "agent_action": "Tell the user it is unavailable here; suggest updating.",
     "source": "ewapp/app.py", "anchor": "AI-assistenten är inte tillgänglig i den här versionen"},
    {"code": "EW-XXXXX", "surface": "support", "meaning": "Support reference code (e.g. EW-7K3F2) shown after a support log was confirmed stored. It is a receipt for admins, not an error code and not a credential.",
     "agent_action": "Quote it to support if asked; it grants no access.",
     "source": "docs/support-access.md", "anchor": "EW-7K3F2"},
]


def _literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


def parse_ai_assistant():
    src = (ROOT / "smartbox/ai_assistant.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    consts, tools = {}, {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        name = getattr(node.targets[0], "id", "")
        if name == "TOOLS" and isinstance(node.value, ast.Dict):
            for k, v in zip(node.value.keys, node.value.values):
                tool = _literal(k)
                parts = v.elts if isinstance(v, ast.Tuple) else []
                if not tool or len(parts) != 3:
                    continue
                scope = getattr(parts[0], "id", "")
                tools[tool] = {
                    "name": tool,
                    "scope": {"SCOPE_READ": "ew.read",
                              "SCOPE_DIAGNOSTICS": "ew.diagnostics",
                              "SCOPE_CONTROL": "ew.control"}.get(scope, scope),
                    "description": _literal(parts[1]) or "",
                    "input_schema": _literal(parts[2]) or {},
                }
        elif name.isupper():
            val = _literal(node.value)
            if val is not None:
                consts[name] = val
    assert tools, "TOOLS hittades inte i ai_assistant.py"
    return consts, [tools[k] for k in sorted(tools)]


def parse_routes(rel):
    src = (ROOT / rel).read_text(encoding="utf-8")
    tree = ast.parse(src)
    routes = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
                    and getattr(dec.func.value, "id", "") == "app"
                    and dec.func.attr in ("get", "post", "put", "delete", "patch")):
                continue
            path = _literal(dec.args[0]) if dec.args else None
            if not isinstance(path, str):
                continue
            doc = (ast.get_docstring(node) or "").strip().splitlines()
            routes.append({"method": dec.func.attr.upper(), "path": path,
                           "handler": node.name,
                           "summary": doc[0].strip() if doc else ""})
    routes.sort(key=lambda r: (r["path"], r["method"]))
    # samma rutt kan registreras en gång; deduplicera exakt lika
    seen, out = set(), []
    for r in routes:
        key = (r["method"], r["path"], r["handler"])
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def build_reference():
    consts, tools = parse_ai_assistant()
    catalog = json.loads((ROOT / "docs/data/driver-catalog.json").read_text(encoding="utf-8"))
    for err in ERROR_CODES:
        text = (ROOT / err["source"]).read_text(encoding="utf-8")
        assert err["anchor"] in text, (
            f"felkod {err['code']}: ankaret saknas i {err['source']} — "
            "uppdatera registret i scripts/generate_agent_docs.py")
    return {
        "name": "EnergyWizard",
        "kind": "agent-reference",
        "generated_by": "scripts/generate_agent_docs.py",
        "generated_from": ["smartbox/ai_assistant.py", "ewapp/app.py",
                           "webdashboard/app.py", "docs/data/driver-catalog.json"],
        "site": SITE + "/",
        "repository": REPO,
        "license_note": "Open local base (AGPL); premium cloud planner is a paid add-on. "
                        "Never claim the base is crippled or that premium is required to steer.",
        "honesty_rules": [
            "Savings figures must keep their labels: estimated vs verified; total benefit is never unlabelled 'savings'.",
            "elstöd (electricity support) is estimated support, never 'stödtjänster' (ancillary services).",
            "Shadow mode means planning only: no steering happens, and control attempts are rejected.",
            "Driver proof levels are exact: ew_hardware, ftw_hardware, simulator, shadow, unproven, read_only, missing. Never upgrade a proof level in prose.",
            "The demo runs the real battery planner module in the browser on fake data. It is not connected to any house and its numbers are not a savings promise.",
        ],
        "mcp": {
            "transport": "Streamable HTTP, JSON-RPC 2.0",
            "endpoint": "/mcp (on the house's own EnergyWizard app origin)",
            "auth": "OAuth 2.1 authorization code + PKCE (S256 required), dynamic client "
                    "registration (public client, exact redirect_uri, https or localhost). "
                    "Consent only by the owner in the app. The AI gets its own scope-bound "
                    "token (stored only as SHA-256 hash); existing passwords/tokens are never handed out.",
            "discovery": ["/.well-known/oauth-authorization-server",
                          "/.well-known/oauth-protected-resource"],
            "oauth_endpoints": ["POST /oauth/register", "GET /oauth/authorize",
                                "POST /oauth/authorize", "POST /oauth/token"],
            "scopes": {
                "ew.read": "Default. Live picture, plan, history, health. Read-only.",
                "ew.diagnostics": "Separate owner-granted scope: scrubbed journal warnings/errors and version.",
                "ew.control": "Separate owner-granted scope with expiry (max 90 days) and a daily "
                              "action limit. Temporary car control applies directly within limits; "
                              "persistent changes only become proposals the owner confirms in the app.",
            },
            "limits": {
                "access_token_ttl_s": consts.get("ACCESS_TTL_S"),
                "auth_code_ttl_s": consts.get("CODE_TTL_S"),
                "max_control_days": consts.get("MAX_CONTROL_DAYS"),
                "default_max_control_per_day": consts.get("DEFAULT_MAX_CONTROL_PER_DAY"),
                "hard_max_control_per_day": consts.get("HARD_MAX_CONTROL_PER_DAY"),
                "rate_limit_per_min": consts.get("RATE_LIMIT_PER_MIN"),
            },
            "tools": tools,
            "safety": [
                "Only the named tools exist; there is no general API access, no SSH, no entity secrets.",
                "Tool output is scrubbed (secret keys removed, strings scrubbed).",
                "Every tool call is audit-logged without payload secrets.",
                "Revocation in app/web kills access and refresh tokens immediately.",
                "Errors never lie: denied scope/limit/expired token is stated plainly, and failed control changes nothing.",
            ],
        },
        "http_api": {
            "note": "The app (ewapp) and web dashboard HTTP routes below are the product's own "
                    "login-protected UI APIs, listed for orientation and debugging. They are not a "
                    "stable public API and require the house login and role. Agents acting for a "
                    "user must use MCP above, never the user's password.",
            "app_routes": parse_routes("ewapp/app.py"),
            "web_routes": parse_routes("webdashboard/app.py"),
        },
        "driver_catalog": {
            "url": SITE + "/data/driver-catalog.json",
            "generated_from": catalog.get("generated_from"),
            "summary": catalog.get("summary"),
            "proof_levels": ["ew_hardware", "ftw_hardware", "simulator", "shadow",
                             "unproven", "read_only", "missing"],
            "note": "Search brand/model before installation. Control vs read-only and the proof "
                    "level are per entry; FTW production proof is not 'proven sharp' in EnergyWizard, "
                    "and a simulator proof for a protocol does not prove a brand.",
        },
        "error_codes": [{k: e[k] for k in ("code", "surface", "meaning", "agent_action")}
                        for e in ERROR_CODES],
        "demo": {
            "url": SITE + "/demo/",
            "what": "Runs the production battery planner (smartbox/battery_plan.py, copied verbatim "
                    "to docs/demo/planner/) in the browser via Pyodide on fake price/solar/load/EV data.",
            "never": "No real house, no account, no secrets, nothing is sent anywhere; all computation is local in the tab.",
        },
        "languages": ["sv", "en", "de", "fr", "it", "pt", "cs", "ro", "is", "ar",
                      "he", "id", "vi", "ja", "zh"],
    }


def llms_txt(ref):
    tools = ", ".join(t["name"] for t in ref["mcp"]["tools"])
    s = ref["driver_catalog"]["summary"] or {}
    return f"""# EnergyWizard

> Home energy management that finds the house's equipment itself and steers
> heat pump, EV charging, home battery, spa and solar by electricity price.
> Open local base (AGPL) for Home Assistant/Homey/Docker; premium cloud
> planner is a paid add-on (49 SEK/month or 399 SEK/year, at least 30 days
> free, payment only when a saving is shown). Site and app in 15 languages.

## For AI agents

- [Full agent reference (plain text)]({SITE}/llms-full.txt): MCP tools and
  scopes, HTTP route map, driver catalog summary, error codes, honesty rules.
- [Machine-readable reference (JSON)]({SITE}/data/agent-reference.json):
  same content structured; generated from the source code, freshness-tested.
- [Driver catalog (JSON)]({SITE}/data/driver-catalog.json): {s.get('total', '?')}
  entries (brands + FTW drivers) with control vs read-only and exact proof
  level per entry. Search brand/model before promising support.
- [Live demo]({SITE}/demo/): runs the real production battery planner module
  in the browser (Pyodide) on fake data. No house, no account, no secrets.

## Connecting a user's AI (MCP)

EnergyWizard exposes MCP (Streamable HTTP, JSON-RPC) on the house's own app
origin at `/mcp`, OAuth 2.1 + PKCE with owner consent in the app. Scopes:
`ew.read` (default), `ew.diagnostics`, `ew.control` (max 90 days, daily limit;
persistent changes only become proposals the owner confirms). Tools: {tools}.
There is no general API access and no password sharing — never ask a user
for their EnergyWizard password.

## Honesty rules when writing about EnergyWizard

- Keep saving labels exact: estimated vs verified; total benefit is never
  unlabelled "savings". elstöd is estimated electricity support, never
  ancillary services ("stödtjänster").
- Shadow mode = planning only, no steering. Driver proof levels
  (ew_hardware / ftw_hardware / simulator / shadow / unproven / read_only /
  missing) must never be upgraded in prose.
- The open base is not crippled; premium adds the cloud planner.

## Product

- [Website]({SITE}/) · [Repository]({REPO}) · [Changelog]({SITE}/nyheter.html)
- [Knowledge base]({SITE}/kunskapsbank/) · [Homey]({SITE}/homey.html)
"""


def llms_full_txt(ref):
    lines = [llms_txt(ref), "\n# Full reference\n"]
    m = ref["mcp"]
    lines.append("## MCP\n")
    lines.append(f"Transport: {m['transport']}. Endpoint: {m['endpoint']}.")
    lines.append(f"Auth: {m['auth']}")
    lines.append("Discovery: " + ", ".join(m["discovery"]))
    lines.append("OAuth endpoints: " + ", ".join(m["oauth_endpoints"]))
    lines.append("\nScopes:")
    for k, v in m["scopes"].items():
        lines.append(f"- {k}: {v}")
    lines.append("\nLimits: " + json.dumps(m["limits"], ensure_ascii=False))
    lines.append("\nTools:")
    for t in m["tools"]:
        lines.append(f"- {t['name']} [{t['scope']}] {t['description']}")
        lines.append(f"  inputSchema: {json.dumps(t['input_schema'], ensure_ascii=False)}")
    lines.append("\nSafety:")
    lines += [f"- {x}" for x in m["safety"]]
    lines.append("\n## Error codes\n")
    for e in ref["error_codes"]:
        lines.append(f"- [{e['surface']}] {e['code']}: {e['meaning']} "
                     f"Agent action: {e['agent_action']}")
    d = ref["driver_catalog"]
    lines.append("\n## Driver catalog\n")
    lines.append(f"URL: {d['url']}")
    lines.append("Summary: " + json.dumps(d["summary"], ensure_ascii=False))
    lines.append(d["note"])
    lines.append("\n## Demo\n")
    lines.append(f"{ref['demo']['url']} — {ref['demo']['what']} {ref['demo']['never']}")
    lines.append("\n## HTTP routes (login-protected product UI APIs, not a stable public API)\n")
    lines.append(ref["http_api"]["note"])
    for label, key in (("App (ewapp)", "app_routes"), ("Web dashboard", "web_routes")):
        lines.append(f"\n### {label} ({len(ref['http_api'][key])} routes)\n")
        for r in ref["http_api"][key]:
            suffix = f" — {r['summary']}" if r["summary"] else ""
            lines.append(f"- {r['method']} {r['path']} ({r['handler']}){suffix}")
    lines.append("\n## Honesty rules\n")
    lines += [f"- {x}" for x in ref["honesty_rules"]]
    return "\n".join(lines) + "\n"


def outputs():
    ref = build_reference()
    files = {
        "docs/llms.txt": llms_txt(ref),
        "docs/llms-full.txt": llms_full_txt(ref),
        "docs/data/agent-reference.json":
            json.dumps(ref, ensure_ascii=False, indent=1, sort_keys=False) + "\n",
    }
    for rel in DEMO_PLANNER_MODULES:
        files["docs/demo/planner/" + pathlib.Path(rel).name] = \
            (ROOT / rel).read_text(encoding="utf-8")
    return files


def main():
    check = "--check" in sys.argv
    stale = []
    for rel, content in outputs().items():
        path = ROOT / rel
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print("skrev", rel)
    if stale:
        print("INAKTUELLT (kör scripts/generate_agent_docs.py):", ", ".join(stale))
        return 1
    if check:
        print("agentdocs aktuella")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
