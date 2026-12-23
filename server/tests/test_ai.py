import copy

import pytest
from test_api_faza1 import make_shoot, new_client, soon  # noqa: F401,I001  (env-i əvvəl qurur)
from test_auth import admin_token, api, bearer  # noqa: F401,I001

import ai  # noqa: E402
import settings  # noqa: E402


class FakeGemini:
    """httpx.post əvəzi: növbədəki cavabları qaytarır, göndərilən body-ləri saxlayır."""

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []

    def __call__(self, url, json=None, timeout=None, headers=None):
        self.sent.append(copy.deepcopy(json))
        parts = self.replies.pop(0)
        return type("R", (), {"status_code": 200, "json": lambda _s: {
            "candidates": [{"content": {"role": "model", "parts": parts}}],
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20}}})()


def call(name, **args):
    return [{"functionCall": {"name": name, "args": args}}]


@pytest.fixture()
def gemini(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
    ai._minute.clear()

    def use(*replies):
        fake = FakeGemini(*replies)
        monkeypatch.setattr(ai.httpx, "post", fake)
        return fake
    return use


def test_client_ai_disabled_without_key(api, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    adm = admin_token(api)
    _, tok = new_client(api, adm, "Aysel Məmmədova")
    assert api.get("/api/me/ai", headers=bearer(tok)).json()["enabled"] is False
    r = api.post("/api/me/ai", json={"text": "Salam"}, headers=bearer(tok))
    assert r.status_code == 503 and r.json()["detail"] == "AI hələ qoşulmayıb"


def test_client_ai_reply_history_whatsapp_and_context(api, gemini):
    adm = admin_token(api)
    cid, tok = new_client(api, adm, "Aysel Məmmədova")
    make_shoot(api, adm, cid)
    fake = gemini([{"text": "Bu barədə studiyaya yazın. [WHATSAPP]"}], [{"text": "Bəli."}])
    r = api.post("/api/me/ai", json={"text": "Behi necə ödəyim?"}, headers=bearer(tok)).json()
    assert r == {"text": "Bu barədə studiyaya yazın.", "whatsapp": True, "remaining": 29}
    system = fake.sent[0]["systemInstruction"]["parts"][0]["text"]
    assert "Aysel" in system and "Beh gözlənilir" in system and "tools" not in fake.sent[0]
    api.post("/api/me/ai", json={"text": "Sağ olun"}, headers=bearer(tok))
    assert [c["role"] for c in fake.sent[1]["contents"]] == ["user", "model", "user"]
    h = api.get("/api/me/ai", headers=bearer(tok)).json()
    assert [m["text"] for m in h["messages"]] == ["Behi necə ödəyim?", "Bu barədə studiyaya yazın.", "Sağ olun", "Bəli."]
    assert h["remaining"] == 28


def test_client_ai_minute_limit(api, gemini):
    adm = admin_token(api)
    _, tok = new_client(api, adm, "Aysel Məmmədova")
    gemini(*[[{"text": "ok"}]] * 7)
    codes = [api.post("/api/me/ai", json={"text": "?"}, headers=bearer(tok)).status_code for _ in range(7)]
    assert codes == [200] * 6 + [429]


def test_assistant_new_client_and_shoot_proposals(api, gemini):
    adm = admin_token(api)
    day = soon(days=3)[:10]
    fake = gemini(
        call("find_clients", query="Nigar"),
        call("propose_create_client", full_name="Nigar Əliyeva", phone="050 111 22 33")
        + call("propose_create_shoot", new_client_index=0, date=day, start="10:00", end="11:30", kind="reels_pack",
               discount_azn=50),
        [{"text": "Nigar üçün yeni müştəri və Reels paketi təklif edirəm."}])
    r = api.post("/api/admin/assistant", json={"text": "Nigar Əliyeva yeni müştəridir, reels paketi"},
                 headers=bearer(adm))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["reply"].startswith("Nigar") and out["remaining"] == 199
    c, s = out["proposals"]
    assert (c["action"], c["method"], c["path"]) == ("create_client", "POST", "/admin/clients")
    assert s["body"]["client_id"] == {"$ref": 0} and s["body"]["duration_min"] == 90
    assert s["body"]["discount"] == 5000 and "100,00 AZN" in s["summary"] or "100 AZN" in s["summary"]
    # funksiya cavabları Gemini-yə qayıdır, model məzmunu olduğu kimi geri göndərilir
    last = fake.sent[2]["contents"]
    assert last[-2]["parts"][0]["functionCall"]["name"] == "propose_create_client"
    assert last[-1]["parts"][1]["functionResponse"]["response"]["proposal_index"] == 1
    # heç nə yazılmayıb
    assert api.get("/api/admin/clients", headers=bearer(adm)).json() == [] or \
        all(x["full_name"] != "Nigar Əliyeva" for x in api.get("/api/admin/clients", headers=bearer(adm)).json())


def test_assistant_proposal_bodies_are_accepted_by_routes(api, gemini):
    adm = admin_token(api)
    cid, _ = new_client(api, adm, "Aysel Məmmədova")
    s = make_shoot(api, adm, cid)
    day = s["starts_at"][:10]
    gemini(call("list_shoots", date=day),
           call("propose_shoot_action", shoot_id=s["id"], action="deposit")
           + call("propose_update_client", client_id=cid, phone="050 999 88 77")
           + call("propose_create_shoot", client_id=cid, date=day, start="18:00", duration_min=60,
                  kind="studio_rent", discount_percent=10),
           [{"text": "Hazırdır."}])
    out = api.post("/api/admin/assistant", json={"text": "Ayselin behini yaz"}, headers=bearer(adm)).json()
    dep, upd, rent = out["proposals"]
    assert dep["body"] == {"amount": 12000}
    assert rent["body"]["discount"] == 500 and rent["body"]["cameras"] == 0
    for p in (dep, upd, rent):
        r = api.request(p["method"], "/api" + p["path"], json=p["body"], headers=bearer(adm))
        assert r.status_code == 200, (p["action"], r.text)


def test_assistant_audio_and_bad_tool(api, gemini):
    adm = admin_token(api)
    fake = gemini(call("drop_tables"), call("find_clients", query="Zz"), [{"text": "Eşitdim: test"}])
    r = api.post("/api/admin/assistant", json={"audio": "AAAA", "mime": "audio/webm;codecs=opus"},
                 headers=bearer(adm)).json()
    assert r["reply"] == "Eşitdim: test" and r["proposals"] == []
    user = fake.sent[0]["contents"][-1]["parts"]
    assert user == [{"inlineData": {"mimeType": "audio/webm", "data": "AAAA"}}]
    assert fake.sent[1]["contents"][-1]["parts"][0]["functionResponse"]["response"] == {"error": "Belə alət yoxdur"}
    bad = api.post("/api/admin/assistant", json={"audio": "AAAA", "mime": "video/mp4"}, headers=bearer(adm))
    assert bad.status_code == 422
    assert api.post("/api/admin/assistant", json={"text": " "}, headers=bearer(adm)).status_code == 422


def test_assistant_edit_shoot_keeps_unchanged_fields(api, gemini):
    adm = admin_token(api)
    cid, _ = new_client(api, adm, "Zərifə Abbasova")
    s = make_shoot(api, adm, cid)
    gemini(call("propose_edit_shoot", shoot_id=s["id"], duration_min=180, cameras=3),
           [{"text": "Hazırdır."}])
    out = api.post("/api/admin/assistant", json={"text": "Zərifənin çəkilişini 3 saat, 3 kamera et"},
                   headers=bearer(adm)).json()
    (p,) = out["proposals"]
    assert p["method"] == "PATCH" and p["path"] == f"/admin/shoots/{s['id']}"
    assert p["body"]["duration_min"] == 180 and p["body"]["cameras"] == 3
    assert p["body"]["kind"] == s["kind"] and p["body"]["editing"] == s["editing"]
    assert "3 saat" in p["summary"] and "3 kamera" in p["summary"]
    r = api.request(p["method"], "/api" + p["path"], json=p["body"], headers=bearer(adm))
    assert r.status_code == 200, r.text
    assert r.json()["total"] > s["total"]


def test_assistant_extras_on_create_and_edit(api, gemini):
    adm = admin_token(api)
    cid, _ = new_client(api, adm, "Zərifə Abbasova")
    s = make_shoot(api, adm, cid)
    day = s["starts_at"][:10]
    gemini(call("propose_edit_shoot", shoot_id=s["id"], add_extras=[{"name": "Mikrofon icarəsi", "amount_azn": 20}])
           + call("propose_create_shoot", client_id=cid, date=day, start="18:00", duration_min=60,
                  extras=[{"name": "İşıq", "amount_azn": 15.5}]),
           [{"text": "Hazırdır."}])
    edit, new = api.post("/api/admin/assistant", json={"text": "mikrofon əlavə et"}, headers=bearer(adm)).json()["proposals"]
    assert edit["body"]["extras"] == [{"name": "Mikrofon icarəsi", "amount": 2000}]
    assert "Mikrofon icarəsi 20 AZN" in edit["summary"] and new["body"]["extras"][0]["amount"] == 1550
    for p in (edit, new):
        r = api.request(p["method"], "/api" + p["path"], json=p["body"], headers=bearer(adm))
        assert r.status_code == 200, r.text
    assert r.json()["total"] == 7000 + 1550


def test_402_alerts_owner_once(monkeypatch):
    import alerts
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    sent = []
    monkeypatch.setattr(alerts, "notify", lambda key, text, topic="server": sent.append((key, topic, text)) or True)
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: type("R", (), {"status_code": 402})())
    with pytest.raises(ai.AiError) as e:
        ai.generate("s", [{"role": "user", "parts": [{"text": "salam"}]}])
    assert "balans" not in str(e.value)  # müştəri app-ında daxili səbəb görünmür
    assert sent and sent[0][0] == "gemini-balance" and sent[0][1] == "action" and "balansı bitib" in sent[0][2]


def _r(code, body=None):
    return type("R", (), {"status_code": code, "json": lambda _s: body or {}})()


@pytest.fixture()
def fallback(monkeypatch):
    """Gemini 402 qaytarır, OpenAI saxta cavab verir (heç bir real sorğu getmir)."""
    import alerts
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "test")
    calls, sent = [], []
    monkeypatch.setattr(alerts, "notify", lambda key, text, topic="server": sent.append((key, text)) or True)

    def post(url, json=None, timeout=None, headers=None):
        calls.append((url, json))
        if url.startswith(ai.OPENAI_API):
            return _r(200, {"choices": [{"message": {"content": '{"reply": "Salam"}'}}],
                            "usage": {"prompt_tokens": 50, "completion_tokens": 7}})
        return _r(402)
    monkeypatch.setattr(ai.httpx, "post", post)
    return calls, sent


