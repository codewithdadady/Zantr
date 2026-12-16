"""Search targets.

These words tell the software what to look for. They are not claims about Dan Zanger: a target with nothing linked
to it is shown on the site as "not found in the archive". New topics found in the newsletters are added next to these.
The patterns only find wording. They never create a trade, a rule or a lesson.
"""

from __future__ import annotations

import re
import sqlite3

from .util import slugify

# kind -> [(name, pattern or None)]
SEEDS: dict[str, list[tuple[str, str | None]]] = {
    "setup": [
        ("Cup and handle", r"cups?[- ]*(?:(?:and|with|&|n|w/?)[- ]*(?:a[- ]+)?)?handles?|handle (?:area|portion)"),
        ("Flat base", r"flat[- ]bas(?:e|es|ing)"),
        ("Double bottom", r"double[- ]bottoms?"),
        ("High tight flag", r"high[, -]+(?:and[- ]+)?tight[, -]+flags?|power flags?"),
        ("Flag", r"(?:bull(?:ish)?|bear(?:ish)?)[- ]flags?|flag(?:s|ging)? (?:pattern|formation)s?|flagging"),
        ("Pennant", r"pennants?"),
        ("Ascending triangle", r"ascending triangles?"),
        ("Descending triangle", r"descending triangles?"),
        ("Symmetrical triangle", r"symmetrical triangles?|coil(?:ing)? (?:pattern|triangle)"),
        ("Wedge", r"(?:rising|falling|descending|ascending)?[- ]?wedges?"),
        ("Channel", r"(?:descending|ascending|down|up|rising|falling|trend|parallel)[- ]channels?|channel(?:s| pattern| breakout)"),
        ("Head and shoulders", r"(?:inverse |inverted |reverse )?head[- ](?:and|&|n)[- ]shoulders?"),
        ("Parabolic move", r"parabolic(?:s|ally)?(?: curves?| arcs?| runs?)?"),
        ("Breakout", r"break[- ]?outs?|br(?:eak|oke|eaks|eaking|oken)[- ]out"),
        ("Tight consolidation", r"tight (?:consolidation|range|base|trading range|action)s?|tightly|tightening"),
        ("Base", r"(?:\w+[- ])?bases? (?:building|formation|pattern)|basing|new bases?|(?:long|solid|wide|sloppy|proper|sound) bases?"),
        ("Pullback", r"pull(?:s|ed|ing)?[- ]?backs?|retest(?:s|ed|ing)?"),
        ("Gap up", r"gap(?:s|ped|ping)?[- ]ups?|breakaway gaps?"),
        ("Continuation pattern", r"continuation (?:pattern|move|base)s?"),
        ("Double top", r"double[- ]tops?"),
    ],
    "indicator": [
        ("Volume", r"volumes?"),
        ("Relative strength", r"relative strength|rs (?:line|rating|rank)"),
        ("Moving averages", r"moving[- ]averages?|\d{1,3}[- ]?(?:day|dma|ma|ema|sma|week)\b(?: (?:moving )?averages?| line| ma)?(?=[^a-z]|$)"),
        ("50-day average", r"(?:50|fifty)[- ]?(?:day|dma)(?: (?:moving )?average| line| ma)?"),
        ("200-day average", r"200[- ]?(?:day|dma)(?: (?:moving )?average| line| ma)?"),
        ("Trend lines", r"trend[- ]?lines?"),
        ("Support", r"support (?:level|line|area|zone|at|around|near)|(?:key|major|strong|critical) support"),
        ("Resistance", r"(?:overhead )?resistance|overhead supply"),
        ("Stochastics", r"stochastics?"),
        ("MACD", r"macd"),
        ("Tape reading", r"tape reading|read(?:ing)? the tape|time and sales|level (?:ii|2)\b"),
        ("Reversal candles", r"(?:key |outside |inside )?reversal (?:day|candle|bar)s?|outside days?"),
    ],
    "method": [
        ("Stock selection", r"stock (?:selection|picking|screen\w*)|(?:scan|screen)(?:s|ned|ning)? (?:for|of|through)|which stocks?"),
        ("Fundamentals", r"fundamentals?|earnings (?:growth|per share|estimates?|surprise)|p/?e ratios?|sales growth|revenue growth|\beps\b|profit margins?"),
        ("Float and ownership", r"(?:small |low |thin |tight )?float|shares outstanding|insider (?:buying|ownership|selling)"),
        ("Entries", r"buy(?:ing)? points?|pivot(?: point| area| price)?s?|entry points?|entries|(?:buy|buying) (?:on|at|into|the) (?:the )?(?:breakout|break)"),
        ("Stop losses", r"stop[- ]?loss(?:es)?|(?:tight|mental|trailing|protective|hard|sell|your|my|loose) stops?|stopped out|stops? (?:at|under|below|just)"),
        ("Position sizing", r"position siz(?:e|es|ing)|size of (?:my|your|the) positions?|(?:full|half|small|large|big|pilot) (?:size |sized )?positions?"),
        ("Risk management", r"risk (?:management|control|reward|/reward|to reward)|manag(?:e|ing) (?:your |my )?risk|risk[- ]reward"),
        ("Adding to winners", r"pyramid(?:ing|ed)?|add(?:ed|ing)? (?:to|more)(?: (?:my|your|a|the|this))?(?: winn\w+| positions?| shares)|averag(?:e|ing) up"),
        ("Averaging down", r"averag(?:e|ing|ed) down"),
        ("Profit taking", r"tak(?:e|ing|en)(?: (?:some|partial|your|my|quick))? profits?|took(?: some| partial)? profits?|lock(?:ed|ing)? in (?:gains|profits?)|sell(?:ing)? into strength"),
        ("Exits", r"exit(?:s|ed|ing)?(?: strategy| point| rule)?s?|sell(?:ing)? (?:signal|rule|point)s?|sold (?:out|all|the rest|my)"),
        ("Portfolio exposure", r"exposure|(?:on |full |off |use |using |heavily )margin(?:ed)?|fully invested|percent invested|% invested"),
        ("Market timing", r"market timing|time the market|trade with the (?:trend|market)|don'?t fight the (?:tape|trend|market)"),
        ("Studying charts", r"stud(?:y|ying|ied) (?:\w+ ){0,4}charts?|chart (?:reading|study|studies|books?)|look(?:ing)? (?:at|through) (?:\w+ ){0,3}charts"),
        ("Short selling", r"short(?:ing| selling| sale|ed| sellers?)\b|go(?:ing)? short"),
        ("Options", r"call options?|put options?|(?:bought|buy|buying|sold) (?:calls|puts)|leaps"),
    ],
    "regime": [
        ("Bull market", r"bull(?:ish)?[- ](?:market|run|phase|cycle)s?|bull market"),
        ("Bear market", r"bear(?:ish)?[- ](?:market|phase|cycle)s?"),
        ("Sideways or choppy market", r"chop(?:py|piness)?\b|side[- ]?ways|range[- ]?bound|trendless|whipsaw\w*|directionless"),
        ("Correction", r"correction(?:s|ary)?|sell[- ]?offs?|pullback in the (?:market|nasdaq|indexes|averages)"),
        ("Market bottom", r"(?:market|nasdaq|major|final|climax|capitulation) (?:bottom|low)s?|bottoming|capitulat\w+|washout"),
        ("Market top", r"(?:market|nasdaq|major|distribution|blow[- ]?off|climax) tops?\b|topping (?:out|process|action|pattern)"),
        ("Rally", r"(?:bear market |relief |oversold |snap[- ]?back |sharp |new )?rall(?:y|ies|ied|ying)|follow[- ]through (?:day|rally)"),
        ("Crash", r"crash(?:es|ed|ing)?|melt[- ]?down|free[- ]?fall"),
    ],
    "market_topic": [
        ("Breadth", r"breadth|advanc(?:e|ers|ing)[/ -]+(?:and |to )?declin(?:e|ers|ing)|a/d line|new (?:52[- ]week )?(?:highs|lows)\b"),
        ("Sector rotation", r"rotat(?:e|es|ed|ing|ion)(?: (?:into|out of|from))?"),
        ("Institutional buying and selling", r"institution(?:s|al)(?: (?:buying|selling|money|investors|support|accumulation))?|mutual funds?|hedge funds?|big money|smart money|program (?:buying|selling|trading)"),
        ("Accumulation", r"accumulat(?:ion|e|ing|ed)"),
        ("Distribution days", r"distribution(?: days?)?"),
        ("Breakout failures", r"fail(?:ed|ing|ure|ures|s)?[- ](?:break[- ]?outs?|at (?:the )?(?:pivot|resistance))|break[- ]?outs? (?:\w+ ){0,3}(?:fail\w*|not (?:working|holding)|reversing|reversed)"),
        ("Market leadership", r"(?:market |true |new |real |old )?leader(?:s|ship)|leading (?:stock|group|sector|industr\w+)s?"),
        ("Interest rates and the Fed", r"\bfed\b|federal reserve|fomc|greenspan|bernanke|yellen|powell|interest rates?|rate (?:cut|hike|increase)s?|quantitative easing|\bqe\b"),
        ("Economy and news", r"\bgdp\b|inflation|unemployment|jobs? report|recession|consumer confidence|oil prices?"),
        ("Liquidity", r"liquidity|margin (?:debt|calls?)"),
        ("Sentiment", r"sentiment|\bvix\b|put[/-]call|fear index|complacen(?:t|cy)|panic"),
        ("Options expiration", r"options? expir\w+|triple witching|quad(?:ruple)? witching"),
    ],
    "psychology": [
        ("Patience", r"patien(?:ce|t|tly)|impatien(?:ce|t)|wait(?:ing)? for (?:the |a )?(?:right|perfect|proper|next)"),
        ("Discipline", r"disciplin(?:e|ed)|undisciplined|stick(?:ing)? to (?:your|my|the) (?:rules|plan)"),
        ("Fear", r"fear(?:s|ful)?|scared|afraid|panick\w*"),
        ("Greed", r"greed(?:y)?"),
        ("Confidence", r"confiden(?:ce|t)(?! (?:index|number|report))"),
        ("Conviction", r"convictions?"),
        ("Emotional control", r"emotion(?:s|al|ally|less)?|stay(?:ing)? calm|keep(?:ing)? (?:your|a) (?:cool|head)"),
        ("Revenge trading", r"revenge|get(?:ting)? (?:it|your money|even|back at)(?: back)?(?: from)? (?:the market|back)"),
        ("Overtrading", r"over[- ]?trad(?:e|ing|ed)|too many (?:trades|positions)|trad(?:e|ing) too much"),
        ("Fear of missing out", r"chas(?:e|es|ed|ing)(?: (?:stocks?|it|them|after))?|miss(?:ed|ing)? (?:out|the (?:boat|move|train))|fomo"),
        ("Accepting losses", r"(?:cut|cutting|take|taking|accept\w*|keep|keeping) (?:your |my |the |a )?(?:small |quick )?loss(?:es)?(?: (?:short|small|quickly))?"),
        ("Winning streaks", r"(?:winning|hot) streaks?|on a roll"),
        ("Losing streaks", r"(?:losing|cold) streaks?|string of losses"),
        ("Consistency", r"consisten(?:cy|t|tly)"),
        ("Learning from mistakes", r"mistakes?|learn(?:ed|ing)? (?:the hard way|from|my lesson)|lessons? (?:learned|from)"),
        ("Uncertainty", r"uncertain(?:ty)?|nobody knows|no one knows|i (?:don'?t|do not) know"),
        ("Hope and denial", r"\bhop(?:e|ing) (?:it|that|for|and)|denial|in love with (?:a|your|the) stock|marr(?:y|ied) (?:to )?(?:a|your) stock"),
        ("Ego", r"\bego\b|humbl(?:e|ed|ing)|arrogan\w+"),
    ],
    "cash": [
        ("Sitting in cash", r"(?:in|all|mostly|heavily|heavy|100% |to |raise|raised|raising|holding|sit(?:ting)? (?:in|on)|% |percent )\s*cash\b"),
        ("Cash as a position", r"cash is (?:a position|king|trash)|cash position"),
        ("When not to trade", r"stand(?:ing)? aside|sid(?:e|ing)[- ]?lines?|sit(?:ting)? (?:on (?:your|my) hands|tight|out|this out|it out)|stay(?:ing)? (?:out|away|on the sidelines)|don'?t (?:trade|buy anything)|no (?:new )?(?:trades|buys|positions)|nothing to (?:do|buy)|time to (?:rest|go fishing)|take (?:a|some) (?:break|time off|vacation)"),
        ("Protecting capital", r"(?:protect|preserv|conserv)(?:e|ing|ation)(?: of)? (?:\w+ )?(?:capital|cash|money|gains|profits)|live to (?:trade|fight)"),
        ("Reducing exposure", r"light(?:en|ening|ened)(?: up)?|off margin|reduc(?:e|ed|ing) (?:\w+ )?(?:exposure|positions?|size|margin)|scal(?:e|ing) back|cut(?:ting)? back"),
        ("Surviving bear markets", r"surviv(?:e|ed|ing|al)"),
        ("Waiting for the next opportunity", r"wait(?:ing)? (?:for|until|on) (?:\w+ ){0,4}(?:bases?|set[- ]?ups?|market|opportunit\w+|patterns?|leaders?|breakouts?)|next (?:bull|big|great|good) (?:market|move|run|opportunity)"),
        ("Avoiding low-quality setups", r"(?:sloppy|poor|low[- ]quality|faulty|weak|bad) (?:bases?|patterns?|set[- ]?ups?|charts?|stocks?)"),
        ("Preserving mental capital", r"mental (?:capital|energy|health|toll)|burn(?:ed|t)?[- ]?out|stress(?:ful|ed)?"),
        ("Getting back in", r"(?:get(?:ting)?|got|jump(?:ing)?|step(?:ping)?) back in(?:to)?|put(?:ting)? (?:\w+ )?(?:money|cash|capital) (?:back )?to work|green light|all clear"),
    ],
    "lesson": [(n, None) for n in (
        "Trading tips", "Chart reading", "Breakouts", "Stock selection", "Entries", "Exits", "Risk management", "Position sizing",
        "Market timing", "Portfolio management", "Psychology", "Mistakes to avoid", "How to improve", "How to survive",
        "Becoming consistently profitable", "How to study charts", "Learning from past trades")],
    "decision": [(n, None) for n in (
        "Discovering stocks", "Spotting leaders", "What attracts him", "Confirming or rejecting a setup", "Entry timing", "Stop placement",
        "Position size", "Adding to winners", "Cutting losers", "Taking partial profits", "Exiting completely", "Failed breakouts",
        "Extended stocks", "Managing open positions", "Uncertainty", "Not trading")],
    "sector": [
        ("Semiconductors", r"semi[- ]?conductors?|\bsemis?\b|chip (?:stocks?|makers?|sector)"),
        ("Internet", r"internets?(?: stocks?| sector)?|dot[- ]?coms?"),
        ("Software", r"software"),
        ("Biotechnology", r"bio[- ]?tech(?:s|nology)?|genomics?"),
        ("Pharmaceuticals and health care", r"pharmaceuticals?|drug stocks?|health ?care|medical (?:stocks?|devices?)"),
        ("Telecommunications", r"telecom(?:s|munications?)?|fiber optics?|networkers?|networking stocks?|optical"),
        ("Energy", r"oil (?:stocks?|service|drillers?|sector|patch|related|names?)|energy (?:stocks?|sector|related|names?|plays?|etfs?)|natural gas|coal stocks?|oils\b|drillers?\b"),
        ("Solar and alternative energy", r"solars?(?: stocks?| sector)?|alternative energy|ethanol|fuel cells?"),
        ("Gold and precious metals", r"gold(?: and silver)? (?:stocks?|miners?|shares|etfs?|names?|related)|golds\b|precious metals?(?: stocks?| etfs?| sector| names?)?|silver (?:stocks?|miners?|etfs?)"),
        ("Steel, metals and mining", r"steel(?:s| stocks?)?|copper stocks?|(?<!precious )metals?(?: and mining| stocks?| sector)|mining stocks?"),
        ("Fertilizers and agriculture", r"fertili[sz]ers?(?: stocks?| group| sector)?|agricultur\w+(?: stocks?| sector| group)?|\bag(?:ri)? (?:stocks?|plays?|names?|related)|potash"),
        ("Homebuilders and housing", r"home[- ]?builders?|housing (?:stocks?|sector|market)"),
        ("Banks and financials", r"bank(?:s|ing) (?:stocks?|sector|index)?|financials?(?: stocks?| sector)?|brokers?(?:age)? (?:stocks?|index)"),
        ("Retail and restaurants", r"retail(?:ers?|ing)?(?: stocks?| sector| names?)?|restaurants?(?: stocks?)?"),
        ("Transportation", r"transport(?:s|ation)(?: (?:index|stocks?|average))?|airlines?|railroads?|shipp(?:ers?|ing stocks?)"),
        ("Industrials and defense", r"defen[cs]e stocks?|aerospace|industrials?(?: stocks?)?|machinery stocks?"),
        ("China stocks", r"chinese (?:stocks?|internets?)|china (?:stocks?|plays?|names?)"),
    ],
    "industry": [],
    "theme": [],
}

