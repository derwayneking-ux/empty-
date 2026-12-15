import pytest

from atlas import uia
from atlas.security import Risk, needs_approval
from atlas.tools import ToolError


class El:
    def __init__(self, name, type, id="", enabled=True, offscreen=False, value=None, read_only=False, checked=None,
                 selected=None, invokable=False):
        self.name, self.type, self.id, self.enabled, self.offscreen = name, type, id, enabled, offscreen
        self._value, self._ro, self._checked, self._selected, self._inv = value, read_only, checked, selected, invokable
        self.log = []

    def value(self): return self._value
    def read_only(self): return self._ro
    def set_value(self, t): self._value = t; self.log.append("set"); return True
    def checked(self): return self._checked
    def selected(self): return self._selected

    def invoke(self):
        if self._inv:
            self.log.append("invoke")
        return self._inv

    def toggle(self):
        if self._checked is None:
            return False
        self._checked = not self._checked
        return True

    def select(self):
        if self._selected is None:
            return False
        self._selected = True
        self.log.append("select")
        return True

    def expand(self): return False


class Fake:
    def __init__(self, wins):
        self.wins = wins
        self.focused, self.pressed = [], []

    def windows(self): return list(self.wins)
    def window_name(self, w): return w
    def descendants(self, w, kind): return self.wins[w]
    def focus(self, w): self.focused.append(w)
    def keys(self, combo): self.pressed.append(combo)


def form():
    return Fake({
        "Atlas UIA Test": [
            El("Your name", "Edit", value=""), El("Subscribe", "CheckBox", checked=False),
            El("Submit", "Button", invokable=True), El("Disabled action", "Button", enabled=False, invokable=True),
            El("", "Pane"), El("Hidden", "Button", offscreen=True, invokable=True),
            El("Total", "Edit", value="42", read_only=True)],
        "Untitled - Notepad": [El("Text editor", "Document", value="")],
    })


def test_list_shows_named_visible_controls_with_state():
    items = uia.run("list", "uia test", backend=form())
    assert [(i["type"], i["name"]) for i in items] == [
        ("Edit", "Your name"), ("CheckBox", "Subscribe"), ("Button", "Submit"), ("Button", "Disabled action"),
        ("Edit", "Total")]
    assert items[1]["checked"] is False and items[3]["enabled"] is False and items[4]["value"] == "42"
    assert [i["name"] for i in uia.run("list", "UIA TEST", kind="Button", backend=form())] == ["Submit", "Disabled action"]


def test_fill_press_tick_and_refusals():
    f = form()
    assert uia.run("fill", "uia test", "Your name", "Ada", backend=f)["did"] == "filled"
    assert f.wins["Atlas UIA Test"][0]._value == "Ada"
    assert uia.run("press", "uia test", "Subscribe", backend=f)["did"] == "toggled"
    assert f.wins["Atlas UIA Test"][1]._checked is True
    assert uia.run("press", "uia test", "submit", backend=f)["did"] == "pressed"  # case-insensitive partial match
    with pytest.raises(ToolError, match="greyed out"):
        uia.run("press", "uia test", "Disabled action", backend=f)
    with pytest.raises(ToolError, match="read-only"):
        uia.run("fill", "uia test", "Total", "0", backend=f)
    with pytest.raises(ToolError, match="not a field"):
        uia.run("fill", "uia test", "Submit", "x", backend=f)
    with pytest.raises(ToolError, match="Nothing called 'Hidden'"):
        uia.run("press", "uia test", "Hidden", backend=f)  # off-screen controls are not acted on
    with pytest.raises(ToolError, match="No open window"):
        uia.run("list", "Paint", backend=f)
    with pytest.raises(ToolError, match="Which window"):
        uia.run("list", "  ", backend=f)


def browsers():
    return Fake({
        "Atlas Tab One - Microsoft​ Edge": [El("Atlas Tab One", "TabItem", selected=False, offscreen=True),
                                                El("Atlas Tab Two", "TabItem", selected=True), El("Back", "Button")],
        "News - Microsoft​ Edge": [El("News", "TabItem", selected=True)],
    })


def test_browser_tabs_switch_and_close_in_the_right_window():
    b = browsers()
    tabs = uia.run("list", uia.browser_window("edge"), kind="TabItem", backend=b)
    assert [t["name"] for t in tabs] == ["Atlas Tab One", "Atlas Tab Two", "News"]  # background tabs count
    assert uia.run("press", "Edge", "Atlas Tab One", kind="TabItem", backend=b)["did"] == "selected"
    r = uia.run("closetab", "Edge", "News", backend=b)
    assert r["did"] == "closed" and b.focused == ["News - Microsoft​ Edge"] and b.pressed == ["ctrl+w"]
    with pytest.raises(ToolError, match="No tab called"):
        uia.run("closetab", "Edge", "Mail", backend=b)


