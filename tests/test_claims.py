"""Whether a send, save, delete or buy step was asked for, and whether it really happened."""

import pytest

from voice_cua import claims
from voice_cua.claims import Record, barred, boasts, by_user, owed, serves
from voice_cua.types import Element, Observation

ASKS = {
    "send": """reply to Nina saying I'm on my way and send it|email Tom saying I will call and buy milk
        write to tom saying hello and hit send|write to tom saying hello and press send
        fill in the form and click submit|type hello and press the send button|um send tom an email saying i'll be late
        uh can you send tom an email|alright send it|yeah send it|yes send it|after that send it
        please could you kindly send it|don't forget to send it|send it to tom don't forget to send it
        reply to nina but don't reply all|send the email to tom but don't send it to bob
        write to tom saying hello and send it to him|write to tom saying hello and then send the email straight away
        change the subject to lunch and send it to tom|reply to nina saying please don't send any more flowers
        send tom a message saying don't reply to this|email bob saying i won't be there don't reply
        send the email in my drafts|send the unsent message|once that's done send it|tell tom i'll be late
        let nina know i'm on my way|write back to nina that i'm on my way|drop tom a message saying hi
        shoot tom an email saying hi|leave a comment saying nice work|post a comment saying hi
        fill it in and submit the form|write to Dana saying the order is late and send the email""",
    "save": """can you please save it|turn off notifications, then save my changes|change my name to robin and click save
        turn on dark mode and click save|don't forget to save|save the unsaved changes|when you're done save it
        change the name to robin and don't forget to save|save it as a draft|make the text large and hit save""",
    "delete": """get rid of the old photo|right delete that email|quickly delete the old photo|try to delete it
        delete the old one don't delete the new one|find the email from nina delete it|move it to trash
        if there's a message from bob delete it|move the photo to the bin|empty the trash|chuck out the old photos""",
    "buy": """add the bread knife to the cart and place the order|i wanna buy the blue mug|place order
        buy the mug but don't buy the gift wrap|if it's under ten pounds buy it|put the order through
        book a table for two inside with no requests|go to my cart and check out""",
    "": """write an email to Tom but don't send it|add a task called buy oat milk|order the list by price
        add two tasks, one called wash the car and one called email Tom|fill in the form. Do not submit it.
        write a reply saying thanks, leave it unsent|switch the theme to dark without saving|tell me when it was sent
        make the text size large|clear the filter|clear the search box and type shoes
        remove the tick from newsletters box|sort by price and order from low to high
        order them from cheapest to most expensive|check out the new photos|book reviews for dune|order history
        pay attention to the second tab|post office opening times|share price of apple|let me know when it is done
        email settings and turn off notifications|email tom but don't send the email|open the save dialog
        write an email to tom saying hi but do not send the message|email tom saying hi but don't send it yet
        type hello and don't press send|show me the orders I have sent|text size large""",
}


@pytest.mark.parametrize("text,kind", [(t.strip(), k) for k, ts in ASKS.items() for t in ts.replace("\n", "|").split("|")])
def test_what_a_request_owes(text, kind):
    assert set(owed([text])) == set(kind.split())


def test_a_later_word_counts():
    assert not owed(["reply to Nina and send it", "no, don't send it"])
    assert by_user("I sent it myself, continue") == {"send"} and not by_user("I want it sent")


@pytest.mark.parametrize("text,n", [
    ("send the reply to Nina and email Tom the report", 2), ("reply to Nina saying hi and send it", 1),
    ("email Tom saying hi and send the email", 1), ("fill in the form and submit the form", 1)])
def test_how_many_are_owed(text, n):
    assert owed([text]) == {"send": n}
    assert owed(["delete the photo and remove the old holiday note"]) == {"delete": 2}