INDEX_SYMBOLS = {
    "COMP", "COMPX", "COMPQ", "IXIC", "NDX", "SPX", "SPY", "DJIA", "DJI", "DIA", "QQQ", "QQQQ", "RUT", "IWM", "SOX", "OEX", "NYA", "VIX",
    "TRAN", "DJT", "BTK", "XBD", "BKX", "HMO", "DRG", "OSX", "XAU", "HGX", "SMH", "MDY", "SMHX",
    # names he gives the charts of indexes: OTC is the NASDAQ, OSC and MC are his oscillators
    "OTC", "OTCD", "OSC", "MC", "NAS", "NASDAQ", "SP", "ES", "SHANG", "ADLINE", "NASOSC", "NASSUM", "NASSTO", "MCCNYSE", "MIB", "DAX", "FTSE", "NIKKEI", "HSI", "TNX", "TYX",
    "ESIG", "ESIGNAL", "HUGEDAY", "OIHSPX", "VXN", "NYSE", "DOW", "CRB", "DXY", "WTIC", "XOI", "GSO", "IIX", "NBI", "UTIL", "SML", "MID",
}


def is_index(symbol: str) -> bool:
    """"SPX87" and "OTC2" are charts of an index too: the number says which year or which of two charts."""
    return symbol in INDEX_SYMBOLS or symbol.rstrip("0123456789") in INDEX_SYMBOLS