def test_reading_is_free_and_acting_asks():
    t = uia.build_uia_tools()
    assert t["ui_elements"].risk({}) is Risk.READ and t["browser_tabs"].risk({}) is Risk.READ
    for n in ("ui_press", "ui_fill", "browser_tab_switch", "browser_tab_close"):
        assert needs_approval(t[n].risk({})), n


@pytest.mark.skipif(uia.WINDOWS, reason="checks the message on other systems")
def test_not_windows_says_so():
    with pytest.raises(ToolError, match="Windows"):
        uia.run("list", "Notepad")


def test_lines_show_state():
    assert uia._line({"type": "CheckBox", "name": "Subscribe", "checked": True, "enabled": True}) == "- CheckBox: Subscribe (checked)"
    assert uia._line({"type": "Button", "name": "Go", "enabled": False}) == "- Button: Go (greyed out)"
    assert uia._line({"type": "Edit", "name": "", "id": "q", "value": "hi", "enabled": True}) == "- Edit: q (value: hi)"
    assert uia.browser_window("chrome") == "Chrome" and uia.browser_window("") == "Edge"


def test_controls_by_their_number_in_the_list():
    b = form()
    assert uia.run("press", "uia test", "#3", backend=b)["element"]["name"] == "Submit"  # 3rd in the list
    assert uia.run("fill", "uia test", "1", "Ana", backend=b)["element"]["name"] == "Your name"
    with pytest.raises(ToolError, match="no control number 9"):
        uia.run("press", "uia test", "#9", backend=b)


def test_popups_are_read_with_their_message_and_buttons():
    class WithDialogs(Fake):
        def window_class(self, w):
            return "#32770" if w.startswith("Save") else "Notepad"

    b = WithDialogs({
        "Save changes?": [El("Do you want to save the changes to notes.txt?", "Text"), El("Save", "Button", invokable=True),
                          El("Don't Save", "Button", invokable=True), El("Cancel", "Button", invokable=True)],
        "Untitled - Notepad": [El("Text editor", "Document", value="")],
    })
    found = uia.run("popups", "", backend=b)
    assert found == [{"title": "Save changes?", "text": "Do you want to save the changes to notes.txt?",
                      "buttons": ["Save", "Don't Save", "Cancel"]}]
    assert uia.run("press", "Save changes", "Don't Save", backend=b)["did"] == "pressed"
    assert uia.run("popups", "", backend=Fake({"Untitled - Notepad": []})) == []

    class Grumpy(WithDialogs):  # a window that raises when asked (a real COM error on a Windows runner)
        def window_class(self, w):
            if w == "Broken":
                raise OSError("An event was unable to invoke any of the subscribers")
            return super().window_class(w)

    g = Grumpy({"Broken": [], **b.wins})
    assert [p["title"] for p in uia.run("popups", "", backend=g)] == ["Save changes?"]


def test_a_renamed_button_is_still_found(tmp_path, monkeypatch):
    monkeypatch.setattr(uia, "MEMORY", {})
    monkeypatch.setattr(uia, "MEMORY_FILE", tmp_path / "ui_memory.json")
    save = El("Save", "Button", id="btnSave", invokable=True)
    app = Fake({"Invoices - Ledger": [El("Open", "Button", invokable=True), save, El("Total", "Edit", value="0")]})
    uia.run("press", "Ledger", "Save", backend=app)
    # an update renames the button (same automation ID): the skill that says "Save" still works
    renamed = El("Store", "Button", id="btnSave", invokable=True)
    app.wins["Invoices - Ledger"] = [El("Open", "Button", invokable=True), renamed, El("Total", "Edit", value="0")]
    uia.MEMORY.clear()  # also after a restart: read back from the file
    assert uia.run("press", "Ledger", "Save", backend=app)["element"]["name"] == "Store" and renamed.log == ["invoke"]
    # no automation ID, renamed: found by its kind, its place and a similar name ("Sumbit" after an update)
    a, b = El("Draft", "Button", invokable=True), El("Submit", "Button", invokable=True)
    app.wins["Form"] = [a, b]
    uia.run("press", "Form", "Submit", backend=app)
    app.wins["Form"] = [El("Draft", "Button", invokable=True), El("Sumbit", "Button", invokable=True)]
    assert uia.run("press", "Form", "Submit", backend=app)["element"]["name"] == "Sumbit"
    app.wins["Form"] = [El("Draft", "Button", invokable=True), El("Post", "Button", invokable=True)]
    with pytest.raises(ToolError):  # nothing alike: Atlas does not guess
        uia.run("press", "Form", "Submit", backend=app)
    # a near spelling, never remembered before
    assert uia.run("press", "Form", "Draf", backend=app)["element"]["name"] == "Draft"
    with pytest.raises(ToolError, match="Nothing called 'Delete everything'"):
        uia.run("press", "Form", "Delete everything", backend=app)
