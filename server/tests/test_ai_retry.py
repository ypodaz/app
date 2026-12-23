"""AI dayananda botun özü yenidən cəhd etməsi, təkrar tanışlıq və qapıda qalan müştəri (WhatsApp + Instagram)."""
from test_social_inbox import auto_mode, comment, dm, echo, items, net, post_ig  # noqa: F401,I001
from test_auth import api  # noqa: F401,I001
from crm_helpers import crm_env, jreply, mk_conv  # noqa: F401,I001

from datetime import timedelta  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import select  # noqa: E402

from ai import AiError  # noqa: E402
from crm import ai_retry, bot, conf, social_inbox, turns  # noqa: E402
from db import SessionLocal, now  # noqa: E402
from models import WaConversation, WaMessage  # noqa: E402


@pytest.fixture(autouse=True)
def no_echo_wait(monkeypatch):
    monkeypatch.setattr(social_inbox, "ECHO_WAIT", 0)


def wa_auto():
    with SessionLocal() as db:
        conf.put(db, "bot_mode", "auto")
        db.commit()


def run():
    with SessionLocal() as db:
        return ai_retry.run(db, now())


def pending(conv_id):
    with SessionLocal() as db:
        return bool(conf.get(db, bot.ai_retry_key(conv_id)))


def mode(conv_id):
    with SessionLocal() as db:
        return db.get(WaConversation, conv_id).mode


def say(conv_id, source, text="Salam, özüm yazıram"):
    with SessionLocal() as db:
        db.add(WaMessage(conversation_id=conv_id, direction="in" if source == "customer" else "out", source=source,
                         text=text, created_at=now() + timedelta(seconds=1)))
        db.commit()


def graph_sends(net):  # noqa: F811
    return [c for c in net.calls if c[1].endswith("/me/messages")]


# --- WhatsApp: yenidən cəhd ---

def test_wa_retries_until_ai_is_back(api, crm_env):
    wa_auto()
    _, conv_id = mk_conv(text="Qiymət nədir?")
    crm_env.gemini(AiError("402"), AiError("402"), jreply("1 saat 70 AZN."))
    assert bot.handle(conv_id) == "ai_error" and pending(conv_id)
    assert run() == 0 and pending(conv_id)
    assert len(crm_env.alerts) == 1  # hər cəhddə yox, bir dəfə xəbər
    assert run() == 1 and not pending(conv_id)
    (_, body), = crm_env.kapso()
    assert body["text"]["body"] == "1 saat 70 AZN."
    assert run() == 0 and len(crm_env.kapso()) == 1  # təkrar yazmır


def test_wa_no_retry_after_owner_answered(api, crm_env):
    wa_auto()
    _, conv_id = mk_conv()
    crm_env.gemini(AiError("402"))
    bot.handle(conv_id)
    say(conv_id, "phone")
    run()
    assert crm_env.kapso() == [] and not pending(conv_id) and len(crm_env.gemini_calls) == 1


def test_wa_new_message_answered_normally_clears_retry(api, crm_env):
    wa_auto()
    _, conv_id = mk_conv()
    crm_env.gemini(AiError("402"), jreply("Buyurun."))
    bot.handle(conv_id)
    say(conv_id, "customer", "Orada kimsə var?")
    assert bot.handle(conv_id) == "sent" and not pending(conv_id)


def test_wa_gives_up_and_hands_to_owner(api, crm_env):
    wa_auto()
    _, conv_id = mk_conv()
    crm_env.gemini(AiError("402"), AiError("402"))
    bot.handle(conv_id)
    with SessionLocal() as db:
        db.scalar(select(WaMessage)).created_at = now() - bot.AI_RETRY_FOR - timedelta(minutes=1)
        db.commit()
    run()
    assert not pending(conv_id) and mode(conv_id) == "wait"
    assert len(crm_env.alerts) == 2 and "söhbət sizə keçdi" in crm_env.alerts[-1][1]


def test_stops_after_two_fails_in_one_round(api, crm_env):
    ids = [mk_conv(phone=f"99450111223{i}")[1] for i in range(3)]
    crm_env.gemini(*[AiError("402")] * 5)
    for i in ids:
        bot.handle(i)
    assert run() == 0 and len(crm_env.gemini_calls) == 5 and all(pending(i) for i in ids)


# --- Instagram: yenidən cəhd ---

