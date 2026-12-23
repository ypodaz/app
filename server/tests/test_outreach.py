from test_social_inbox import dm, echo, items, net, post_ig  # noqa: F401,I001
from test_auth import admin_token, api, bearer  # noqa: F401,I001  (env-i əvvəl qurur)
from crm_helpers import crm_env, jreply, mk_conv  # noqa: F401,I001

import json  # noqa: E402
from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402

import money  # noqa: E402
from crm import bot, conf, outreach, turns  # noqa: E402
from db import SessionLocal, now  # noqa: E402
from models import WaConversation, WaMessage  # noqa: E402

CAMP = "Salam, Aysel xanım! Necəsiniz?\nDekabrın 29-dək 5 hazır Reels 150 yox, 100 ₼-dır.\nYeni həftədə çəkiliş gününü təyin edək?"


@pytest.fixture()
def old_customer(api, crm_env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(turns, "is_night", lambda t: False)
    monkeypatch.setattr(money, "CAMPAIGN_END", date(2099, 1, 1))  # real tarixdən asılı olmasın
    with SessionLocal() as db:
        conf.put(db, "bot_mode", "new_auto")
        conf.put(db, outreach.LIST_KEY, json.dumps([{"text": "Başqa mətn, başqa müştəri üçün yazılıb, uyğun gəlməməlidir"},
                                                     {"text": CAMP, "offer": "5 Reels 100 ₼", "note": "təhvili soruşma"}],
                                                    ensure_ascii=False))
        db.commit()
    return crm_env


def conv_after(text: str, *, sent_by="phone") -> int:
    """Köhnə müştəri: sahibkarın əl ilə yazdığı mesaj (owner rejimi), sonra müştərinin cavabı."""
    cid, conv_id = mk_conv(text="Salam, maraqlıdır", mode="owner")
    with SessionLocal() as db:
        conf.put(db, f"wa_new:{cid}", "0")
        db.add(WaMessage(conversation_id=conv_id, wamid="w-camp", direction="out", source=sent_by, text=text,
                         created_at=now() - timedelta(minutes=10)))
        db.commit()
    return conv_id


def test_find_ignores_spacing_and_punctuation(old_customer):
    with SessionLocal() as db:
        assert outreach.find(db, CAMP.replace("\n", " ").replace("!", "")) == 1
        assert outreach.find(db, "Salam") is None
        assert outreach.find(db, "Tamam başqa bir uzun mesaj, siyahıda yoxdur") is None


def test_campaign_reply_sent_by_bot_without_intro(old_customer):
    conv_id = conv_after(CAMP)
    old_customer.gemini(jreply("Əla, Aysel xanım. Hansı gün sizə rahatdır?"))
    assert bot.handle(conv_id) == "sent"
    assert len(old_customer.kapso()) == 1
    system = old_customer.gemini_calls[-1][0]
    assert "KAMPANİYA MESAJININ DAVAMI" in system and "təhvili soruşma" in system and "5 Reels 100 ₼" in system
    assert "sənin ilk mesajındır: xeyr" in system
    with SessionLocal() as db:
        assert db.get(WaConversation, conv_id).mode == "bot"
        assert outreach.active(db, "wa", conv_id)["offer"] == "5 Reels 100 ₼"


def test_next_turn_still_auto_until_owner_writes(old_customer):
    conv_id = conv_after(CAMP)
    old_customer.gemini(jreply("Əla. Hansı gün?"))
    assert bot.handle(conv_id) == "sent"
    with SessionLocal() as db:  # müştəri yenə yazır: bizim son mesaj artıq botundur, açar qalır
        db.add(WaMessage(conversation_id=conv_id, wamid="w-2", direction="in", source="customer", text="Cümə olar?",
                         created_at=now() + timedelta(seconds=1)))
        db.commit()
    old_customer.gemini(jreply("Cümə saat neçə rahatdır?"))
    assert bot.handle(conv_id) == "sent"
    assert "KAMPANİYA MESAJININ DAVAMI" in old_customer.gemini_calls[-1][0]
    with SessionLocal() as db:
        turns.owner_wrote(db, db.get(WaConversation, conv_id))
        db.commit()
        assert outreach.active(db, "wa", conv_id) is None
        assert not bot.auto_reply(db, db.get(WaConversation, conv_id))


def test_campaign_over_no_old_offer(old_customer, monkeypatch):
    """Kampaniya bitib: köhnə təklif təlimata düşmür, köhnə müştəriyə cavab sahibkarın təsdiqini gözləyir."""
    conv_id = conv_after(CAMP)
    with SessionLocal() as db:
        outreach.mark(db, "wa", conv_id, 1)  # söhbət kampaniya vaxtı tanınmışdı
        db.commit()
    monkeypatch.setattr(money, "CAMPAIGN_END", date(2000, 1, 1))
    old_customer.gemini(jreply("Bunu komandamız sizə dəqiqləşdirəcək."))
    assert bot.handle(conv_id) == "draft"
    assert old_customer.kapso() == []
    assert "KAMPANİYA MESAJININ DAVAMI" not in old_customer.gemini_calls[-1][0]
    with SessionLocal() as db:
        assert outreach.find(db, CAMP) is None and outreach.active(db, "wa", conv_id) is None


def test_unknown_text_keeps_old_rule_draft(old_customer):
    conv_id = conv_after("Salam, sabah görüşürük, unutmayın zəhmət olmasa")
    old_customer.gemini(jreply("Salam! Mən Y Pod-un virtual köməkçisiyəm."))
    assert bot.handle(conv_id) == "draft"
    assert old_customer.kapso() == []
    with SessionLocal() as db:
        assert db.get(WaConversation, conv_id).mode == "owner"


def test_instagram_campaign_reply_auto_without_intro(api, net, crm_env, monkeypatch, old_customer):  # noqa: F811
    from crm import instagram, social_inbox
    monkeypatch.setattr(social_inbox, "ECHO_WAIT", 0)
    with SessionLocal() as db:
        conf.put(db, "ig_dm_mode", "new_auto")
        conf.put(db, "ig_new:555", "0")  # köhnə yazışan
        db.commit()
    post_ig(api, echo("camp1"))  # kampaniya mesajı app-dan (sahibkar adından) getdi
    with SessionLocal() as db:
        assert social_inbox.ig_mode(db, "555") == "owner"
    monkeypatch.setattr(instagram, "thread_messages",
                        lambda igsid, limit=20: [("model", CAMP.replace("\n", " "), now() - timedelta(minutes=5))])
    crm_env.gemini(jreply("Əla, Aysel xanım. Hansı gün rahatdır?"))
    post_ig(api, dm(mid="m1", text="Maraqlıdır"))
    [it] = items()
    assert it.status == "sent"
    system = crm_env.gemini_calls[-1][0]
    assert "KAMPANİYA MESAJININ DAVAMI" in system and "sənin ilk mesajındır: xeyr" in system
    with SessionLocal() as db:
        assert social_inbox.ig_mode(db, "555") == "bot" and outreach.active(db, "ig", "555")
