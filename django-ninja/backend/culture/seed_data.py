"""Starter batch for seed_culture_people (researched Dec 30, 2026).

Do not invent people, facts, or follower counts — keep sources exact.
"""

from __future__ import annotations

from datetime import date

from culture.models import Person, PersonSocialAccount

FOLLOWER_AS_OF = date(2026, 12, 30)

# Each entry: person fields + optional social_accounts list.
STARTER_PEOPLE: list[dict] = [
    {
        "seed_key": "lizzie-borden",
        "name": "Lizzie Borden",
        "slug": "lizzie-borden",
        "category": Person.Category.FAMOUS,
        "known_for": "Central figure of the 1892 Borden murder case and trial",
        "short_bio": (
            "Lizzie Andrew Borden was tried and acquitted for the 1892 axe murders "
            "of her father and stepmother in Fall River. The case remains one of the "
            "best-known American true-crime stories."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": "Born in Fall River, July 19, 1860",
        "years": "b. 1860",
        "sort_order": 10,
        "source_urls": "https://en.wikipedia.org/wiki/Lizzie_Borden",
    },
    {
        "seed_key": "emeril-lagasse",
        "name": "Emeril Lagasse",
        "slug": "emeril-lagasse",
        "category": Person.Category.FAMOUS,
        "known_for": "Chef and TV host",
        "short_bio": (
            "Emeril Lagasse is a chef, restaurateur, and television personality "
            "known for Emeril Live and his New Orleans restaurants."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": (
            "Born in Fall River, Oct 15, 1959; went to Diman Regional Vocational "
            "Technical High School"
        ),
        "years": "b. 1959",
        "sort_order": 20,
        "source_urls": "https://en.wikipedia.org/wiki/Emeril_Lagasse",
    },
    {
        "seed_key": "joe-raposo",
        "name": "Joe Raposo",
        "slug": "joe-raposo",
        "category": Person.Category.FAMOUS,
        "known_for": "Composer, wrote for Sesame Street",
        "short_bio": (
            "Joseph Guilherme Raposo was a composer, songwriter, and pianist best "
            "known for his work on Sesame Street, including 'Bein' Green' and "
            "'C Is for Cookie'."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": "Born in Fall River; Durfee High School graduate",
        "years": "",
        "sort_order": 30,
        "source_urls": "https://en.wikipedia.org/wiki/Joe_Raposo",
    },
    {
        "seed_key": "george-stephanopoulos",
        "name": "George Stephanopoulos",
        "slug": "george-stephanopoulos",
        "category": Person.Category.FAMOUS,
        "known_for": "TV news anchor, former presidential adviser",
        "short_bio": (
            "George Robert Stephanopoulos is a television host and former Democratic "
            "advisor who served in the Clinton White House and later co-anchored "
            "Good Morning America."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": "Born in Fall River, Feb 10, 1961",
        "years": "b. 1961",
        "sort_order": 40,
        "source_urls": "https://en.wikipedia.org/wiki/George_Stephanopoulos",
    },
    {
        "seed_key": "chris-herren",
        "name": "Chris Herren",
        "slug": "chris-herren",
        "category": Person.Category.FAMOUS,
        "known_for": "NBA player (Celtics, Nuggets), addiction-recovery speaker",
        "short_bio": (
            "Christopher Herren is a former NBA guard for the Denver Nuggets and "
            "Boston Celtics who later became a speaker on addiction recovery."
        ),
        "connection": Person.Connection.BORN_AND_RAISED,
        "connection_note": "Born in Fall River; Durfee basketball star",
        "years": "",
        "sort_order": 50,
        "source_urls": (
            "https://en.wikipedia.org/wiki/Chris_Herren\n"
            "https://www.vivafallriver.com/more-fallriverfamous/"
        ),
    },
    {
        "seed_key": "ernest-moniz",
        "name": "Ernest Moniz",
        "slug": "ernest-moniz",
        "category": Person.Category.FAMOUS,
        "known_for": "Physicist, U.S. Secretary of Energy 2013–2017",
        "short_bio": (
            "Ernest Jeffrey Moniz is a nuclear physicist who served as the 13th "
            "U.S. Secretary of Energy under President Obama."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": "Born in Fall River; Durfee High School 1962",
        "years": "",
        "sort_order": 60,
        "source_urls": (
            "https://en.wikipedia.org/wiki/Ernest_Moniz\n"
            "https://www.vivafallriver.com/more-fallriverfamous/"
        ),
    },
    {
        "seed_key": "jerry-remy",
        "name": "Jerry Remy",
        "slug": "jerry-remy",
        "category": Person.Category.FAMOUS,
        "known_for": "Red Sox second baseman and broadcaster",
        "short_bio": (
            "Gerald Peter Remy was a Major League Baseball second baseman and longtime "
            "Boston Red Sox television color commentator."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": (
            "Born in Fall River, Nov 8, 1952; grew up in nearby Somerset"
        ),
        "years": "b. 1952",
        "sort_order": 70,
        "source_urls": (
            "https://en.wikipedia.org/wiki/Jerry_Remy\n"
            "https://www.vivafallriver.com/more-fallriverfamous/"
        ),
    },
    {
        "seed_key": "morton-dean",
        "name": "Morton Dean",
        "slug": "morton-dean",
        "category": Person.Category.FAMOUS,
        "known_for": "TV news correspondent and anchor",
        "short_bio": (
            "Morton Dean is an American television news journalist who worked for "
            "CBS News and ABC News as a correspondent and anchor."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": "Born in Fall River, Aug 22, 1935; Durfee High School",
        "years": "b. 1935",
        "sort_order": 80,
        "source_urls": "https://en.wikipedia.org/wiki/Morton_Dean",
    },
    {
        "seed_key": "bert-patenaude",
        "name": "Bert Patenaude",
        "slug": "bert-patenaude",
        "category": Person.Category.FAMOUS,
        "known_for": (
            "Soccer player, credited with the first World Cup hat-trick (1930)"
        ),
        "short_bio": (
            "Bertrand \"Bert\" Patenaude was an American soccer forward credited "
            "with scoring the first hat-trick in FIFA World Cup history in 1930."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": "Born in Fall River, 1909; played for Fall River F.C.",
        "years": "b. 1909",
        "sort_order": 90,
        "source_urls": (
            "https://en.wikipedia.org/wiki/Bert_Patenaude\n"
            "https://www.vivafallriver.com/more-fallriverfamous/"
        ),
    },
    {
        "seed_key": "billy-gonsalves",
        "name": "Billy Gonsalves",
        "slug": "billy-gonsalves",
        "category": Person.Category.FAMOUS,
        "known_for": "Soccer player, 1930 and 1934 World Cups, Hall of Fame",
        "short_bio": (
            "Adelino \"Billy\" Gonsalves was an American soccer midfielder who "
            "played in the 1930 and 1934 World Cups and is in the National Soccer "
            "Hall of Fame."
        ),
        "connection": Person.Connection.RAISED,
        "connection_note": (
            "Spent his early years in Fall River; played for the Fall River Marksmen"
        ),
        "years": "",
        "sort_order": 100,
        "source_urls": (
            "https://en.wikipedia.org/wiki/Billy_Gonsalves\n"
            "https://www.vivafallriver.com/more-fallriverfamous/"
        ),
    },
    {
        "seed_key": "ej-dionne",
        "name": "E. J. Dionne",
        "slug": "e-j-dionne",
        "category": Person.Category.FAMOUS,
        "known_for": "Washington Post columnist",
        "short_bio": (
            "Eugene Joseph Dionne Jr. is a Washington Post columnist, Brookings "
            "Institution senior fellow, and commentator on American politics and "
            "religion."
        ),
        "connection": Person.Connection.RAISED,
        "connection_note": "Born in Boston, raised in Fall River",
        "years": "",
        "sort_order": 110,
        "source_urls": (
            "https://en.wikipedia.org/wiki/E._J._Dionne\n"
            "https://www.vivafallriver.com/more-fallriverfamous/"
        ),
    },
    {
        "seed_key": "david-leite",
        "name": "David Leite",
        "slug": "david-leite",
        "category": Person.Category.FAMOUS,
        "known_for": "Food writer, founder of Leite's Culinaria",
        "short_bio": (
            "David Leite is a food writer, memoirist, and founder of the James "
            "Beard Award–winning site Leite's Culinaria."
        ),
        "connection": Person.Connection.BORN,
        "connection_note": "Born in Fall River, 1960; raised in Swansea",
        "years": "b. 1960",
        "sort_order": 120,
        "source_urls": (
            "https://en.wikipedia.org/wiki/David_Leite\n"
            "https://www.vivafallriver.com/more-fallriverfamous/"
        ),
    },
    {
        "seed_key": "wendy-moniz",
        "name": "Wendy Moniz",
        "slug": "wendy-moniz",
        "category": Person.Category.FAMOUS,
        "known_for": "Actress (Yellowstone, Guiding Light)",
        "short_bio": (
            "Wendy Moniz is an actress known for roles on Guiding Light, The "
            "Guardian, and Yellowstone."
        ),
        "connection": Person.Connection.LIVED,
        "connection_note": (
            "Born in Kansas City; moved to Fall River, Durfee High School class of 1987"
        ),
        "years": "",
        "sort_order": 130,
        "source_urls": (
            "https://wbsm.com/fall-river-yellowstone-connection-wendy-moniz/\n"
            "https://en.wikipedia.org/wiki/Wendy_Moniz"
        ),
    },
    {
        "seed_key": "humberto-sousa-medeiros",
        "name": "Humberto Sousa Medeiros",
        "slug": "humberto-sousa-medeiros",
        "category": Person.Category.FAMOUS,
        "known_for": "Cardinal, Archbishop of Boston",
        "short_bio": (
            "Humberto Sousa Medeiros was a Catholic cardinal who served as "
            "Archbishop of Boston from 1970 until his death in 1983."
        ),
        "connection": Person.Connection.LIVED,
        "connection_note": (
            "Family settled in Fall River in 1931; Durfee High School 1937"
        ),
        "years": "",
        "sort_order": 140,
        "source_urls": "https://en.wikipedia.org/wiki/Humberto_Sousa_Medeiros",
    },
    {
        "seed_key": "bryan-bryguy-ferreira",
        "name": 'Bryan "BryGuy" Ferreira',
        "slug": "bryan-bryguy-ferreira",
        "category": Person.Category.INFLUENCER,
        "known_for": "Office-life comedy",
        "short_bio": (
            "Bryan \"BryGuy\" Ferreira is a Fall River native known for office-life "
            "comedy videos on TikTok."
        ),
        "connection": Person.Connection.OTHER,
        "connection_note": 'Source describes him as a "Fall River native"',
        "years": "",
        "sort_order": 200,
        "source_urls": (
            "https://www.southcoasttoday.com/story/entertainment/2025/01/17/"
            "tiktok-ban-in-us-new-bedford-area-influencers-respond/77776437007/\n"
            "https://wbsm.com/bryan-ferreira-fall-river-viral-tiktok/\n"
            "https://www.tiktok.com/@bryguyferreira"
        ),
        "social_accounts": [
            {
                "platform": PersonSocialAccount.Platform.TIKTOK,
                "handle": "@bryguyferreira",
                "url": "https://www.tiktok.com/@bryguyferreira",
                "follower_count": 1_600_000,
                "follower_count_as_of": FOLLOWER_AS_OF,
                "sort_order": 0,
            }
        ],
    },
    {
        "seed_key": "yaboi-loco",
        "name": "YaBoi LoCo (Chris Aguiar)",
        "slug": "yaboi-loco",
        "category": Person.Category.INFLUENCER,
        "known_for": "Rapper, promoter and content creator",
        "short_bio": (
            "Chris Aguiar, known as YaBoi LoCo, is a Fall River rapper, promoter, "
            "and content creator."
        ),
        "connection": Person.Connection.BORN_AND_RAISED,
        "connection_note": "Born and raised in Fall River",
        "years": "",
        "sort_order": 210,
        "source_urls": (
            "https://fun107.com/fall-river-yaboi-loco-bubba-sparxxx/\n"
            "https://www.tiktok.com/@yaboi_loco"
        ),
        "social_accounts": [
            {
                "platform": PersonSocialAccount.Platform.TIKTOK,
                "handle": "@yaboi_loco",
                "url": "https://www.tiktok.com/@yaboi_loco",
                "follower_count": 11_200,
                "follower_count_as_of": FOLLOWER_AS_OF,
                "sort_order": 0,
            }
        ],
    },
    {
        "seed_key": "amiah-rondon",
        "name": "Amiah Rondon",
        "slug": "amiah-rondon",
        "category": Person.Category.INFLUENCER,
        "known_for": "Positivity and ASL (sign language) videos, dancer",
        "short_bio": (
            "Amiah Rondon creates positivity and American Sign Language videos "
            "and dance content on TikTok."
        ),
        "connection": Person.Connection.OTHER,
        "connection_note": 'Source refers to "Fall River\'s Amiah Rondon"',
        "years": "",
        "sort_order": 220,
        "source_urls": (
            "https://wbsm.com/fall-river-tik-tok-sign-language-amiah-rondon/\n"
            "https://www.tiktok.com/@amiahrondon"
        ),
        "social_accounts": [
            {
                "platform": PersonSocialAccount.Platform.TIKTOK,
                "handle": "@amiahrondon",
                "url": "https://www.tiktok.com/@amiahrondon",
                "follower_count": 25_500,
                "follower_count_as_of": FOLLOWER_AS_OF,
                "sort_order": 0,
            }
        ],
    },
]
