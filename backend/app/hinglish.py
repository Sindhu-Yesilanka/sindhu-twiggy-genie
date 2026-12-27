"""Map bounded Roman Hindi requests to existing Genie actions. No tool execution here."""
import re

from .genie_policy import Clarify

ALTERNATIVE = "find vegetarian meals instead of paneer"
MARKER = re.compile(
    r"\b(bhai|ke andar|chahiye|dikhao|karo|kar do|isko|mujhe|mere|mera|meri|"
    r"kahan|kitna|haan|han|nahi|nahin|nhi|mat|bina|khana|ki jagah|pehla|pehli|"
    r"doosra|dusra|kuch|teekha|batao|hatao|aur|lagega|waala|wala)\b", re.I)
COMMANDS = {
    "mere cart mein kya hai": "view cart", "cart dikhao": "view cart",
    "total kitna hua": "view cart", "total batao": "view cart",
    "isko hatao": "remove it", "isko kam spicy se replace karo": "swap this for something less spicy",
    "order preview dikhao": "preview my order", "checkout dikhao": "preview my order",
    "order ka preview dikhao": "preview my order",
    "haan order confirm karo": "confirm", "order confirm karo": "confirm",
    "nahi order mat karo": "no", "order mat karo": "no", "nahi": "no",
}
ORDINAL = {"pehla": 0, "pehli": 0, "dusra": 1, "doosra": 1, "teesra": 2,
           "first": 0, "second": 1, "third": 2}


def route(text, state):
    request = " ".join(text.lower().split()).rstrip(".!")
    english = re.fullmatch(r"(?:please )?(?:add |put )?(?:the )?(first|second|third)"
                           r"(?: one| option| dish| item)?(?: (?:in|to) (?:my |the )?cart)?(?: please)?", request)
    if english:
        choices = state.get("choices", [])
        index = ORDINAL[english[1]]
        if index >= len(choices):
            raise Clarify("Which option from the latest results should I add?")
        if not re.match(r"(?:please )?(add|put) ", request):
            raise Clarify(f"Would you like to add {choices[index]['name']}? Say “add the {english[1]} one”.")
        return "add " + choices[index]["id"], None
    if not MARKER.search(text):
        return text, None
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    cmd = " ".join(text.lower().replace(",", " ").split()).rstrip(".!")
    if cmd in COMMANDS:
        return COMMANDS[cmd], None
    query = cmd.rstrip("?").removeprefix("bhai ")
    if query in ("mere cart mein kya hai", "total kitna hua"):
        return "view cart", None
    if cmd in ("mera order cancel karo", "order cancel karo") or query == "mera order kahan hai":
        if not state.get("order_id"):
            raise Clarify("Is chat mein order nahi mila. Orders tab check karein.")
        verb = "cancel" if "cancel" in cmd else "track"
        return verb + " my order", (verb + "_order", {"order_id": state["order_id"]})
    if re.search(r"\b(haan|han|confirm|cancel|order|mat|agar|shayad)\b", cmd):
        raise Clarify("Order change nahi hua. Preview dekh kar clearly confirm karein.")
    change = re.fullmatch(r"isko (ek|do|teen|[1-9]) kar do", cmd)
    if change:
        return "make it " + {"ek": "1", "do": "2", "teen": "3"}.get(change[1], change[1]), None
    pick = re.fullmatch(r"(pehla|pehli|dusra|doosra|teesra|isko)(?: waala| wala| dish| restaurant)? "
                        r"(?:cart (?:mein|me) )?(add karo|add kar do|ka menu dikhao|menu dikhao)",
                        cmd.removeprefix("bhai "))
    if pick:
        choices = state.get("choices", [])
        index = ORDINAL.get(pick[1], 0)
        if index >= len(choices) or (pick[1] == "isko" and len(choices) != 1):
            raise Clarify("Kaunsi dish? Card par Add select karein.")
        dish = choices[index]
        if "menu" in pick[2]:
            return "show menu", ("get_menu", {"restaurant_id": dish["restaurant_id"]})
        return "add " + dish["id"], None
    if re.fullmatch(r"(?:pehla|pehli|dusra|doosra|teesra)(?: waala| wala)?", query):
        raise Clarify("Kaunsa option add karna hai? Jaise “pehla wala add karo”.")
    if re.fullmatch(r"(?:mujhe )?paneer ki jagah kuch aur dikhao", query):
        return ALTERNATIVE, ("search_restaurants", {"limit": 8})
    if re.search(r"\b(?:and|aur|or|ya)\b.*\b(?:nahi|nahin|nhi|allergy|bina)\b", query):
        raise Clarify("Ek baar mein ek allergen batayein, jaise peanuts bilkul nahi.")
    query = re.sub(r"\b(peanuts?|dairy|milk|gluten|egg|soy|tree nuts|shellfish) "
                   r"(?:bilkul )?(?:nahi|nahin|nhi)(?: hona)?(?: chahiye)?\b", r"without \1", query)
    query = re.sub(r"\b(peanuts?|dairy|milk|gluten|egg|soy|tree nuts|shellfish) "
                   r"(?:se allergy hai|ke bina)\b", r"without \1", query)
    if re.search(r"\b(nahi|nahin|nhi|bina|allergy|avoid kar|replace|add|hatao|kar do|ki jagah)\b", query):
        raise Clarify("Kya avoid karna hai? Ek restriction ya change clearly batayein.")
    query = re.sub(r"(?:₹|rs\.? *)?(\d+) *(?:rupees |rupaye )?ke andar\b", r"within \1 rupees", query)
    query = re.sub(r"(\d+) *(?:minutes?|mins?) ke andar\b", r"within \1 minutes", query)
    query = query.replace("kam spicy", "not spicy").replace("teekha", "spicy")
    query = re.sub(r"\b(mujhe|dikhao|chahiye|khana|kuch|delivery|restaurants?|aur|batao)\b", "", query)
    query = " ".join(query.split())
    if not query:
        return "find meals", ("search_restaurants", {})
    return "find meals " + query, None