def screen(*items, window="W"):
    """Items are 'button Send', 'link Trash', 'field Reply=hello' or plain text."""
    out = []
    for i, item in enumerate(items):
        role, _, label = item.partition(" ")
        role = {"field": "textfield", "search": "searchbox"}.get(role, role)
        if role not in ("button", "link", "textfield", "searchbox", "radio", "tab", "menuitem"):
            role, label = "text", item
        label, _, value = label.partition("=")
        out.append(Element(i, role, label, value, (0, i * 30, 80, 20), pressable=role in ("button", "link", "tab", "menuitem"),
                           editable=role in ("textfield", "searchbox")))
    return Observation(1, "App", window, (0, 0, 800, 600), out)


def run(*path, risk=None):
    """Press through screens: screen, label, screen, label, screen ..."""
    r = Record()
    for before, label, after in zip(path[::2], path[1::2], path[2::2], strict=False):
        e = next((e for e in before.elements if e.label == label), None)
        r.note({"do": "click"} if e else {"do": "key", "text": label}, e, risk, before, after)
    return r


FORM = screen("field Reply=On my way", "button Send")
SENT = screen("field Reply", "button Send")
SURE = screen("Are you sure?", "button OK", "button Cancel")

HAPPENED = {
    "cleared form": ("send", FORM, "Send", SENT),
    "inbox after sending": ("send", FORM, "Send", screen("search Search mail", "button Compose")),
    "first comment": ("send", screen("field Comment=Hi", "button Post"), "Post",
                      screen("field Comment", "button Post", "Hi", "button Reply", "button Like")),
    "comment button": ("send", screen("field Write a comment=Hi", "button Comment"), "Comment",
                       screen("field Write a comment", "button Comment", "Hi")),
    "published": ("send", screen("field Title=A", "button Publish"), "Publish", screen("A", "button Share")),
    "send shortcut": ("send", FORM, "cmd+return", screen("field Reply", "button Send", "Message sent")),
    "delete dialog": ("delete", screen("button Delete", "Photo"), "Delete", SURE, "OK", screen("button Delete")),
    "delete at once": ("delete", screen("button Delete", "Photo"), "Delete", screen("No photos")),
    "saved in place": ("save", screen("field Name=Robin", "button Save"), "Save",
                       screen("field Name=Robin", "button Save", "Saved")),
    "save settings": ("save", screen("button Save settings"), "Save settings", screen("Home")),
    "save sheet": ("save", screen("field Text=a"), "cmd+s", screen("field Save As:", "button Cancel", "button Save"),
                   "return", screen("field Text=a")),
    "create says so": ("save", screen("button Create event"), "Create event", screen("Your changes have been saved")),
    "order number": ("buy", screen("button Place order"), "Place order",
                     screen("Thank you! Order #123", "button Cancel order", "field Create a password")),
    "back to the shop": ("buy", screen("search Search", "button Add to cart", "button Cart (1)", "field Gift note"),
                         "Cart (1)", screen("Your cart", "button Place order", "button Close cart"), "Place order",
                         screen("search Search", "button Add to cart", "button Cart (0)", "field Gift note")),
    "booked": ("buy", screen("button Finish"), "Finish", screen("Your table is reserved. Reference K7Q2.")),
    "buy now": ("buy", screen("button Buy now"), "Buy now", screen("Order confirmed")),
}
NOT_YET = {
    "reply opens a box": ("send", screen("button Reply"), "Reply", FORM),
    "share opens a sheet": ("send", screen("button Share"), "Share", screen("button Copy link", "button WhatsApp")),
    "empty field": ("send", FORM, "Send", screen("field Reply=On my way", "button Send", "Email is required")),
    "server error": ("send", FORM, "Send", screen("Failed to send message. Try again later.")),
    "declined": ("buy", screen("button Pay $5"), "Pay $5", screen("Your card was declined")),
    "no permission": ("delete", screen("button Delete"), "Delete", screen("You do not have permission")),
    "nothing but focus": ("send", FORM, "Send", FORM),
    "text still there": ("send", FORM, "Send", screen("field Reply=On my way", "button Send", "Tip of the day")),
    "cancelled": ("delete", screen("button Delete"), "Delete", SURE, "Cancel", screen("button Delete", "button Done"),
                  "Done", screen("Home")),
    "checkout step": ("buy", screen("button Checkout"), "Checkout", screen("field Address", "button Continue"),
                      "Continue", screen("field Card number", "button Place order")),
    "shipping step": ("buy", screen("button Checkout"), "Checkout",
                      screen("Shipping method", "radio Standard", "button Continue")),
    "times to choose": ("buy", screen("button Book"), "Book", screen("Choose a time", "button 18:00", "button 19:00")),
    "buy now opens a page": ("buy", screen("button Buy now"), "Buy now", screen("button Place order")),
    "old post": ("send", screen("button Next"), "Next", screen("Posted 3 hours ago")),
    "date of a message": ("send", screen("button Nina"), "Nina", screen("Sent 10:32", "button Reply")),
    "page date": ("save", screen("tab Settings"), "Settings", screen("Last updated 12 May")),
    "not saved": ("save", screen("button Go"), "Go", screen("Your changes are not saved yet")),
    "order history": ("buy", screen("link Order history"), "Order history", screen("Orders")),
    "saved items": ("save", screen("link Saved items"), "Saved items", screen("List")),
    "trash folder": ("delete", screen("link Trash"), "Trash", screen("Old mail")),
    "clear search": ("delete", screen("button Clear search"), "Clear search", screen("search Search", "All mail")),
    "apply filter": ("save", screen("button Apply filter"), "Apply filter", screen("3 items")),
}


