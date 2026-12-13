"""Персоны демо (из исследования) и их потребительские привычки.

Суммы здесь в рублях — так читается легче; R() превращает их в копейки.
В FeeEvent месяцы заданы относительно текущего месяца демо: -1 — предыдущий полный месяц, -3 — первый из трёх.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..formatting import rub_to_kop


def R(lo: float, hi: float | None = None) -> tuple[int, int]:
    return rub_to_kop(lo), rub_to_kop(hi if hi is not None else lo)


@dataclass(frozen=True)
class Pattern:
    merchant: str  # ключ из MERCHANTS
    per_month: tuple[int, int]  # сколько покупок за полный месяц
    amount: tuple[int, int] | None = None  # копейки; None — типичный диапазок категории
    days: tuple[int, int] = (1, 28)  # в какие числа месяца


@dataclass(frozen=True)
class Income:
    title: str
    per_month: tuple[int, int]
    amount: tuple[int, int]
    days: tuple[int, ...]
    sender: str
    bank: str


@dataclass(frozen=True)
class BigPurchase:
    merchant: str
    amount: tuple[int, int]
    count: tuple[int, int]


@dataclass(frozen=True)
class FeeEvent:
    """Операция с комиссией (или снятие в своём банкомате). В amounts несколько диапазонов — будет несколько операций в месяце."""

    kind: str
    months: tuple[int, ...]
    amounts: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class PersonaSpec:
    id: str
    title: str
    description: str
    full_name: str
    phone: str
    reserve: int  # какой остаток на счёте держим, копейки
    default_card: str  # карта Альфы, которой персона платит чаще всего
    patterns: tuple[Pattern, ...]
    incomes: tuple[Income, ...]
    big_purchases: tuple[BigPurchase, ...] = ()
    fee_events: tuple[FeeEvent, ...] = ()


def P(merchant: str, lo: int, hi: int, rub: tuple[int, int] | None = None, days: tuple[int, int] = (1, 28)) -> Pattern:
    return Pattern(merchant, (lo, hi), R(*rub) if rub else None, days)


STUDENT = PersonaSpec(
    id="student",
    title="Студент, 18–24",
    description="1–2 карты, мало денег, много кафе, доставки и такси.",
    full_name="Смирнов Артём Дмитриевич",
    phone="+7 900 000-12-34",
    reserve=R(5000)[0],
    default_card="alfa_1",
    patterns=(
        P("coffee_like", 10, 16, (150, 350)), P("cofix", 4, 8, (200, 400)), P("shokoladnitca", 1, 3, (400, 1000)),
        P("vkusno", 3, 6, (250, 600)), P("dodo", 1, 2, (600, 1400)),
        P("yandex_eda", 2, 4, (500, 1200)), P("lavka", 1, 3, (600, 1800)), P("samokat", 0, 2, (700, 2000)),
        P("yandex_taxi", 7, 12, (200, 500)), P("yango", 2, 4, (200, 500)),
        P("pyaterochka", 3, 6, (300, 1200)), P("perekrestok", 1, 3, (400, 1500)), P("magnit", 1, 3, (250, 900)),
        P("vkusvill", 0, 2, (400, 1200)),
        P("metro", 8, 13), P("troika", 1, 2, (1000, 2000)),
        P("yandex_plus", 1, 1, (299,), (1, 5)), P("ivi", 0, 1, (250, 450), (1, 5)), P("kinomax", 0, 2), P("chitai_gorod", 0, 1),
        P("mts", 1, 1, (250, 400), (15, 20)), P("megafon", 0, 1, (200, 350)),
        P("apteka366", 0, 2), P("rigla", 0, 1),
        P("wildberries", 0, 1, (800, 3000)), P("zara", 0, 1, (1500, 3500)), P("ozon", 0, 1, (600, 2500)), P("fix_price", 0, 2),
    ),
    incomes=(
        Income("ЗАЧИСЛЕНИЕ ЗАРПЛАТЫ", (1, 1), R(25000, 32000), (5,), "ООО «Кофейня у дома»", "АО «Т-Банк»"),
        Income("СТИПЕНДИЯ", (1, 1), R(2000, 3500), (20,), "Частный университет «Вектор»", "ПАО Сбербанк"),
        Income("Перевод из другого банка", (2, 3), R(3000, 8000), tuple(range(1, 29)), "Кузнецова Мария Викторовна", "ПАО Сбербанк"),
    ),
    # С реальными тарифами Альфы снятие в чужих банкоматах бесплатно до 100 000 ₽ в месяц, поэтому комиссия у студента —
    # только с переводов по номеру карты (по СБП было бы бесплатно).
    fee_events=(
        FeeEvent("card_transfer", (-3, -2, -1), (R(1500, 5000),)),
        FeeEvent("cash_other_atm", (-3, -1), (R(1500, 3000),)),
    ),
)

COUPLE = PersonaSpec(
    id="couple",
    title="Пара около 40 лет",
    description="Высокий доход, Альфа + Т-Банк, крупные покупки: электроника и путешествия.",
    full_name="Андреева Ольга Сергеевна",
    phone="+7 900 000-56-78",
    reserve=R(300000)[0],
    default_card="alfa_1",
    patterns=(
        P("perekrestok", 6, 10, (1500, 6000)), P("azbuka", 2, 4), P("vkusvill", 3, 5), P("pyaterochka", 1, 3), P("lenta", 0, 2),
        P("lavka", 2, 3), P("samokat", 1, 3), P("rewe", 0, 2),
        P("shokoladnitca", 2, 4, (1500, 5000)), P("il_patio", 1, 3), P("coffee_like", 4, 8), P("yandex_eda", 3, 6), P("teremok", 1, 3),
        P("gazpromneft", 3, 5), P("lukoil", 0, 2),
        P("zara", 0, 2), P("sportmaster", 0, 1), P("wildberries", 2, 4),
        P("aeroflot", 0, 2), P("s7", 0, 1), P("ostrovok", 0, 1, (8000, 25000)),
        P("mvideo", 0, 2), P("dns", 0, 1), P("ozon", 1, 3),
        P("lemana", 1, 2), P("vse_instrumenty", 0, 1), P("fix_price", 0, 2),
        P("eirc", 1, 1, (5000, 9000), (10, 20)), P("vodokanal", 1, 1, (1500, 3000), (10, 20)),
        P("mts", 1, 1, (500, 1000), (15, 20)), P("mgts", 1, 1, (600, 1200), (10, 15)),
        P("letoil", 1, 2), P("world_class", 1, 1, (6000, 9000), (1, 5)), P("ddx", 0, 1, (2500, 4500), (1, 5)),
        P("kinomax", 1, 2), P("afisha", 0, 2),
        P("apteka366", 0, 1), P("rigla", 1, 2),
        P("yandex_taxi", 2, 5),
    ),
    incomes=(
        Income("ЗАЧИСЛЕНИЕ ЗАРПЛАТЫ", (1, 1), R(200000, 280000), (10,), "ООО «ТехноПром»", "АО «Т-Банк»"),
        Income("ЗАЧИСЛЕНИЕ ЗАРПЛАТЫ", (1, 1), R(150000, 230000), (20,), "ООО «МедЛайн»", "ПАО Сбербанк"),
    ),
    big_purchases=(
        BigPurchase("mvideo", R(60000, 90000), (1, 1)),  # телевизор
        BigPurchase("dns", R(90000, 140000), (1, 1)),  # ноутбук
        BigPurchase("aeroflot", R(60000, 150000), (1, 1)),  # билеты в отпуск
    ),
    fee_events=(
        FeeEvent("sbp_transfer", (-3, -2), (R(60000), R(70000))),  # вторая операция выходит за бесплатный лимит
        FeeEvent("cash_other_atm", (-2,), (R(60000), R(60000))),  # за месяц снято больше 100 000 ₽ в чужих банкоматах
        FeeEvent("card_transfer", (-1,), (R(20000, 50000),)),
    ),
)

PENSIONER = PersonaSpec(
    id="pensioner",
    title="Пенсионерка",
    description="Альфа + ВТБ + Сбер и карта лояльности X5: в основном супермаркеты и аптеки, экономная.",
    full_name="Морозова Нина Петровна",
    phone="+7 900 000-90-12",
    reserve=R(60000)[0],
    default_card="alfa_1",
    patterns=(
        P("pyaterochka", 10, 14, (250, 1000)), P("perekrestok", 4, 6, (350, 1300)), P("magnit", 2, 4, (250, 900)),
        P("diksi", 2, 4, (200, 700)), P("lavka", 0, 1, (500, 1200)),
        P("apteka366", 2, 3), P("rigla", 0, 1),
        P("eirc", 1, 1, (4000, 7000), (10, 20)), P("vodokanal", 1, 1, (1200, 2500), (10, 20)),
        P("rostelecom", 1, 1, (500, 800), (10, 15)), P("mgts", 1, 1, (400, 700), (10, 15)),
        P("metro", 3, 6), P("mosgortrans", 1, 3), P("troika", 1, 1, (1500, 2500)),
        P("kinomax", 0, 1), P("chitai_gorod", 0, 1),
        P("wildberries", 0, 1), P("detmir", 0, 1, (1000, 3000)),
        P("fix_price", 1, 2, (300, 900)), P("lemana", 0, 1, (800, 2500)),
    ),
    incomes=(
        Income("ПЕНСИЯ", (1, 1), R(28000, 36000), (18,), "ОТДЕЛЕНИЕ ФОНДА ПЕНСИОННОГО ОБЕСПЕЧЕНИЯ", "ОТДЕЛЕНИЕ ТУ БАНКА РОССИИ"),
        Income("Перевод из другого банка", (1, 2), R(3000, 8000), tuple(range(1, 29)), "Морозов Игорь Николаевич", "ПАО Сбербанк"),
    ),
    fee_events=(
        FeeEvent("cash_own_atm", (-3, -2, -1), (R(3000, 5000),)),  # в своём банкомате — без комиссии
        FeeEvent("cash_other_atm", (-3, -2, -1), (R(2000, 5000),)),  # до 100 000 ₽ в месяц в чужих — тоже без комиссии
        FeeEvent("card_transfer", (-3, -2, -1), (R(2000, 5000),)),
    ),
)

MULTIBANK = PersonaSpec(
    id="multibank",
    title="Мультибанкинг",
    description="4 банка (Альфа, Т-Банк, Сбер, ВТБ), сам выбирает категории кэшбэка. Самая заинтересованная аудитория по опросу.",
    full_name="Богданов Илья Андреевич",
    phone="+7 900 000-33-56",
    reserve=R(150000)[0],
    default_card="alfa_1",
    patterns=(
        P("perekrestok", 4, 7), P("pyaterochka", 3, 5), P("vkusvill", 2, 4), P("samokat", 2, 4), P("lavka", 1, 3), P("azbuka", 0, 2),
        P("coffee_like", 5, 8), P("shokoladnitca", 2, 4), P("il_patio", 1, 2), P("yandex_eda", 3, 5), P("vkusno", 2, 4), P("cofix", 1, 3),
        P("yandex_taxi", 5, 8), P("yango", 2, 4),
        P("mvideo", 0, 2), P("dns", 0, 2), P("ozon", 1, 3),
        P("lukoil", 2, 4), P("gazpromneft", 1, 2),
        P("aeroflot", 0, 2), P("s7", 0, 1), P("ostrovok", 0, 1, (8000, 20000)),
        P("wildberries", 2, 4), P("zara", 0, 1), P("sportmaster", 1, 2),
        P("lemana", 1, 2),
        P("letoil", 1, 2), P("ddx", 1, 1, (2500, 4500), (1, 5)),
        P("kinomax", 1, 2), P("afisha", 1, 2), P("yandex_plus", 1, 1, (299,), (1, 5)),
        P("mts", 1, 1, (400, 700), (15, 20)),
        P("apteka366", 0, 1), P("rigla", 1, 1),
        P("metro", 3, 6),
    ),
    incomes=(
        Income("ЗАЧИСЛЕНИЕ ЗАРПЛАТЫ", (1, 1), R(150000, 220000), (10,), "ООО «Диджитал Солюшнс»", "АО «Т-Банк»"),
        Income("Оплата по договору", (1, 3), R(20000, 80000), tuple(range(1, 29)), "ИП Кузнецов Павел Алексеевич", "ПАО Сбербанк"),
    ),
    big_purchases=(BigPurchase("re_store", R(80000, 140000), (1, 1)),),  # техника, оплачена основной картой
    fee_events=(
        FeeEvent("cash_other_atm", (-3, -2), (R(3000, 8000),)),
        FeeEvent("card_transfer", (-3, -2, -1), (R(5000, 20000),)),
        FeeEvent("sbp_transfer", (-1,), (R(55000), R(55000))),
    ),
)

PERSONAS: tuple[PersonaSpec, ...] = (STUDENT, COUPLE, PENSIONER, MULTIBANK)

# Вымышленные получатели переводов и банкоматы для операций с комиссией.
FRIENDS = (
    ("Кузнецова Мария Викторовна", "ПАО Сбербанк", "044525225"),
    ("Соколов Дмитрий Олегович", "АО «Т-Банк»", "044525974"),
    ("Волкова Екатерина Игоревна", "Банк ВТБ (ПАО)", "044525187"),
)
ATM_OWN = ("АЛЬФА-БАНК ATM 0012", "АЛЬФА-БАНК ATM 0777")
ATM_OTHER = ("SBERBANK ATM 2211", "VTB ATM 1093", "T-BANK ATM 5520")
