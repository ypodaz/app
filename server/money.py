"""Pul qaydaları: qiymət, beh, ödəniş vəziyyəti, keşbek, ləğv.

Bütün məbləğlər qəpiklə tam ədəddir (75,50 AZN = 7550). Funksiyalar bazaya toxunmur,
route-lar nəticəni yazır. Qaydalar texniki planın «Pul qaydaları» bölməsindən gəlir.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

AZN = 100

# «İlin son fürsəti» kampaniyası (sahibkar, 2026-11-27): son gün daxil olmaqla, Bakı tarixi ilə.
# Studiyada operatorlu çəkiliş saatı 1 kamera 50, 2 kamera 100, 3 kamera 150 AZN (montaj ayrıca); Reels paketi 100 AZN-ə 5 Reels
# (sahibkar, 2026-11-29: 10 Reels 150 variantı çıxarıldı, hamıya 5 Reels 100).
# Kampaniya qiymətinə keşbek yazılmır.
# Sahibkar 2026-12-23-də vaxtından əvvəl bağladı (29.12 idi).
CAMPAIGN_END = date(2026, 12, 22)
CAMPAIGN_PER_HOUR = {1: 50 * AZN, 2: 100 * AZN, 3: 150 * AZN}
CAMPAIGN_REELS = 5
CAMPAIGN_REELS_PACK = 100 * AZN


def campaign_active(today: date) -> bool:
    return today <= CAMPAIGN_END

# Saatlıq çəkiliş qiyməti, kamera sayına görə.
SHOOT_PER_HOUR = {
    "studio": {1: 70 * AZN, 2: 120 * AZN, 3: 170 * AZN},
    "onsite": {1: 140 * AZN, 2: 240 * AZN, 3: 340 * AZN},
}
REELS_PACK = {"studio": 150 * AZN, "onsite": 250 * AZN}
# Studiya icarəsi (müştəri özü çəkir, kamera/montaj yoxdur): 1 saat 50, 2 saat 80, 3 saat 120 AZN.
# Yarım saatlar arada xətti (1,5 saat 65, 2,5 saat 100), 3 saatdan sonra hər saat 40.
STUDIO_RENT_HALF_HOURS = (25 * AZN, 25 * AZN, 15 * AZN, 15 * AZN, 20 * AZN, 20 * AZN)
STUDIO_RENT_HALF_HOUR_AFTER = 20 * AZN


def studio_rent_price(duration_min: int) -> int:
    halves = duration_min // 30
    return sum(STUDIO_RENT_HALF_HOURS[:halves]) + max(0, halves - len(STUDIO_RENT_HALF_HOURS)) * STUDIO_RENT_HALF_HOUR_AFTER
EDITING = 100 * AZN
REEL = 10 * AZN
EXTRA_CAMERA_PER_HOUR = 50 * AZN
# Tək Reels: yalnız studiyada, sabit qiymət (kamera/müddət/montaj/Reels seçimi yoxdur, endirim tətbiq olunmur).
SINGLE_REEL = 40 * AZN
# Cover: hər video üçün; yalnız bizim studiyada çəkilişdə (öz kamerası ilə icarədə və məkanda yox), endirimə daxil deyil.
COVER = 10 * AZN
COVER_MAX = 50

# Korporativ paketlər: saat → (ay, {kamera: qiymət}). Yalnız studiyada keçərlidir.
PACKAGES = {
    5: (2, {1: 315 * AZN, 2: 540 * AZN, 3: 765 * AZN}),
    10: (4, {1: 560 * AZN, 2: 960 * AZN, 3: 1360 * AZN}),
    15: (8, {1: 735 * AZN, 2: 1260 * AZN, 3: 1785 * AZN}),
    20: (12, {1: 840 * AZN, 2: 1440 * AZN, 3: 2040 * AZN}),
}

CASHBACK_PERCENT = 10
CASHBACK_MIN_USE = 70 * AZN  # bundan az balans istifadə olunmur
FIRST_SHOOT_PERCENT = 40
CASHBACK_UNLOCK_SHOOTS = 2  # keşbek bu qədər bağlanmış çəkilişdən sonra (3-cüdən) istifadə olunur
PROFILE_BONUS = 5 * AZN  # profil tam doldurulanda, bir dəfə
REFERRAL_BONUS = 20 * AZN  # dəvət olunan dostun ilk çəkilişi bağlananda hər ikisinə
BONUS_KINDS = ("profile_bonus", "referral", "birthday")


def percent(amount: int, pct: int) -> int:
    """Faiz, qəpiyə yarısı yuxarı yuvarlanır."""
    return (amount * pct + 50) // 100


def fmt(amount: int) -> str:
    """7550 → «75,50 AZN», 7000 → «70 AZN». Qəpik yalnız sıfır deyilsə görünür."""
    sign = "−" if amount < 0 else ""
    manat, qepik = divmod(abs(amount), AZN)
    return f"{sign}{manat},{qepik:02d} AZN" if qepik else f"{sign}{manat} AZN"


def fmt2(amount: int) -> str:
    """7000 → «70,00 AZN». Müştəriyə görünən ödəniş sətirlərində qəpik həmişə yazılır."""
    sign = "−" if amount < 0 else ""
    manat, qepik = divmod(abs(amount), AZN)
    return f"{sign}{manat},{qepik:02d} AZN"


def fmt_hours(minutes: int) -> str:
    """120 → «2 saat», 90 → «1,5 saat». Müddət yarım saat addımladır."""
    h, m = divmod(minutes, 60)
    return f"{h},5 saat" if m else f"{h} saat"


@dataclass(frozen=True)
class Price:
    base: int
    editing: int
    reels: int
    extra_camera: int
    discount: int = 0
    extras: int = 0  # adminin sərbəst yazdığı əlavə xərclər (mikrofon icarəsi və s.)
    cover: int = 0  # Cover məbləği (video sayı × COVER)

    @property
    def gross(self) -> int:
        return self.base + self.editing + self.reels + self.extra_camera + self.extras + self.cover

    @property
    def total(self) -> int:
        """Endirimdən sonrakı məbləğ: beh və keşbek bundan hesablanır."""
        return self.gross - self.discount

    @property
    def paid_extras(self) -> int:
        """Paketdən çəkilişdə pulla ödənən hissə."""
        return self.editing + self.reels + self.extra_camera + self.extras + self.cover


def price(
    *,
    kind: str,
    location: str,
    cameras: int,
    duration_min: int,
    editing: bool,
    reels_count: int = 0,
    package_cameras: int | None = None,
    discount: int = 0,
    extras: int = 0,
    cover_count: int = 0,
    campaign: bool = False,
) -> Price:
    """Çəkilişin qiyməti. package_cameras verilirsə, çəkiliş paketdəndir: saatlar paketdən
    çıxılır, yalnız montaj, Reels və əlavə kamera pulla ödənir. discount məbləğdən çıxılır.
    campaign: studiyada operatorlu çəkilişin saatı CAMPAIGN_PER_HOUR-dan, studiyada Reels paketi CAMPAIGN_REELS_PACK."""
    p = _gross_price(kind=kind, location=location, cameras=cameras, duration_min=duration_min, editing=editing,
                     reels_count=reels_count, package_cameras=package_cameras)
    if campaign:
        if kind == "shoot" and location == "studio" and package_cameras is None and cameras in CAMPAIGN_PER_HOUR:
            p = Price(CAMPAIGN_PER_HOUR[cameras] * duration_min // 60, p.editing, p.reels, p.extra_camera)
        elif kind == "reels_pack" and location == "studio":
            p = Price(CAMPAIGN_REELS_PACK, p.editing, p.reels, p.extra_camera)
        else:
            raise ValueError("Kampaniya qiyməti yalnız studiyada operatorlu çəkilişə və Reels paketinə aiddir")
    if extras < 0:
        raise ValueError("Əlavə xərc mənfi ola bilməz")
    if cover_count < 0 or cover_count > COVER_MAX:
        raise ValueError(f"Cover sayı 0 ilə {COVER_MAX} arasında olmalıdır")
    if cover_count and (kind == "studio_rent" or location != "studio"):
        raise ValueError("Cover yalnız bizim studiyada çəkilişə əlavə olunur")
    gross = p.gross + extras + cover_count * COVER
    if discount < 0 or discount > gross:
        raise ValueError(f"Endirim 0 ilə {fmt(gross)} arasında olmalıdır")
    return Price(p.base, p.editing, p.reels, p.extra_camera, discount, extras, cover_count * COVER)


def _gross_price(*, kind, location, cameras, duration_min, editing, reels_count, package_cameras) -> Price:
    if location not in SHOOT_PER_HOUR:
        raise ValueError("Yer studio və ya onsite olmalıdır")
    if kind == "reels_pack":
        if package_cameras is not None:
            raise ValueError("Reels Paketi saat paketindən seçilmir")
        if duration_min <= 0 or duration_min % 15:
            raise ValueError("Müddət 15 dəqiqə addımla olmalıdır")
        return Price(REELS_PACK[location], 0, 0, 0)
    if kind == "single_reel":
        if package_cameras is not None:
            raise ValueError("Tək Reels saat paketindən seçilmir")
        if location != "studio":
            raise ValueError("Tək Reels yalnız studiyada olur")
        if editing or reels_count:
            raise ValueError("Tək Reelsə montaj və əlavə Reels daxil deyil")
        return Price(SINGLE_REEL, 0, 0, 0)
    if kind == "studio_rent":
        if package_cameras is not None:
            raise ValueError("Studiya icarəsi saat paketindən seçilmir")
        if location != "studio":
            raise ValueError("Studiya icarəsi yalnız studiyada olur")
        if duration_min <= 0 or duration_min % 30:
            raise ValueError("Müddət yarım saat addımla olmalıdır")
        if editing or reels_count:
            raise ValueError("Studiya icarəsinə montaj və Reels daxil deyil")
        return Price(studio_rent_price(duration_min), 0, 0, 0)
    if kind != "shoot":
        raise ValueError("Naməlum xidmət növü")
    if cameras not in SHOOT_PER_HOUR[location]:
        raise ValueError("Kamera sayı 1, 2 və ya 3 olmalıdır")
    if duration_min <= 0 or duration_min % 30:
        raise ValueError("Müddət yarım saat addımla olmalıdır")
    if reels_count < 0:
        raise ValueError("Reels sayı mənfi ola bilməz")
    if reels_count and not editing:
        raise ValueError("Podcastdan Reels montaj olmadan seçilmir")

    editing_price = EDITING if editing else 0
    reels_price = reels_count * REEL
    if package_cameras is not None:
        if location != "studio":
            raise ValueError("Paket saatları yalnız studiyada keçərlidir")
        extra = max(0, cameras - package_cameras) * EXTRA_CAMERA_PER_HOUR * duration_min // 60
        return Price(0, editing_price, reels_price, extra)
    base = SHOOT_PER_HOUR[location][cameras] * duration_min // 60
    return Price(base, editing_price, reels_price, 0)


def cashback_usable(balance: int, payable: int, shoots_done: int) -> int:
    """Keşbek 2 bağlanmış çəkilişdən sonra, balans CASHBACK_MIN_USE-a çatanda istifadə olunur
    və bir dəfəyə tam çıxılır (ödəniləcək məbləğdən çox olmamaq şərtilə). Hissə-hissə istifadə yoxdur."""
    if shoots_done < CASHBACK_UNLOCK_SHOOTS:
        return 0
    return max(0, min(balance, payable)) if balance >= CASHBACK_MIN_USE else 0


def check_cashback_use(amount: int, balance: int, payable: int, shoots_done: int) -> None:
    if amount < 0:
        raise ValueError("Keşbek məbləği mənfi ola bilməz")
    if not amount:
        return
    if shoots_done < CASHBACK_UNLOCK_SHOOTS:
        raise ValueError("Keşbek 3-cü çəkilişdən istifadə olunur")
    if amount > balance:
        raise ValueError(f"Keşbek balansı kifayət etmir: {fmt(balance)}")
    if balance < CASHBACK_MIN_USE:
        raise ValueError(f"Keşbek balans {fmt(CASHBACK_MIN_USE)}-a çatanda istifadə olunur (indi {fmt(balance)})")
    if amount > payable:
        raise ValueError("Keşbek çəkilişin məbləğindən çox ola bilməz")
    if amount != cashback_usable(balance, payable, shoots_done):
        raise ValueError(f"Keşbek bir dəfəyə tam istifadə olunur: {fmt(cashback_usable(balance, payable, shoots_done))}")


def to_pay(total: int, cashback_used: int) -> int:
    """Pulla ödəniləcək məbləğ."""
    return total - cashback_used


def deposit_expected(total: int, cashback_used: int, from_package: bool) -> int:
    """Beh ödəniləcək məbləğin 50%-idir. Paketdən çəkilişdə beh yoxdur."""
    if from_package:
        return 0
    return percent(to_pay(total, cashback_used), 50)


def studio_balance(total: int, cashback_used: int, deposit_amount: int) -> int:
    """Studiyada ödəniləcək qalıq."""
    return max(0, to_pay(total, cashback_used) - deposit_amount)


def payment_status(
    *,
    total: int,
    cashback_used: int,
    deposit_amount: int,
    deposit_received: bool,
    deposit_waived: bool,
    paid_at_studio: int = 0,
    package_minutes: int | None = None,
    extra_camera: int = 0,
) -> str:
    """Müştəriyə görünən ödəniş sətri. package_minutes verilirsə, çəkiliş paketdəndir
    və total yalnız pullu əlavələrdir."""
    due = to_pay(total, cashback_used)
    paid = (deposit_amount if deposit_received else 0) + paid_at_studio
    if package_minutes is not None:
        line = f"Paketdən {fmt_hours(package_minutes)}"
        if due > paid:
            label = "əlavə kamera" if total == extra_camera else "əlavələr"
            line += f" · {label} {fmt2(due - paid)} studiyada"
        return line
    if paid >= due:
        return "Tam ödənib"
    rest = due - paid
    if deposit_received and deposit_amount:
        return f"Beh: {fmt2(deposit_amount)} ödənib · qalıq studiyada {fmt2(rest)}"
    if deposit_waived:
        return f"Beh 0 AZN · ödəniş studiyada {fmt2(rest)}"
    return f"Beh gözlənilir · {fmt2(deposit_expected(total, cashback_used, False))}"


def cashback_earned(p: Price, *, from_package: bool, first_shoot: bool, campaign: bool = False) -> tuple[str, int]:
    """Çəkiliş bağlananda yazılan keşbek: (ledger kind, məbləğ).
    Keşbeklə ödənən hissə çıxılmır, endirim çıxılır. Paketdən çəkilişə (pullu əlavələr daxil) keşbek yazılmır
    (sahibkar, 2026-11-13). Kampaniya qiymətinə də yazılmır (sahibkar, 2026-11-27)."""
    if from_package or campaign:
        return "earn", 0
    base = p.total
    if first_shoot:
        return "earn_first", percent(base, FIRST_SHOOT_PERCENT)
    return "earn", percent(base, CASHBACK_PERCENT)


@dataclass(frozen=True)
class Cancellation:
    window: str  # gt24 / lt24 / no_show
    retained: int  # tutulan beh
    refund: int  # müştəriyə qaytarılacaq pul
    cashback_return: int  # balansa qayıdan keşbek


def cancel_window(starts_at: datetime, requested_at: datetime) -> str:
    """24 saat və ya daha çox qalıbsa gt24, az qalıbsa lt24."""
    return "gt24" if starts_at - requested_at >= timedelta(hours=24) else "lt24"


def cancellation(*, window: str, deposit_paid: int, cashback_used: int) -> Cancellation:
    """Ləğv və «Gəlmədi» hesabı. Cərimə yalnız ödənilmiş behdən tutulur,
    istifadə olunmuş keşbek hər halda balansa qayıdır."""
    if window == "gt24":
        return Cancellation(window, 0, deposit_paid, cashback_used)
    if window in ("lt24", "no_show"):
        return Cancellation(window, deposit_paid, 0, cashback_used)
    raise ValueError("Naməlum ləğv növü")