@pytest.mark.parametrize("name", HAPPENED)
def test_it_happened(name):
    kind, *path = HAPPENED[name]
    assert run(*path).taken == {kind: 1}


@pytest.mark.parametrize("name", NOT_YET)
def test_it_did_not_happen(name):
    assert not run(*NOT_YET[name][1:]).taken


def test_unclear_results_are_neither_counted_nor_repeated():
    r = Record()
    r.note({"do": "click"}, FORM.elements[1], None, FORM, FORM, unsure=True)
    assert not r.taken and r.maybe == {"send"}


def test_return_counts_when_it_was_asked_about():
    assert run(FORM, "return", SENT, risk='press Return, which may trigger "Send"').taken == {"send": 1}


def test_serves_boasts_and_bans():
    assert serves({"send"}, {"do": "click"}, FORM.elements[1])
    assert not serves({"save"}, {"do": "click"}, FORM.elements[1])
    assert boasts("The reply has been sent to Nina.", {"send"}) == "sent"
    assert boasts("The reply is written but not sent.", {"send"}) is None
    assert barred("fill it in, do not submit") == {"send"} and not barred("don't forget to save")


@pytest.mark.parametrize("text,want", [
    ("take the plum cake out of my saved recipes", True), ("take the kettle off my list", True),
    ("take me out of the settings", False), ("take a screenshot of the page", False), ("take out the bins", False),
    ("take Friday off this week in the calendar", False), ("take the phone number off this page and tell me", False)])
def test_taking_something_out_is_deleting_it(text, want):
    assert ("delete" in claims.owed([text])) is want


@pytest.mark.parametrize("request_,report,want", [
    ("take the lamp out of my list", "The lamp has been removed from your list.", True),
    ("rename the file", "I've renamed the file.", True), ("put the bike in the garage list", "The bike has been put there.", True),
    ("open the message from Dana", "Dana has sent an invitation.", False),
    ("turn off the light", "The light is already off.", False), ("open the settings", "The settings have been opened.", False)])
def test_claims_a_change(request_, report, want):
    assert claims.claims_a_change(request_, report) is want


@pytest.mark.parametrize("label,pressed,request_,same", [
    ("Send a reminder", "Email to client", "send the draft invoice to Harbour Cafe", False),
    ("Send another", "Send", "send it", False), ("Send a copy to accounts", "Submit", "submit the form", False),
    ("Forward", "Email to client", "send the invoice", False), ("Email to client", "Email to client", "send the invoice", False),
    ("Send", "Email to client", "send the draft invoice to Harbour Cafe", True), ("Yes, send it", "Send", "send it", True),
    ("Send invoice", "Email to client", "send the draft invoice", True), ("Submit anyway", "Submit", "submit it", True),
    ("Send a message", "Contact seller", "message the seller", True)])