def test_ig_retries_until_ai_is_back(api, net, crm_env):  # noqa: F811
    auto_mode()
    crm_env.gemini(AiError("402"), AiError("402"), jreply("1 saat 70 AZN."))
    post_ig(api, dm())
    assert items()[0].status == "ignored" and not graph_sends(net)
    assert run() == 0 and len(crm_env.alerts) == 1 and "yenidən cəhd" in crm_env.alerts[0][1]
    assert run() == 1
    assert items()[0].status == "sent" and len(graph_sends(net)) == 1
    assert run() == 0


def test_ig_no_retry_after_owner_answered(api, net, crm_env):  # noqa: F811
    auto_mode()
    crm_env.gemini(AiError("402"))
    post_ig(api, dm())
    post_ig(api, echo("app1"))
    run()
    assert not graph_sends(net) and len(crm_env.gemini_calls) == 1
    run()
    assert len(crm_env.gemini_calls) == 1


def test_ig_only_last_message_is_retried(api, net, crm_env):  # noqa: F811
    auto_mode()
    crm_env.gemini(AiError("402"), AiError("402"), jreply("Buyurun."))
    post_ig(api, dm(mid="m1"))
    post_ig(api, dm(mid="m2", text="Orada kimsə var?"))
    run()
    assert len(graph_sends(net)) == 1 and [i.status for i in items()] == ["ignored", "sent"]


def test_ig_comment_not_retried(api, net, crm_env):  # noqa: F811
    crm_env.gemini(AiError("402"))
    post_ig(api, comment(text="Qiymət nədir?"))
    assert "özünüz baxın" in crm_env.alerts[0][1]
    run()
    assert len(crm_env.gemini_calls) == 1


# --- təkrar tanışlıq ---

def test_wa_no_intro_when_owner_already_wrote(api, crm_env):
    _, conv_id = mk_conv()
    say(conv_id, "phone")
    say(conv_id, "customer", "Yaxşı, bəs qiymət?")
    with SessionLocal() as db:  # hamısının vaxtı fərqli olsun
        db.scalars(select(WaMessage).order_by(WaMessage.id.desc())).first().created_at = now() + timedelta(seconds=5)
        db.commit()
    crm_env.gemini(jreply("1 saat 70 AZN."))
    bot.handle(conv_id)
    assert "Sənin ilk mesajın: xeyr" in crm_env.gemini_calls[0][0]


def test_wa_intro_on_really_first_message(api, crm_env):
    _, conv_id = mk_conv()
    crm_env.gemini(jreply())
    bot.handle(conv_id)
    assert "Sənin ilk mesajın: bəli" in crm_env.gemini_calls[0][0]


@pytest.mark.parametrize("owner,want", [(True, "xeyr"), (False, "bəli")])
def test_ig_intro_depends_on_owner(api, net, crm_env, owner, want):  # noqa: F811
    if owner:
        post_ig(api, echo("app1"))
    crm_env.gemini(jreply())
    post_ig(api, dm())
    assert f"Sənin ilk mesajın: {want}" in crm_env.gemini_calls[0][0]


# --- qapıda qalan müştəri ---

DOOR = dict(handoff=True, handoff_reason="qapida")


def test_wa_door_sent_at_once_even_if_owner_talks(api, crm_env, monkeypatch):
    monkeypatch.setattr(turns, "is_night", lambda t: False)
    wa_auto()
    _, conv_id = mk_conv(text="Biz gəldik, qapı bağlıdır", mode="owner")
    crm_env.gemini(jreply("Zəng edin: 055 530 35 32.", **DOOR))
    bot.handle(conv_id)
    assert len(crm_env.kapso()) == 1 and mode(conv_id) == "wait"
    (_, text), = crm_env.alerts
    assert text.startswith("🔴 TƏCİLİ: müştəri studiyanın qapısındadır") and "994501112233" in text.splitlines()[0]


def test_ig_door_sent_at_once_even_if_owner_talks(api, net, crm_env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(turns, "is_night", lambda t: False)
    auto_mode()
    post_ig(api, echo("app1"))
    crm_env.gemini(jreply("Zəng edin: 055 530 35 32.", **DOOR))
    post_ig(api, dm(text="Biz gəldik, qapı bağlıdır"))
    assert len(graph_sends(net)) == 1
    assert any(t.startswith("🔴 TƏCİLİ") and "qapı bağlıdır" in t for _, t in crm_env.alerts)
