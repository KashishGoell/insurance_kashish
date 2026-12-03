import pytest

from agent_service.evals.fakes import fake_services
from agent_service.llm import MockLLM, ScriptedLLM, get_llm, response, text, tool_use
from agent_service.main import app
from insurance_common.security import create_token

CLIENT_H = {"Authorization": f"Bearer {create_token(7, 'cara@example.com', 'Cara', 'client')}"}
OTHER_H = {"Authorization": f"Bearer {create_token(8, 'otto@example.com', 'Otto', 'client')}"}
ADMIN_H = {"Authorization": f"Bearer {create_token(1, 'admin@insure.local', 'Ada', 'admin')}"}

CLAIM_INPUT = {"policy_id": 1, "incident_date": "2026-11-30", "claim_type": "collision",
               "description": "Rear-ended at a traffic light", "amount_claimed": 1200}


def use_llm(llm):
    app.dependency_overrides[get_llm] = lambda: llm
    return llm


@pytest.fixture()
def services():
    routes = {
        "CLAIMS": {("POST", "/api/claims"): lambda kw: {"id": 5, "claim_number": "CLM-5", "status": "submitted",
                                                        **kw["json"]}},
        "POLICY": {("GET", "/api/policies"): [{"id": 1, "policy_number": "POL-1", "status": "active"}],
                   ("GET", "/api/products"): []},
    }
    with fake_services(routes) as fakes:
        yield fakes


def test_chat_requires_auth(client):
    assert client.post("/api/agent/chat", json={"message": "hi"}).status_code == 401


def test_mock_mode_end_to_end(client, services):
    use_llm(MockLLM())
    r = client.post("/api/agent/chat", json={"message": "show my policies"}, headers=CLIENT_H)
    body = r.json()
    assert r.status_code == 200 and body["mode"] == "mock"
    assert body["tool_calls"][0]["name"] == "list_my_policies"
    assert "[mock mode]" in body["reply"] and "POL-1" in body["reply"]


def test_confirm_flow_and_note_on_next_turn(client, services):
    llm = use_llm(ScriptedLLM([
        response([tool_use("file_claim", CLAIM_INPUT)], "tool_use"),
        response([text("Please confirm the claim.")]),
        response([text("Your claim CLM-5 is filed.")]),
    ]))
    body = client.post("/api/agent/chat", json={"message": "file my claim"}, headers=CLIENT_H).json()
    assert body["reply"] == "Please confirm the claim."
    [action] = body["pending_actions"]
    assert action["status"] == "pending" and not services["CLAIMS"].calls

    assert client.post(f"/api/agent/actions/{action['id']}/confirm", headers=OTHER_H).status_code == 404
    r = client.post(f"/api/agent/actions/{action['id']}/confirm", headers=CLIENT_H)
    assert r.status_code == 200 and r.json()["status"] == "executed"
    method, path, token, _ = services["CLAIMS"].calls[0]
    assert (method, path) == ("POST", "/api/claims") and token == CLIENT_H["Authorization"].split()[1]
    assert client.post(f"/api/agent/actions/{action['id']}/confirm", headers=CLIENT_H).status_code == 409

    client.post("/api/agent/chat", json={"message": "thanks", "session_id": body["session_id"]}, headers=CLIENT_H)
    last_user = llm.calls[-1]["messages"][-1]["content"]
    assert last_user[0]["text"].startswith(f"[System note] Action {action['id']} (file_claim) was confirmed")
    assert last_user[-1]["text"] == "thanks"
    # history is append-only: the first turn is unchanged across calls
    assert llm.calls[-1]["messages"][0] == llm.calls[0]["messages"][0]

    transcript = client.get(f"/api/agent/sessions/{body['session_id']}", headers=CLIENT_H).json()["transcript"]
    assert [t["role"] for t in transcript] == ["user", "assistant", "user", "assistant"]
    assert transcript[0]["text"] == "file my claim"


def test_reject_flow(client, services):
    use_llm(ScriptedLLM([response([tool_use("file_claim", CLAIM_INPUT)], "tool_use"),
                         response([text("Confirm?")])]))
    body = client.post("/api/agent/chat", json={"message": "file"}, headers=CLIENT_H).json()
    action_id = body["pending_actions"][0]["id"]
    r = client.post(f"/api/agent/actions/{action_id}/reject", headers=CLIENT_H)
    assert r.json()["status"] == "rejected" and not services["CLAIMS"].calls


def test_session_ownership(client, services):
    use_llm(ScriptedLLM([response([text("Hi")])]))
    sid = client.post("/api/agent/chat", json={"message": "hello"}, headers=CLIENT_H).json()["session_id"]
    assert client.get(f"/api/agent/sessions/{sid}", headers=OTHER_H).status_code == 404
    r = client.post("/api/agent/chat", json={"message": "x", "session_id": sid}, headers=OTHER_H)
    assert r.status_code == 404
    assert any(s["id"] == sid for s in client.get("/api/agent/sessions", headers=CLIENT_H).json())
    assert all(s["id"] != sid for s in client.get("/api/agent/sessions", headers=OTHER_H).json())


def test_runs_audit_admin_only(client, services):
    use_llm(ScriptedLLM([response([tool_use("list_my_policies", {})], "tool_use"), response([text("1 policy")])]))
    client.post("/api/agent/chat", json={"message": "policies"}, headers=CLIENT_H)
    assert client.get("/api/agent/runs", headers=CLIENT_H).status_code == 403
    runs = client.get("/api/agent/runs", headers=ADMIN_H).json()
    assert runs[0]["stop_reason"] == "end_turn" and runs[0]["steps"] == 2
    assert runs[0]["tool_calls"][0]["tool_name"] == "list_my_policies"


def test_oversized_message_rejected(client):
    assert client.post("/api/agent/chat", json={"message": "x" * 4001}, headers=CLIENT_H).status_code == 422