def test_402_falls_back_to_openai(fallback):
    calls, sent = fallback
    out = ai.generate("sistem", [{"role": "user", "parts": [{"text": "salam"}]},
                                 {"role": "model", "parts": [{"text": "buyurun"}]},
                                 {"role": "user", "parts": [{"text": "qiymət?"}]}], json_mode=True)
    assert ai.text_of(out["content"]) == '{"reply": "Salam"}' and out["usage"] == (50, 7)
    body = calls[-1][1]
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "user"]
    assert body["response_format"] == {"type": "json_object"} and body["model"] == settings.OPENAI_FALLBACK_MODEL
    assert sent[0][0] == "gemini-balance" and "ehtiyat" in sent[0][1]


def test_no_fallback_for_tools_audio_or_without_key(fallback, monkeypatch):
    calls, _ = fallback
    with pytest.raises(ai.AiError):  # admin köməkçisi (alətlər)
        ai.generate("s", [{"role": "user", "parts": [{"text": "x"}]}], tools=[{"name": "t"}])
    with pytest.raises(ai.AiError):  # səsli mesaj
        ai.generate("s", [{"role": "user", "parts": [{"inlineData": {"mimeType": "audio/ogg", "data": "AA"}}]}])
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    with pytest.raises(ai.AiError):
        ai.generate("s", [{"role": "user", "parts": [{"text": "x"}]}])
    assert not any(u.startswith(ai.OPENAI_API) for u, _ in calls)


