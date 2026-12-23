"""Əl ilə göndərilən kampaniya mesajları (məs. «İlin son fürsəti», Dəstə 1): müştəri cavab yazanda bot söhbəti davam etdirir.

Siyahı bazadadır (`settings`, açar `outreach:list`, JSON): [{"text", "offer", "note"}]. Real müştəri mətni repoda saxlanmır,
sahibkarın skripti bazaya yükləyir.

Söhbətdə bizim son mesajımız siyahıdakı mətnlərdən biridirsə:
- bot özünü «virtual köməkçi» kimi təqdim etmir (söhbəti sahibkar açıb),
- sistem təlimatına göndərilən mətn, təklif və qeyd əlavə olunur,
- söhbət `bot` rejiminə keçir və cavab köhnə müştəriyə də təsdiqsiz gedir (açar `outreach:wa:<conv>` / `outreach:ig:<thread>`).
Sahibkar sonra özü yazsa, adi qayda qayıdır: rejim `owner`, açar silinir.
Kampaniya bitəndə (money.CAMPAIGN_END) siyahı sönür: bot köhnə təklifi irəli sürmür, adi qayda işləyir.
"""
import json
import re

from sqlalchemy.orm import Session as DB

import money
from crm import conf
from db import aware, now
from views import BAKU

LIST_KEY = "outreach:list"
PREFIX = 60  # müqayisə olunan hərf sayı (WhatsApp Web sətir sonlarını və boşluqları dəyişə bilər)


def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", (text or "").lower())[:PREFIX]


def entries(db: DB) -> list[dict]:
    if not money.campaign_active(aware(now()).astimezone(BAKU).date()):
        return []
    try:
        data = json.loads(conf.get(db, LIST_KEY) or "[]")
    except ValueError:
        return []
    return [e for e in data if isinstance(e, dict) and e.get("text")] if isinstance(data, list) else []


def find(db: DB, text: str | None) -> int | None:
    """Mətn siyahıdakı kampaniya mesajlarından biridirsə, onun indeksi."""
    key = _norm(text or "")
    if len(key) < 20:
        return None
    for i, e in enumerate(entries(db)):
        if _norm(e["text"]) == key:
            return i
    return None


def _key(channel: str, ref: str | int) -> str:
    return f"outreach:{channel}:{ref}"[:64]


def mark(db: DB, channel: str, ref: str | int, idx: int) -> None:
    conf.put(db, _key(channel, ref), str(idx))


def clear(db: DB, channel: str, ref: str | int) -> None:
    if conf.get(db, _key(channel, ref)):
        conf.put(db, _key(channel, ref), "")


def active(db: DB, channel: str, ref: str | int) -> dict | None:
    """Bu söhbət kampaniya mesajından başlayıb və sahibkar ondan sonra özü yazmayıb."""
    v = conf.get(db, _key(channel, ref))
    if not v or not v.isdigit():
        return None
    items = entries(db)
    return items[int(v)] if int(v) < len(items) else None


def note(e: dict) -> str:
    """Sistem təlimatına əlavə."""
    lines = [
        "\n\nKAMPANİYA MESAJININ DAVAMI: bu söhbəti sahibkar özü açıb, müştəriyə bu mesajı yazıb:",
        f"«{e['text'][:1200]}»",
        "Müştəri buna cavab verir. Özünü təqdim etmə, salamı təkrarlama, söhbəti həmin mesajın davamı kimi apar.",
        "Müştəriyə «xanım»/«bəy» deyə müraciət olunubsa, eyni cür davam et. Yalnız bu mesajdakı təklifi irəli sür;"
        " ondan aşağı qiymət vermə, başqa endirim vəd etmə.",
        "Müştəri narazılıq, şikayət, köhnə iş və ya ödəniş barədə yazırsa, mübahisə etmə: handoff = true.",
    ]
    if e.get("offer"):
        lines.append(f"Göndərilən təklif: {e['offer']}.")
    if e.get("note"):
        lines.append(f"Sahibkarın qeydi (müştəriyə demə, əməl et): {e['note'][:500]}")
    return "\n".join(lines)
