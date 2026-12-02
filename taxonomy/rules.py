"""Subject-area rules for Pennsylvania General Assembly bills.

Four signals, each a small table, none of them trained on anything:
  1. the Consolidated Statutes TITLE a bill amends, keyed on the title NUMBER ("Title 75 (Vehicles)");
  2. a NAMED ACT the bill amends ("known as the Public School Code of 1949");
  3. patterns in the title;
  4. the committee the bill was referred to.

Areas are the ids in shared_areas.csv, the same list phl-council-data uses. `city_property` is not used here: it is
the city's own property and contracts, and procurement RULES belong to govt_ethics.

WEAK titles and acts are catch-alls that cover many subjects (Municipalities Generally, State Government, the
Administrative Code). They get one vote instead of three, so a zoning bill under Title 53 lands in housing, not
government. Every table is checked by tests/test_taxonomy.py: each rule must fire on at least one real bill title
kept in tests/fixtures.
"""
import re

# ---- 1. statute titles, by number. (area, weight). The name is checked, never trusted: see TITLE_NAMES.
STRONG, WEAK = 3, 1
TITLE_AREA = {
    1: ("govt_ethics", WEAK), 2: ("govt_ethics", WEAK), 14: ("govt_ethics", WEAK), 29: ("govt_ethics", WEAK),
    38: ("ceremonial", STRONG), 43: ("labor", STRONG), 73: ("govt_ethics", STRONG), 76: ("business_econ", WEAK), 3: ("env_energy", STRONG), 4: ("business_econ", STRONG),
    5: ("parks_arts", STRONG), 7: ("tax_budget", STRONG), 8: ("govt_ethics", STRONG), 9: ("health_human", WEAK),
    10: ("health_human", STRONG), 11: ("govt_ethics", STRONG), 12: ("business_econ", STRONG),
    13: ("business_econ", STRONG), 15: ("business_econ", STRONG), 16: ("govt_ethics", STRONG),
    17: ("tax_budget", STRONG), 18: ("safety_justice", STRONG), 20: ("safety_justice", WEAK),
    22: ("safety_justice", STRONG), 23: ("health_human", STRONG), 24: ("education", STRONG),
    25: ("govt_ethics", STRONG), 26: ("housing_land", STRONG), 27: ("env_energy", STRONG),
    30: ("env_energy", STRONG), 32: ("env_energy", STRONG), 34: ("env_energy", STRONG),
    35: ("health_human", STRONG), 37: ("parks_arts", STRONG), 40: ("tax_budget", STRONG),
    42: ("safety_justice", STRONG), 44: ("safety_justice", STRONG), 45: ("govt_ethics", WEAK),
    46: ("govt_ethics", STRONG), 48: ("housing_land", STRONG), 50: ("health_human", STRONG),
    51: ("safety_justice", STRONG), 53: ("govt_ethics", WEAK), 54: ("govt_ethics", WEAK),
    57: ("govt_ethics", WEAK), 58: ("env_energy", STRONG), 61: ("safety_justice", STRONG),
    62: ("govt_ethics", STRONG), 63: ("business_econ", STRONG), 64: ("govt_ethics", STRONG),
    65: ("govt_ethics", STRONG), 66: ("env_energy", STRONG), 68: ("housing_land", STRONG),
    67: ("health_human", STRONG), 71: ("govt_ethics", WEAK), 72: ("tax_budget", STRONG), 74: ("transport", STRONG), 75: ("transport", STRONG),
}
# The name the legislature prints after each number, lower-cased, matched loosely (the Title 18 and 42 names
# are spelled several ways in the source). A bill whose parenthetical does not start with the expected words is
# refused, not guessed: a number reused for another title would otherwise be classified silently.
TITLE_NAMES = {
    1: "general", 2: "administrative", 14: "community", 29: "federal", 38: "holiday", 43: "labor", 67: "public welfare",
    73: "township", 76: "weights", 3: "agric", 4: "amusement", 5: "athletic", 7: "bank", 8: "borough", 9: "burial",
    10: "charit", 11: "cities", 12: "commerce", 13: "commercial", 15: "corporation", 16: "counties", 17: "credit",
    18: "crime", 20: "decedent", 22: "detective", 23: "domestic", 24: "education", 25: "election", 26: "eminent",
    27: "environmental", 30: "fish", 32: "forest", 34: "game", 35: "health", 37: "historical", 40: "insurance",
    42: "judiciary", 44: "law and justice", 45: "legal notice", 46: "legislature", 48: "lodging", 50: "mental",
    51: "military", 53: "municipalities", 54: "names", 57: "notaries", 58: "oil", 61: "penal|prison",
    62: "procurement", 63: "profession", 64: "public authorities", 65: "public officer", 66: "public utilities",
    68: "real and personal", 71: "state government", 72: "taxation", 74: "transportation", 75: "vehicles",
}

# Known typos in the legislature's own text: (number, name as printed, lower-cased) -> accepted. The number is trusted
# and the name is the error. One line per bill, with what it is, so nobody adds one without looking.
TITLE_NAME_ERRORS = {
    (35, "municipalities generally"),  # HB 602 (2025): opioid stewardship; Title 35 is Health and Safety, 53 is Municipalities
}

