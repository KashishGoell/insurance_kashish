import uuid

from auth_service.passwords import hash_password, verify_password


def _email():
    return f"u{uuid.uuid4().hex[:8]}@example.com"


def test_password_hash_roundtrip():
    h = hash_password("s3cret-pass", iterations=1000)
    assert verify_password("s3cret-pass", h)
    assert not verify_password("wrong", h)
    assert not verify_password("x", "garbage")


def test_register_login_me(client):
    email = _email()
    r = client.post("/api/auth/register", json={"email": email, "name": "Ana", "password": "password123"})
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "client"

    r = client.post("/api/auth/login", json={"email": email.upper(), "password": "password123"})
    assert r.status_code == 200
    token = r.json()["access_token"]

    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.json()["email"] == email


def test_duplicate_and_bad_login(client):
    email = _email()
    body = {"email": email, "name": "Bo", "password": "password123"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    assert client.post("/api/auth/register", json=body).status_code == 409
    assert client.post("/api/auth/login", json={"email": email, "password": "nope-nope"}).status_code == 401


def test_users_list_requires_admin(client):
    r = client.post("/api/auth/register", json={"email": _email(), "name": "C", "password": "password123"})
    client_token = r.json()["access_token"]
    assert client.get("/api/auth/users", headers={"Authorization": f"Bearer {client_token}"}).status_code == 403

    r = client.post("/api/auth/login", json={"email": "admin@insure.local", "password": "Admin123!"})
    admin_token = r.json()["access_token"]
    r = client.get("/api/auth/users", headers={"Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 200 and any(u["role"] == "admin" for u in r.json())


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