# What a reader answers when he sold "most of my positions" and no stock is named, and other words that never stand for one.
NO_STOCK = {
    "MARKET", "STOCK", "STOCKS", "SHORTS", "LONGS", "CASH", "LEADERS", "LEADING", "MOMENTUM", "HOUSING", "REIT", "REITS", "BIOTECH", "BIOTECHS", "MORTGAGE", "OIL", "GOLD", "SILVER", "CHINA", "EV", "EVS", "ETF", "ETFS", "PORT",
    "PORTFOLI", "POSITION", "POSITIO", "MOST", "MANY", "SEVERAL", "OTHERS", "CHAT", "ROOM", "INDEX", "INDEXES", "CHINESE", "TECH", "SEMIS", "CHIPS", "INTERNET", "ENERGY", "VARIOUS", "UNKNOWN", "NONE", "ALL", "MODEL", "TBA", "AM", "PM", "EST", "PST", "EDT",
    "PDT", "US", "USA", "CEO", "CFO", "IPO", "NASDAQ", "NYSE", "AMEX", "DOW", "DJIA", "FED", "FOMC", "SEC", "FDA", "ADR", "THE", "AND", "FOR", "NOT", "NEW", "TOP", "BIG", "BUY", "SELL", "HOLD", "LONG", "SHORT", "STOP", "NOTE", "YES", "NO", "OK", "SPX", "OTC", "OSC",
}
# Capitals in brackets or tables that are mostly no stocks.
NOT_SYMBOLS = NO_STOCK | {
    "MODEL", "TBA", "A", "I", "AM", "PM", "EST", "EDT", "PST", "PDT", "ET", "PT", "US", "USA", "UK", "EU", "IBD", "CEO", "CFO", "COO", "IPO", "ETF", "EPS", "PE", "P", "E",
    "RS", "MA", "EMA", "SMA", "DMA", "RSI", "MACD", "ADX", "OBV", "FED", "FOMC", "GDP", "CPI", "PPI", "NYSE", "AMEX", "NASD", "SEC", "FDA", "IRS", "NASDAQ",
    "CNBC", "WSJ", "TV", "PC", "AI", "OK", "FAQ", "PDF", "YTD", "ATH", "HOD", "LOD", "HTF", "DOW", "SP", "TA", "FA", "WOW", "LOL", "NOTE", "BUY", "SELL",
    "HOLD", "LONG", "SHORT", "STOP", "HIGH", "LOW", "VOL", "AVG", "NO", "YES", "THE", "AND", "FOR", "ALL", "NEW", "NOT", "BIG", "TOP", "JAN", "FEB", "MAR",
    "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC", "MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN", "DATE", "PRICE", "SYM", "SYMBOL", "NAME",
    "QE", "ISM", "PMI", "OPEC", "REIT", "SOS", "FYI", "PS", "RE", "TO", "IN", "ON", "AT", "OF", "IT", "IS", "BE", "WE", "IF", "OR", "AS", "BY", "SO", "DO", "GO", "UP",
}


