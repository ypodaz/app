"""AI cavab verməyəndə cavabsız qalan müştərilər: bot 5 dəqiqədən bir özü yenidən cəhd edir (turns.tick işə salır).

WhatsApp: `ai_retry:<söhbət>` ayarı (bot._ai_down yazır). Instagram DM: `SocialItem.model_output["retry"]`.
Müştərinin mesajı `bot.AI_RETRY_FOR`-dan köhnə olanda cəhd dayanır və söhbət sahibkara keçir. Sahibkar özü cavab
yazıbsa, bot heç nə göndərmir (bot.skip_reason, social_inbox._draft).
"""
import random
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DB

from crm import bot, conf, social_inbox
from models import Setting, SocialItem

MAX_FAILS = 2  # dalbadal bu qədər uğursuzluq: AI hələ dayanıb, qalanı növbəti dövrə


def run(db: DB, t: datetime) -> int:
    """Yenidən cavablanan söhbətlərin sayı."""
    prefix = bot.ai_retry_key("")
    keys = db.scalars(select(Setting.key).where(Setting.key.startswith(prefix), Setting.value != "")).all()
    items = db.scalars(select(SocialItem).where(SocialItem.kind == "dm", SocialItem.status == "ignored",
                                                SocialItem.created_at >= t - timedelta(days=1)).order_by(SocialItem.id))
    jobs = [("wa", int(k[len(prefix):])) for k in keys]
    jobs += [("ig", i.id) for i in items if (i.model_output or {}).get("retry")]
    random.shuffle(jobs)  # həmişə uğursuz olan iki söhbət qalanların qabağını kəsməsin
    fails = done = 0
    for channel, ref in jobs:
        if channel == "ig":
            outcome = social_inbox.draft(ref)
        else:
            db.expire_all()  # bu arada yeni mesaj gəlib cavablanıbsa, təkrar yazılmasın
            if not conf.get(db, bot.ai_retry_key(ref)):
                continue
            db.commit()
            outcome = bot.handle(ref)
            if outcome != "ai_error":  # skip:... (sahibkar yazıb, pəncərə bağlanıb) də daxil: daha cəhd lazım deyil
                conf.put(db, bot.ai_retry_key(ref), "")
                db.commit()
        if outcome == "ai_error":
            fails += 1
            if fails == MAX_FAILS:
                break
        else:
            fails = 0
            done += 1
    return done