# ---- 2. named acts: (regex over the act's name, area, weight)
ACT_RULES = [
    (r"public school code", "education", STRONG), (r"tax reform code|taxpayer relief|local tax enabling|local economic revitalization tax assistance",
     "tax_budget", STRONG), (r"fiscal code", "tax_budget", WEAK), (r"liquor code|unfair trade practices|state lottery|small games of chance|telemarketer",
     "business_econ", STRONG), (r"administrative code of 1929", "govt_ethics", WEAK),
    (r"election code|right.to.know|public official compensation|\bcounty code|class county code|township code|"
     r"borough code|city code|city home rule", "govt_ethics", STRONG),
    (r"insurance (?:company|department) law|insurance department act|unfair insurance", "tax_budget", STRONG),
    # the Human Services Code is the Public Welfare Code's current name
    (r"public welfare code|human services code|mcare|medical care availability|health care facilities|pharmacy act|"
     r"medical practice act|nursing law|tobacco settlement|human relations act", "health_human", STRONG),
    (r"controlled substance|dog law", "safety_justice", STRONG),
    (r"unemployment compensation|prevailing wage|minimum wage|workers.? compensation", "labor", STRONG),
    (r"construction code|municipalities planning code|landlord and tenant|housing finance agency",
     "housing_land", STRONG),
    (r"oil and gas act|conservation and natural resources|municipal waste|agricultural area security",
     "env_energy", STRONG),
]

# ---- 3. title patterns (regex, area). Two votes each, at most two distinct areas count.
# A short word gets a \b on each side it needs, so it cannot fire inside a longer word: `mental` in governmental,
# `rent` in current, `road` in broad, `rail` in trail, `wage` in sewage, `labor` in laboratory, `traffic` in
# trafficking, `park` in parking, `tenant` in lieutenant, `transit` in transition, `wind` in window.
TITLE_RULES = [
    (r"zoning|dwelling|multi-?family|housing|homeowner|\btenant|landlord|planned residential|"
     r"\brent(?:s|al|als)?\b|eviction|construction code", "housing_land"),
    (r"\bvehicle|\bmotor|highway|\broad(?:s|way|ways)?\b|\bbridge|\btransit\b|speed camera|automated speed|\bparking|"
     r"bicycle|\brail(?:s|road|roads|way|ways)?\b|aviation|\bdriver|\btraffic\b", "transport"),
    (r"\btax|budget|appropriat|revenue|fiscal|\bbonds?\b|\bdebt", "tax_budget"),
    (r"school|student|teacher|college|universit|education", "education"),
    (r"health|hospital|medical|medicaid|nursing|pharmac|\bmental(?:ly)?\b|disabilit|child care|welfare|human services|"
     r"opioid|prescription", "health_human"),
    (r"police|firearm|\bguns?\b|crime|criminal|prison|sentenc|\bcourts?\b|judicial|emergency|fire compan|ambulance|"
     r"victim|veteran|counterdrug|controlled substance|trafficking", "safety_justice"),
    (r"energy|gas well|natural gas|electric|utility|utilities|water|sewer|environment|pollution|climate|waste|"
     r"recycl|solar|\bwind\b|agricultur|\bfarm|\bfish|game commission", "env_energy"),
    (r"\bwages?\b|\blabor\b|employ|worker|pension|retirement|unemployment|collective bargaining", "labor"),
    (r"licens|business|commerce|consumer|insurance|banking|gaming|gambling|liquor|cannabis|marijuana|corporation|"
     r"professional", "business_econ"),
    (r"election|voter|ballot|\bethic|lobby|public official|open records|right.to.know|government|municipalit|"
     r"township|borough|county|constitution|redistrict", "govt_ethics"),
    (r"\bparks?\b|recreation|\barts\b|museum|historic|\bsports?\b|tourism|library", "parks_arts"),
]

# ---- 4. committees: (regex over the committee name, area). One vote each, distinct areas only.
# POOLED committees take bills for procedural or money reasons and say nothing about the subject: ignored.
POOLED = re.compile(r"^(?:appropriations|rules(?: and executive nominations)?|intergovernmental operations)$", re.I)
COMMITTEE_RULES = [
    (r"housing|urban affairs", "housing_land"), (r"local government", "govt_ethics"), (r"transportation", "transport"),
    (r"energy|environmental|game|fisheries|agriculture|communications and technology", "env_energy"),
    (r"health|human services|aging|children|youth", "health_human"), (r"education", "education"),
    (r"judiciary|law and justice|veterans|emergency", "safety_justice"), (r"labor", "labor"),
    (r"banking|insurance|^finance$", "tax_budget"),
    (r"commerce|consumer|professional licensure|liquor|gaming|community, economic|economic", "business_econ"),
    (r"state government|elections", "govt_ethics"), (r"tourism|recreational|arts|cultural", "parks_arts"),
]

# ---- 5. honors: a resolution that only recognizes people, days or groups has no policy content (shared_areas.csv:
# ceremonial). HONOR_VOTES is more than title words (two areas, two votes each) and committees can add together,
# so it decides. At three votes a policy word plus a committee tied it and the tie went to the area listed first:
# an audit found 290 of 5,730 honors landed in a policy area.
HONOR_VOTES = 9
HONOR = re.compile(
    r"^(?:a |an )?(?:concurrent |joint )?resolution (?:recognizing|honoring|congratulating|commending|designating|"
    r"observing|memorializing|paying tribute|expressing (?:sincere )?(?:gratitude|condolences|thanks))"
    r"|\bin honor of\b|\bin memory of\b", re.I)

# ---- 6. words that name WHO is asked to act, not what the bill is about. Removed before the title patterns run.
ACTORS = re.compile(
    r"legislative budget and finance committee|joint state government commission|legislative reference bureau|"
    r"committee on rules|legislative data processing committee|\bauditor general\b|independent fiscal office", re.I)
# a constitutional amendment is about how government works, whatever it amends: one vote for govt_ethics
CONSTITUTION = re.compile(r"amendments? to the constitution", re.I)