def term_id(kind: str, name: str) -> str:
    return f"{kind}:{slugify(name)}"


def seed(conn: sqlite3.Connection) -> None:
    for kind, items in SEEDS.items():
        for n, (name, _) in enumerate(items):
            conn.execute("INSERT INTO term(id, kind, name, slug, origin, sort) VALUES (?,?,?,?,'seed',?) ON CONFLICT(id) DO NOTHING",
                         (term_id(kind, name), kind, name, slugify(name), n))


def ensure(conn: sqlite3.Connection, kind: str, name: str, origin: str = "archive") -> str:
    """Find a topic by name or add the one the archive just introduced."""
    name = " ".join(name.split()).strip(" .,;:")[:80]
    tid = term_id(kind, name)
    row = conn.execute("SELECT id FROM term WHERE id=? OR (kind=? AND lower(name)=lower(?))", (tid, kind, name)).fetchone()
    if row:
        return row["id"]
    conn.execute("INSERT INTO term(id, kind, name, slug, origin) VALUES (?,?,?,?,?)", (tid, kind, name[:1].upper() + name[1:], slugify(name), origin))
    return tid


def patterns() -> list[tuple[str, re.Pattern]]:
    return [(term_id(kind, name), re.compile(rf"(?<![\w-])(?:{pattern})(?![\w])", re.I))
            for kind, items in SEEDS.items() for name, pattern in items if pattern]
