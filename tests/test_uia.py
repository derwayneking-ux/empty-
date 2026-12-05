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