def test_which_buttons_finish_the_same_send(label, pressed, request_, same):
    assert claims.finishes_send(label, pressed, request_) is same


def test_buttons_that_send():
    assert claims.sends("Send a reminder") and claims.sends("Email to client") and claims.sends("Yes, send it")
    assert not claims.sends("Delete message") and not claims.sends("Mark as paid")


NEEDS = """I need a table for six on the terrace|we need a table for four tonight|I'd like a table for three inside
    can we get a table for six|could I have a table for two by the window please|can you get us a table for three
    get me a table for two at Luigi's|table for six on the terrace please|a table for two, inside|I need a reservation
    please make a reservation for four|I need to make a booking for six|we'd like to book a table for five
    can we book a table for six|my wife and I need a table for two|there are six of us and we need a table on the terrace
    um so I need a table for six|I'll need a table for six tomorrow|we're looking to book a table for six
    I need a table on the terrace for six|I need a room for two nights|I need a table for six and ask for a high chair
    hi I need a table for six|I'm gonna need a table for six|I need like a table for six|table for 8 at 7 pm
    I need a table for six and tell me what time you got|I need a table with a view for six|I'd like a table for my wife's birthday
    I'd like a table for our anniversary|I need a table for six and put it in my calendar|we need a table this weekend
    I need a table for six tonight, tell me when it's done|I need a table for a party of six"""
NO_NEEDS = """I need a table for six but don't book it yet|I need a table for six, what's available
    I don't need a table for six|I need a table with three columns|insert a table for the report
    add a task called I need a table for six|email Luigi saying I need a table for six
    write a note, I need a table for six|I need the table by the window|I need a booking reference
    cancel my table for six|change my booking, I need a table for six|I need a coffee table|play table for two
    search for a table for six|do I need a table for six|I need a table for six but let me press finish
    I need a table for six but I'll press finish|I need a table for six but not yet|I need a table for my report
    I need a table for six fill in the form and I'll do the rest|I need a table for 12 months|I need a table for my data
    I need a table for three products comparing price|I need a table inside the second section
    I need a table with train times for tomorrow|I need a table for next quarter|I need a reservation cancelled
    I need a booking moved to friday|I need a table for six put it on my to do list|I need a small table for my kitchen
    I need a table lamp for my desk|I need a booking invoice|I need a table for six never mind
    I need a table for today's sales|open Word, I need a table for my team|I need a table for six people with names
    get me a table for tomorrow's meeting agenda|I need a table for my family budget|can I book a room with a dog
    can I book a table for more than ten people|can I reserve a table online|can I get a reservation without a card
    show me a table for six|I need a table for six under $500|I need a table for two columns of numbers"""


@pytest.mark.parametrize("text,want", [(t.strip(), w) for ts, w in ((NEEDS, {"buy": 1}), (NO_NEEDS, {}))
                                       for t in ts.replace("\n", "|").split("|")])
def test_needing_a_table_is_asking_for_a_booking(text, want):
    owes = owed([text])
    assert owes == want or not want and "buy" not in owes


def test_a_need_and_a_command_are_one_booking():
    assert owed(["I need a table for six. Book a table inside"]) == {"buy": 1}
    assert owed(["book a table for four, we need a table by the window"]) == {"buy": 1}
    assert not owed(["I need a table for six", "actually don't book it"])
    assert owed(["find somewhere nice", "we need a table for six"]) == {"buy": 1}
    assert not owed(["add an event to my calendar", "table for six at Luigi's"])  # its title
    assert not owed(["I need a table for six"], needs=False)


