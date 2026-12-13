"""Справочники генератора: категории операций, мерчанты «как в выписке», меню кэшбэка карт."""

from __future__ import annotations

from dataclasses import dataclass

from ..formatting import rub_to_kop


@dataclass(frozen=True)
class OpCategory:
    id: str
    name: str
    mcc: tuple[str, ...]


OP_CATEGORIES: dict[str, OpCategory] = {
    "groceries": OpCategory("00001", "Супермаркеты", ("5411", "5499")),
    "cafe": OpCategory("00002", "Кафе и рестораны", ("5812", "5813", "5814")),
    "transport": OpCategory("00003", "Транспорт", ("4111", "4112", "4122")),
    "taxi": OpCategory("00004", "Такси", ("4121",)),
    "travel": OpCategory("00005", "Путешествия", ("4511", "4722", "7011", "3000", "3008")),
    "clothes": OpCategory("00006", "Одежда и аксессуары", ("5651", "5661", "5699", "5621")),
    "electronics": OpCategory("00007", "Электроника и техника", ("5732", "5045")),
    "pharmacy": OpCategory("00008", "Аптеки", ("5912", "5913")),
    "beauty": OpCategory("00009", "Красота и здоровье", ("7230", "7298", "7997", "7992")),
    "fun": OpCategory("00010", "Развлечения", ("7832", "7922", "7995", "5815", "5816", "5818", "5942")),
    "fuel": OpCategory("00011", "АЗС", ("5541", "5542", "5172")),
    "telecom": OpCategory("00012", "Телефон, интернет, ТВ", ("4899", "4814")),
    "home": OpCategory("00013", "Дом и ремонт", ("5200", "5712", "5714", "5718", "5733")),
    "utilities": OpCategory("00014", "ЖКХ и коммунальные услуги", ("4900",)),
    "transfers": OpCategory("00015", "Переводы", ()),
    "cash": OpCategory("00016", "Наличные", ("6011",)),
    "other": OpCategory("00017", "Прочие покупки", ("5999",)),
}

# Типичные чеки по категориям, в рублях (CATEGORY_AMOUNTS — те же диапазоны в копейках).
_RUB_AMOUNTS: dict[str, tuple[int, int]] = {
    "groceries": (400, 3500),
    "cafe": (250, 900),
    "taxi": (200, 700),
    "transport": (40, 200),
    "pharmacy": (250, 1500),
    "fuel": (1500, 5000),
    "electronics": (1500, 8000),
    "clothes": (1500, 12000),
    "travel": (3000, 20000),
    "beauty": (700, 4500),
    "fun": (300, 2500),
    "telecom": (200, 2500),
    "home": (600, 8000),
    "utilities": (3000, 12000),
    "other": (200, 2000),
}
CATEGORY_AMOUNTS: dict[str, tuple[int, int]] = {k: (rub_to_kop(a), rub_to_kop(b)) for k, (a, b) in _RUB_AMOUNTS.items()}

# Меню категорий кэшбэка. MCC между категориями не пересекаются, чтобы одна покупка не могла попасть в две.
CASHBACK_MENU: dict[str, tuple[str, ...]] = {
    "Супермаркеты": ("5411", "5499"),
    "Кафе и рестораны": ("5812", "5813", "5814"),
    "Такси": ("4121",),
    "Транспорт": ("4111", "4112", "4122"),
    "Аптеки": ("5912", "5913"),
    "АЗС": ("5541", "5542", "5172"),
    "Электроника и техника": ("5732", "5045"),
    "Одежда и аксессуары": ("5651", "5661", "5699", "5621"),
    "Путешествия": ("4511", "4722", "7011", "3000", "3008"),
    "Развлечения": ("7832", "7922", "7995", "5815", "5816", "5818", "5942"),
    "Красота и здоровье": ("7230", "7298", "7997", "7992"),
    "Дом и ремонт": ("5200", "5712", "5714", "5718", "5733"),
    "Телефон, интернет, ТВ": ("4899", "4814"),
}


@dataclass(frozen=True)
class Merchant:
    key: str
    title: str  # как выглядит в выписке
    cat: str  # ключ из OP_CATEGORIES
    mcc: str
    amount: tuple[int, int] | None = None  # копейки; None — типичный диапазон категории
    city: str = "Moscow"
    country: str = "RU"
    hours: tuple[int, int] = (9, 21)  # в какое время суток бывают покупки
    loyalty: tuple[str, ...] = ()  # программы лояльности, которые действуют у мерчанта (ключи из loyalty_programs.json)

    def category(self) -> OpCategory:
        return OP_CATEGORIES[self.cat]


def _m(key: str, title: str, cat: str, mcc: str, rub: tuple[int, int] | None = None, **kw) -> Merchant:
    amount = (rub_to_kop(rub[0]), rub_to_kop(rub[1])) if rub else None
    return Merchant(key, title, cat, mcc, amount, **kw)


