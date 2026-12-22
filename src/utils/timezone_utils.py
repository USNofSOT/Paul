"""Fixed offsets for sailor profiles. Seasonal changes require a new selection."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TimezoneOption:
    name: str
    abbreviation: str
    minutes: int

    @property
    def offset(self) -> str:
        hours, minutes = divmod(abs(self.minutes), 60)
        sign = "-" if self.minutes < 0 else "+"
        if self.abbreviation == "UTC":
            sign = "±"  # Preserve the original /addinfo value.
        return f"UTC{sign}{hours:02}:{minutes:02}"

    @property
    def value(self) -> str:
        return f"{self.offset} ({self.abbreviation})"

    @property
    def label(self) -> str:
        return f"{self.name} - {self.value}"


# Catalog order breaks ties and determines the initial suggestions.
TIMEZONES = (
    TimezoneOption("Coordinated Universal Time", "UTC", 0),
    TimezoneOption("Pacific Standard Time", "PST", -480),
    TimezoneOption("Pacific Daylight Time", "PDT", -420),
    TimezoneOption("Mountain Standard Time", "MST", -420),
    TimezoneOption("Mountain Daylight Time", "MDT", -360),
    TimezoneOption("Central Standard Time", "CST", -360),
    TimezoneOption("Central Daylight Time", "CDT", -300),
    TimezoneOption("Eastern Standard Time", "EST", -300),
    TimezoneOption("Eastern Daylight Time", "EDT", -240),
    TimezoneOption("Atlantic Standard Time", "AST", -240),
    TimezoneOption("Atlantic Daylight Time", "ADT", -180),
    TimezoneOption("Alaska Standard Time", "AKST", -540),
    TimezoneOption("Alaska Daylight Time", "AKDT", -480),
    TimezoneOption("Hawaii-Aleutian Standard Time", "HST", -600),
    TimezoneOption("Greenwich Mean Time", "GMT", 0),
    TimezoneOption("British Summer Time", "BST", 60),
    TimezoneOption("Central European Time", "CET", 60),
    TimezoneOption("Central European Summer Time", "CEST", 120),
    TimezoneOption("Eastern European Time", "EET", 120),
    TimezoneOption("Eastern European Summer Time", "EEST", 180),
    TimezoneOption("India Standard Time", "IST", 330),
    TimezoneOption("China Standard Time", "CST", 480),
    TimezoneOption("Japan Standard Time", "JST", 540),
    TimezoneOption("Australian Eastern Standard Time", "AEST", 600),
    TimezoneOption("Australian Eastern Daylight Time", "AEDT", 660),
    TimezoneOption("International Date Line West", "IDLW", -720),
    TimezoneOption("Niue Time", "NUT", -660),
    TimezoneOption("Samoa Standard Time (American Samoa)", "SST", -660),
    TimezoneOption("Marquesas Time", "MART", -570),
    TimezoneOption("Hawaii-Aleutian Daylight Time", "HDT", -540),
    TimezoneOption("Newfoundland Standard Time", "NST", -210),
    TimezoneOption("Brasilia Time", "BRT", -180),
    TimezoneOption("Argentina Standard Time", "ART", -180),
    TimezoneOption("Newfoundland Daylight Time", "NDT", -150),
    TimezoneOption("Fernando de Noronha Time", "FNT", -120),
    TimezoneOption("Cape Verde Time", "CVT", -60),
    TimezoneOption("Azores Standard Time", "AZOT", -60),
    TimezoneOption("Irish Standard Time", "IST", 60),
    TimezoneOption("West Africa Time", "WAT", 60),
    TimezoneOption("Central Africa Time", "CAT", 120),
    TimezoneOption("South Africa Standard Time", "SAST", 120),
    TimezoneOption("Israel Standard Time", "IST", 120),
    TimezoneOption("Israel Daylight Time", "IDT", 180),
    TimezoneOption("Moscow Time", "MSK", 180),
    TimezoneOption("East Africa Time", "EAT", 180),
    TimezoneOption("Iran Standard Time", "IRST", 210),
    TimezoneOption("Gulf Standard Time", "GST", 240),
    TimezoneOption("Samara Time", "SAMT", 240),
    TimezoneOption("Afghanistan Time", "AFT", 270),
    TimezoneOption("Pakistan Standard Time", "PKT", 300),
    TimezoneOption("Yekaterinburg Time", "YEKT", 300),
    TimezoneOption("Nepal Time", "NPT", 345),
    TimezoneOption("Bangladesh Standard Time", "BST", 360),
    TimezoneOption("Omsk Time", "OMST", 360),
    TimezoneOption("Myanmar Time", "MMT", 390),
    TimezoneOption("Indochina Time", "ICT", 420),
    TimezoneOption("Krasnoyarsk Time", "KRAT", 420),
    TimezoneOption("Australian Western Standard Time", "AWST", 480),
    TimezoneOption("Philippine Standard Time", "PHT", 480),
    TimezoneOption("Singapore Time", "SGT", 480),
    TimezoneOption("Australian Central Western Standard Time", "ACWST", 525),
    TimezoneOption("Korea Standard Time", "KST", 540),
    TimezoneOption("Australian Central Standard Time", "ACST", 570),
    TimezoneOption("Vladivostok Time", "VLAT", 600),
    TimezoneOption("Australian Central Daylight Time", "ACDT", 630),
    TimezoneOption("Lord Howe Standard Time", "LHST", 630),
    TimezoneOption("Lord Howe Daylight Time", "LHDT", 660),
    TimezoneOption("Solomon Islands Time", "SBT", 660),
    TimezoneOption("New Zealand Standard Time", "NZST", 720),
    TimezoneOption("Fiji Time", "FJT", 720),
    TimezoneOption("Chatham Standard Time", "CHAST", 765),
    TimezoneOption("New Zealand Daylight Time", "NZDT", 780),
    TimezoneOption("Tonga Time", "TOT", 780),
    TimezoneOption("Chatham Daylight Time", "CHADT", 825),
    TimezoneOption("Line Islands Time", "LINT", 840),
)

TIMEZONE_VALUES = frozenset(zone.value for zone in TIMEZONES)


def search_timezones(current: str) -> list[TimezoneOption]:
    """Rank exact matches before prefixes and substrings, up to Discord's limit."""
    query = current.strip().casefold().replace("±", "+")
    partial = query
    offset = re.fullmatch(r"(?:utc\s*)?([+-])(\d{1,2})(:\d{0,2})?", query)
    if offset:
        sign, hours, minutes = offset.groups()
        partial = f"utc{sign}{hours}{minutes or ''}"
        query = f"utc{sign}{hours.zfill(2)}{minutes or ''}"

    matches = []
    for zone in TIMEZONES:
        fields = (
            zone.abbreviation.casefold(),
            zone.name.casefold(),
            zone.offset.casefold().replace("±", "+"),
        )
        if query in fields:
            rank = 0
        elif any(field.startswith(query) for field in fields):
            rank = 1
        elif any(partial in field for field in fields):
            rank = 2
        else:
            continue
        matches.append((rank, zone))
    return [zone for _, zone in sorted(matches, key=lambda pair: pair[0])[:25]]