def test_503_falls_back_to_second_gemini_model(monkeypatch):
    """Əsas model yüklənəndə (503) sorğu ehtiyat Gemini modelinə gedir, alətli sorğular da."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "main-model")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", "spare-model")
    urls = []

    def fake(url, **k):
        urls.append(url)
        if "main-model" in url:
            return type("R", (), {"status_code": 503})()
        return type("R", (), {"status_code": 200, "json": lambda self: {
            "candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}]}})()

    monkeypatch.setattr(ai.httpx, "post", fake)
    out = ai.generate("sys", [{"role": "user", "parts": [{"text": "salam"}]}], tools=[{"name": "x"}])
    assert ai.text_of(out["content"]) == "ok"
    assert ["main-model" in u for u in urls] == [True, False]


def test_primary_timeout_is_short_and_falls_back(monkeypatch):
    """Əsas model susanda 20 san gözlənilir, sonra ehtiyat Gemini modeli 60 san ilə cavab verir."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "main-model")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", "spare-model")
    calls = []

    def fake(url, timeout=None, **k):
        calls.append(("main-model" in url, timeout))
        if "main-model" in url:
            raise ai.httpx.ReadTimeout("susdu")
        return type("R", (), {"status_code": 200, "json": lambda self: {
            "candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}]}})()

    monkeypatch.setattr(ai.httpx, "post", fake)
    out = ai.generate("sys", [{"role": "user", "parts": [{"text": "salam"}]}])
    assert ai.text_of(out["content"]) == "ok"
    assert calls == [(True, ai.PRIMARY_TIMEOUT), (False, 60)] and ai.PRIMARY_TIMEOUT == 20


# --- Claude əsas model ---

@pytest.fixture()
def claude(monkeypatch):
    """Claude açarı var; `queue`-dəki cavablar növbə ilə qayıdır, digər ünvanlar (Gemini) 200 «gemini» yazır."""
    import alerts
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(ai.time, "sleep", lambda s: None)
    calls, sent, queue = [], [], []
    monkeypatch.setattr(alerts, "notify", lambda key, text, topic="server": sent.append((key, text)) or True)

    def post(url, json=None, timeout=None, headers=None):
        calls.append((url, json))
        if url == ai.CLAUDE_API:
            r = queue.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        return _r(200, {"candidates": [{"content": {"role": "model", "parts": [{"text": "gemini"}]}}]})
    monkeypatch.setattr(ai.httpx, "post", post)
    return calls, sent, queue


def _claude_ok(text, stop="end_turn"):
    return _r(200, {"model": "claude-x", "stop_reason": stop, "content": [{"type": "thinking", "thinking": ""},
                                                                         {"type": "text", "text": text}],
                    "usage": {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 100,
                              "output_tokens": 7}})


ASK = [{"role": "user", "parts": [{"text": "salam"}]}, {"role": "model", "parts": [{"text": "buyurun"}]},
       {"role": "user", "parts": [{"text": "qiymət?"}]}]


def test_claude_answers_first_with_cached_prefix(claude):
    calls, _, queue = claude
    queue.append(_claude_ok('```json\n{"reply": "Salam"}\n```'))
    out = ai.generate("qaydalar\n" + ai.CACHE_SPLIT + "sabah 12:00", ASK, json_mode=True)
    assert ai.text_of(out["content"]) == '{"reply": "Salam"}' and out["usage"] == (115, 7) and out["model"] == "claude-x"
    (url, body), = calls  # Gemini-yə sorğu getmir
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["system"][0]["text"] == "qaydalar\n" + ai.CACHE_SPLIT and "cache_control" in body["system"][0]
    assert body["system"][1] == {"type": "text", "text": "sabah 12:00"} and body["model"] == settings.CLAUDE_MODEL


def test_bot_prompt_cached_part_is_same_for_everyone():
    """Keş işləsin: dəyişən hissələr (saatlar, müştəri, vaxt) CACHE_SPLIT-dən sonradır."""
    from crm import bot_prompt
    kw = dict(prices="P", faqs="F")
    a = bot_prompt.render(free_slots="s1", now="n1", first_message="bəli", lead="l1", customer="c1", **kw)
    b = bot_prompt.render(free_slots="s2", now="n2", first_message="xeyr", lead="l2", customer="c2", **kw)
    assert a != b and a.count(ai.CACHE_SPLIT) == 1 and a.split(ai.CACHE_SPLIT)[0] == b.split(ai.CACHE_SPLIT)[0]


@pytest.mark.parametrize("first", [_r(529), ai.httpx.ConnectError("qırıldı")])
def test_claude_temporary_error_is_retried_once(claude, first):
    calls, sent, queue = claude
    queue += [first, _claude_ok("Salam")]
    assert ai.text_of(ai.generate("s", ASK)["content"]) == "Salam"
    assert len(calls) == 2 and not sent


@pytest.mark.parametrize("bad, alert", [
    ([_r(400, {"error": {"message": "Your credit balance is too low"}})], True),
    ([_r(401, {"error": {"message": "invalid x-api-key"}})], True),
    ([_r(400, {"error": {"message": "başqa xəta"}})], False),
    ([_r(529), _r(529)], False),
    ([ai.httpx.ConnectError("qırıldı"), ai.httpx.ReadTimeout("gec")], False),
    ([_claude_ok("yarımçıq", stop="refusal")], False),
])
def test_claude_failure_goes_to_gemini(claude, bad, alert):
    calls, sent, queue = claude
    queue += bad
    assert ai.text_of(ai.generate("s", ASK)["content"]) == "gemini"
    assert [k for k, _ in sent] == (["claude-balance"] if alert else []) and "test" not in str(sent)


def test_tools_and_audio_skip_claude(claude):
    calls, _, _ = claude
    ai.generate("s", ASK, tools=[{"name": "t"}])
    ai.generate("s", [{"role": "user", "parts": [{"inlineData": {"mimeType": "audio/ogg", "data": "AA"}}]}])
    assert len(calls) == 2 and not any(u == ai.CLAUDE_API for u, _ in calls)