# 56 мерчантов; ФИО и телефоны в названиях — только вымышленные.
MERCHANTS: dict[str, Merchant] = {m.key: m for m in (
    # Продукты (бонусы X5 начисляются только в магазинах группы X5)
    _m("perekrestok", "PEREKRESTOK 1234", "groceries", "5411", loyalty=("X5",)),
    _m("pyaterochka", "PYATEROCHKA 5678", "groceries", "5411", loyalty=("X5",)),
    _m("magnit", "MAGNIT MM 4567", "groceries", "5411"),
    _m("azbuka", "AZBUKA VKUSA 0345", "groceries", "5411", (800, 4500)),
    _m("vkusvill", "VKUSVILL 0234", "groceries", "5411", (600, 3000)),
    _m("lavka", "YANDEX LAVKA 12", "groceries", "5411", (500, 2500), hours=(0, 24)),
    _m("samokat", "SAMOKAT 123", "groceries", "5411", (600, 3000), hours=(0, 24)),
    _m("lenta", "LENTA 0012", "groceries", "5411", (1500, 7000)),
    _m("diksi", "DIKSI 0456", "groceries", "5411", (300, 1500)),
    # Кафе и рестораны
    _m("coffee_like", "COFFEE LIKE 0123", "cafe", "5812", (200, 700), hours=(8, 22)),
    _m("cofix", "COFIX 0456", "cafe", "5812", (250, 700), hours=(8, 22)),
    _m("shokoladnitca", "SHOKOLADNITSA 0234", "cafe", "5812", (500, 2500), hours=(10, 23)),
    _m("il_patio", "IL PATIO 0678", "cafe", "5812", (1200, 5000), hours=(11, 23)),
    _m("vkusno", "VKUSNO I TOCHKA 0234", "cafe", "5814", (250, 900), hours=(8, 23)),
    _m("dodo", "DODO PIZZA 0456", "cafe", "5814", (600, 1800), hours=(10, 23)),
    _m("yandex_eda", "YANDEX.EDA 4567", "cafe", "5814", (600, 1800), hours=(8, 23)),
    _m("teremok", "TEREMOK 0345", "cafe", "5814", (200, 600), hours=(9, 21)),
    _m("rostics", "ROSTICS 0123", "cafe", "5814", (250, 800), hours=(9, 23)),
    # Такси
    _m("yandex_taxi", "YANDEX.TAXI 1234", "taxi", "4121", hours=(0, 24)),
    _m("yango", "YANGO 5678", "taxi", "4121", hours=(0, 24)),
    # Транспорт
    _m("metro", "MOSCOW METRO 1234", "transport", "4111", (70, 70), hours=(5, 24)),
    _m("mosgortrans", "MOSGORTRANS 4567", "transport", "4112", (30, 70), hours=(5, 24)),
    _m("troika", "TROIKA 8901", "transport", "4111", (1500, 3000)),
    # Аптеки
    _m("apteka366", "APTEKA 36.6 0123", "pharmacy", "5912"),
    _m("rigla", "RIGLA 0456", "pharmacy", "5912"),
    # АЗС
    _m("gazpromneft", "GAZPROMNEFT AZS 123", "fuel", "5541", hours=(0, 24)),
    _m("lukoil", "LUKOIL AZS 789", "fuel", "5541", hours=(0, 24)),
    # Электроника
    _m("mvideo", "MVIDEO 0123", "electronics", "5732", (1500, 12000), hours=(10, 21)),
    _m("dns", "DNS 0789", "electronics", "5732", (1500, 12000), hours=(10, 21)),
    _m("re_store", "RE STORE 0456", "electronics", "5732", (5000, 60000), hours=(10, 21)),
    _m("ozon", "OZON 1234", "electronics", "5732", (800, 6000), hours=(0, 24)),
    # Одежда
    _m("zara", "ZARA 0123", "clothes", "5651", (3000, 15000), hours=(10, 22)),
    _m("sportmaster", "SPORTMASTER 0123", "clothes", "5651", (2000, 12000), hours=(10, 22)),
    _m("wildberries", "WILDBERRIES 1234", "clothes", "5651", (1200, 6000), hours=(0, 24)),
    # Путешествия
    _m("aeroflot", "AEROFLOT 1234", "travel", "4511", (6000, 25000), hours=(0, 24)),
    _m("s7", "S7 AIRLINES 4567", "travel", "4511", (5000, 25000), hours=(0, 24)),
    _m("ostrovok", "OSTROVOK.RU 1234", "travel", "7011", (8000, 25000), hours=(0, 24)),
    _m("rewe", "REWE 1234", "groceries", "5411", (1500, 5000), city="Berlin", country="DE"),
    # Красота и здоровье
    _m("letoil", "LETOIL 0123", "beauty", "7230", (700, 3500), hours=(10, 22)),
    _m("world_class", "WORLD CLASS 1234", "beauty", "7997", (5000, 9000)),
    _m("ddx", "DDX FITNESS 123", "beauty", "7997", (2500, 4500)),
    # Развлечения
    _m("kinomax", "KINOMAX 0123", "fun", "7832", (300, 1500), hours=(10, 23)),
    _m("afisha", "YANDEX AFISHA 1234", "fun", "7922", (500, 3500), hours=(0, 24)),
    _m("yandex_plus", "YANDEX PLUS 1234", "fun", "5818", (250, 400)),
    _m("ivi", "IVI 1234", "fun", "5815", (250, 450)),
    _m("chitai_gorod", "CHITAI GOROD 0123", "fun", "5942", (400, 1800), hours=(10, 22)),
    # Телефон, интернет, ТВ
    _m("mts", "MTS 9160001122", "telecom", "4899", (250, 600)),
    _m("megafon", "MEGAFON 9260003344", "telecom", "4899", (200, 500)),
    _m("mgts", "MGTS 1234", "telecom", "4814", (600, 1200)),
    _m("rostelecom", "ROSTELECOM 1234", "telecom", "4899", (500, 900)),
    # Дом и ремонт
    _m("lemana", "LEMANA PRO 0123", "home", "5200", (1500, 12000), hours=(9, 22)),
    _m("vse_instrumenty", "VSE INSTRUMENTY 1234", "home", "5200", (1500, 12000), hours=(0, 24)),
    _m("fix_price", "FIX PRICE 0123", "home", "5200", (300, 1500)),
    # ЖКХ
    _m("eirc", "EIRC 1234 MOSCOW", "utilities", "4900", (5000, 9000)),
    _m("vodokanal", "MOSVODOKANAL 1234", "utilities", "4900", (1500, 3000)),
    # Прочее
    _m("detmir", "DETSKY MIR 1234", "clothes", "5651", (1000, 6000), hours=(10, 22)),
)}