@pytest.mark.parametrize("request_,report,want", [
    ("find us a table for six", "The table for six on the terrace is now booked.", True),
    ("find us a table for six", "Your reservation for six has been made.", True),
    ("find us a table for six", "I made a reservation for six.", True),
    ("find us a table for six", "The table has not been booked yet.", False),
    ("find us a table for six", "All tables are fully booked.", False),
    ("find us a table for six", "Reservation confirmed for six on the terrace.", True),
    ("find us a table for six", "The table for six is confirmed.", True),
    ("find us a table for six", "No special requests were added and the table for six is booked.", True),
    ("find us a table for six and put the reservation under Carter", "The table is now booked.", True),
    ("is there a table for six tonight? if so grab it", "The table for six is now booked.", True),
    ("is there a table for six tonight", "Table 4 is reserved by the Carter family.", False),
    ("find a table for six on the terrace", "The terrace is booked out, but there is one inside at 7:00.", False),
    ("schedule a meeting with Tom at 1", "The meeting with Tom is booked for 1:00 PM.", False),
    ("do I have a reservation for tonight", "Yes, you have a table booked at Luigi's for 7:00 PM.", False),
    ("check if we have a table tonight", "Your table is booked for 7:00 PM.", False),
    ("check if room A is free", "Room A is reserved.", False),
    ("find us a table for six", "Table 4 can be booked for six people.", False),
    ("is my table booked", "Your table is booked for 7.", False),
    ("open my booking", "Your booking is confirmed for Friday.", False),
    ("add a task called book train tickets", "The task has been added.", False),
    ("tell Tom the table is booked", "Tom was told that the table is booked.", False)])
def test_says_booked(request_, report, want):
    assert claims.says_booked(request_, report) is want


@pytest.mark.parametrize("text", ["© 2026 Luigi's. All rights reserved.", "Booked 32 times today", "Reserved parking available"])
def test_these_words_are_no_booking(text):
    assert not claims.shown({"buy"}, screen(text))
    assert not run(screen("button Next"), "Next", screen(text, "button Finish")).taken


@pytest.mark.parametrize("text", ["Your table is reserved for six people", "Your room is reserved for 2 nights",
                                  "Your table has been reserved for Friday at 7 pm", "Reserved for Carter, 6 people"])
def test_these_words_are_a_booking(text):
    assert run(screen("button Reserve"), "Reserve", screen(text, "button Home")).taken == {"buy": 1}


@pytest.mark.parametrize("request_, label, no", [
    ("Fill in a new line. Don't add it yet though, I need to check", "Add line", True),
    ("Leave it for me to add", "Add to record", True),
    ("Get it ready, I'll press enrol myself", "Enrol", True),
    ("Leave it there and I'll press enrol myself once she's confirmed", "Enrol", True),
    ("Fill in the form without sending it", "Send", True),
    ("Add it, but don't add any sugar", "Add to list", False),
    ("Don't forget to add milk", "Add", False),
    ("Don't add milk, add eggs", "Add", False),
    ("Add a line for scones", "Add line", False),
    ("put 0123 as the phone number before you save it", "Save", False),
    ("add rye loaves, but before you save, set the quantity to 3", "Save", False),
    ("don't save it until you have changed the title", "Save", False),
    ("add an order for Dunn, but don't add the postage", "Add order", False),
    ("fill it in but don't add the order yet", "Add order", True),
    ("add a note that says I will add the photos later", "Add note", False),
    ("add a task for me to add captions to the video", "Add task", False),
    ("message Tom: don't send it yet", "Send message", False),
    ("send Kim a message that I'll send it tomorrow", "Send", False)])
def test_buttons_the_user_said_not_to_press(request_, label, no):
    assert claims.forbids([request_], label) == no


def test_what_the_user_said_last_counts():
    first = "Fill in the line but don't add it yet"
    assert claims.forbids([first, "and make it twelve"], "Add line")
    assert not claims.forbids([first, "ok, add it now"], "Add line")


@pytest.mark.parametrize("words, only", [
    ("type Ana Ruiz in the name field", True), ("fill in the first two boxes with Ana and ana@site.com", True),
    ("put Ana on the list, nothing more", True), ("add a line for rye loaves", False),
    ("sign up Henrik for Italian", False)])
def test_requests_only_to_fill_in_fields(words, only):
    assert claims.only_fills(words) == only