# Русские названия мерчантов — чтобы понимать запросы вида «иду в Пятёрочку» или «покупаю в М.Видео».
MERCHANT_ALIASES: dict[str, tuple[str, ...]] = {
    "perekrestok": ("Перекрёсток",),
    "pyaterochka": ("Пятёрочка", "Пятрочка"),
    "magnit": ("Магнит",),
    "azbuka": ("Азбука вкуса",),
    "vkusvill": ("ВкусВилл",),
    "lavka": ("Лавка", "Яндекс Лавка"),
    "samokat": ("Самокат",),
    "lenta": ("Лента",),
    "diksi": ("Дикси",),
    "coffee_like": ("Coffee Like", "Кофеляйк"),
    "cofix": ("Cofix", "Кофикс"),
    "shokoladnitca": ("Шоколадница",),
    "il_patio": ("IL Patio", "Иль Патио"),
    "vkusno": ("Вкусно и точка",),
    "dodo": ("Додо Пицца", "Dodo Pizza"),
    "yandex_eda": ("Яндекс Еда", "Яндекс.Еда"),
    "teremok": ("Теремок",),
    "rostics": ("Ростикс", "KFC"),
    "yandex_taxi": ("Яндекс Такси", "Яндекс Go", "Яндекс.Такси"),
    "yango": ("Яндго", "Yango Go", "Янго"),
    "metro": ("Метро",),
    "mosgortrans": ("Мосгортранс",),
    "troika": ("Тройка",),
    "apteka366": ("Аптека 36,6", "36,6", "36.6"),
    "rigla": ("Ригла",),
    "gazpromneft": ("Газпромнефть",),
    "lukoil": ("Лукойл",),
    "mvideo": ("М.Видео", "Мвидео", "M.Video"),
    "dns": ("DNS", "Днс"),
    "re_store": ("Re:Store", "Restore", "Ре Стор"),
    "ozon": ("Ozon", "Озон"),
    "zara": ("Zara", "Зара"),
    "sportmaster": ("Спортмастер",),
    "wildberries": ("Wildberries", "Вайлдберриз"),
    "aeroflot": ("Аэрофлот",),
    "s7": ("S7", "С7"),
    "ostrovok": ("Островок",),
    "rewe": ("Rewe", "Реве"),
    "letoil": ("Л'Этуаль", "Летуаль", "Лэтуаль"),
    "world_class": ("World Class", "Ворлд Класс"),
    "ddx": ("DDX", "Ддх"),
    "kinomax": ("Киномакс",),
    "afisha": ("Яндекс Афиша", "Афиша"),
    "yandex_plus": ("Яндекс Плюс",),
    "ivi": ("Иви", "IVI"),
    "chitai_gorod": ("Читай город", "Читай-город"),
    "mts": ("МТС", "MTS"),
    "megafon": ("Мегафон",),
    "mgts": ("МГТС",),
    "rostelecom": ("Ростелеком",),
    "lemana": ("Лемана Про", "Лемана"),
    "vse_instrumenty": ("Все Инструменты",),
    "fix_price": ("Fix Price", "Фикс Прайс"),
    "eirc": ("ЕИРЦ",),
    "vodokanal": ("Мосводоканал",),
    "detmir": ("Детский мир",),
}
