"""Linux accessibility helper (AT-SPI).

Runs as a separate process under a Python interpreter that can `import pyatspi`
(usually the system Python; virtualenvs often can't load the GObject bindings).
It takes one JSON command as argv[1] and prints one JSON result to stdout.
This file must stay importable without pyatspi and must not import atlas_core.

Element references look like "<pid>:<i>/<j>/<k>": the application's process id, then the
child-index path from the application root. A reference may carry the expected role and
name; acting on it re-checks them so a stale reference never hits the wrong control.
"""

from __future__ import annotations

import json
import sys

MAX_TEXT = 400

# Newer AT-SPI releases renamed some roles (2.60 reports "button" for push buttons).
# Report one canonical name so callers and saved references work on every version.
ROLE_ALIASES = {"button": "push button", "toggle-button": "toggle button", "check-box": "check box",
                "radio-button": "radio button", "menu-item": "menu item", "page-tab": "page tab"}


def role_of(acc) -> str:
    r = acc.getRoleName() or ""
    return ROLE_ALIASES.get(r, r)


def _states(acc, pyatspi):
    names = ("focused", "focusable", "enabled", "sensitive", "showing", "visible", "editable", "checked", "selected", "pressed", "active")
    st = acc.getState()
    return [n for n in names if st.contains(getattr(pyatspi, "STATE_" + n.upper()))]


def _text(acc):
    try:
        t = acc.queryText()
        return t.getText(0, min(t.characterCount, MAX_TEXT))
    except Exception:
        return None


def _value(acc):
    try:
        return acc.queryValue().currentValue
    except Exception:
        return None


def _actions(acc):
    try:
        a = acc.queryAction()
        return [a.getName(i) for i in range(a.nActions)]
    except Exception:
        return []


def _bounds(acc, pyatspi):
    try:
        e = acc.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
        return [e.x, e.y, e.width, e.height]
    except Exception:
        return None


def _describe(acc, ref, depth, pyatspi, detail=True):
    d = {"ref": ref, "role": role_of(acc), "name": acc.name or "", "depth": depth}
    if detail:
        d["states"] = _states(acc, pyatspi)
        d["actions"] = _actions(acc)
        txt = _text(acc)
        if txt is not None and acc.getRoleName() not in ("label",) or (txt and txt != d["name"]):
            d["text"] = txt
        val = _value(acc)
        if val is not None:
            d["value"] = val
        d["bounds"] = _bounds(acc, pyatspi)
    return d


def _apps(pyatspi, pid=None):
    desktop = pyatspi.Registry.getDesktop(0)
    out = []
    for i in range(desktop.childCount):
        app = desktop.getChildAtIndex(i)
        if app is None:
            continue
        try:
            apid = app.get_process_id()
        except Exception:
            continue
        if pid is None or apid == pid:
            out.append((apid, app))
    return out


def _resolve(pyatspi, ref):
    pid_s, _, path = ref.partition(":")
    apps = _apps(pyatspi, int(pid_s))
    if not apps:
        raise LookupError(f"No accessible application with pid {pid_s} (it may have closed).")
    acc = apps[0][1]
    for part in [p for p in path.split("/") if p != ""]:
        idx = int(part)
        if idx >= acc.childCount:
            raise LookupError(f"Element {ref} no longer exists (the UI changed). Observe again.")
        acc = acc.getChildAtIndex(idx)
    return acc


def _check(acc, cmd):
    want_role, want_name = cmd.get("expect_role"), cmd.get("expect_name")
    if want_role and role_of(acc) != ROLE_ALIASES.get(want_role, want_role):
        raise LookupError(f"Element moved: expected a {want_role} but found a {role_of(acc)}. Observe again.")
    if want_name is not None and (acc.name or "") != want_name:
        raise LookupError(f"Element changed: expected name {want_name!r} but found {acc.name!r}. Observe again.")


def cmd_tree(pyatspi, cmd):
    max_nodes = int(cmd.get("max_nodes", 300))
    max_depth = int(cmd.get("max_depth", 25))
    only_showing = cmd.get("only_showing", True)
    out = []
    truncated = False

    def walk(acc, ref, depth):
        nonlocal truncated
        if len(out) >= max_nodes:
            truncated = True
            return
        try:
            if only_showing and depth > 0 and not acc.getState().contains(pyatspi.STATE_SHOWING):
                return
            out.append(_describe(acc, ref, depth, pyatspi))
            if depth >= max_depth:
                return
            for i in range(acc.childCount):
                child = acc.getChildAtIndex(i)
                if child is not None:
                    walk(child, f"{ref}{'/' if not ref.endswith(':') else ''}{i}", depth + 1)
        except Exception:
            return

    for apid, app in _apps(pyatspi, cmd.get("pid")):
        walk(app, f"{apid}:", 0)
    return {"elements": out, "truncated": truncated}


def cmd_apps(pyatspi, cmd):
    return {"apps": [{"pid": apid, "name": app.name or "", "windows": app.childCount} for apid, app in _apps(pyatspi)]}


def cmd_read(pyatspi, cmd):
    acc = _resolve(pyatspi, cmd["ref"])
    return {"element": _describe(acc, cmd["ref"], 0, pyatspi)}


def cmd_action(pyatspi, cmd):
    acc = _resolve(pyatspi, cmd["ref"])
    _check(acc, cmd)
    a = acc.queryAction()
    names = [a.getName(i) for i in range(a.nActions)]
    if not names:
        raise ValueError(f"This {acc.getRoleName()} has no accessible actions; use a coordinate click instead.")
    wanted = cmd.get("action")
    if wanted:
        if wanted not in names:
            raise ValueError(f"Action {wanted!r} is not available; available: {names}.")
        idx = names.index(wanted)
    else:
        prefs = ("click", "press", "activate", "toggle", "jump")
        idx = next((names.index(p) for p in prefs if p in names), 0)
    ok = bool(a.doAction(idx))
    return {"done": ok, "action": names[idx]}


def cmd_set_text(pyatspi, cmd):
    acc = _resolve(pyatspi, cmd["ref"])
    _check(acc, cmd)
    try:
        et = acc.queryEditableText()
    except NotImplementedError:
        raise ValueError(f"This {acc.getRoleName()} is not an editable text field.")
    ok = bool(et.setTextContents(cmd["text"]))
    return {"done": ok, "text": _text(acc)}


def cmd_focus(pyatspi, cmd):
    acc = _resolve(pyatspi, cmd["ref"])
    _check(acc, cmd)
    ok = bool(acc.queryComponent().grabFocus())
    return {"done": ok}


COMMANDS = {"tree": cmd_tree, "apps": cmd_apps, "read": cmd_read, "action": cmd_action, "set_text": cmd_set_text, "focus": cmd_focus}


def main(argv):
    try:
        cmd = json.loads(argv[1])
    except Exception:
        print(json.dumps({"error": "bad command"}))
        return 2
    if cmd.get("op") == "ping":
        try:
            import pyatspi  # noqa: F401
        except Exception as exc:
            print(json.dumps({"error": f"pyatspi unavailable: {exc}"}))
            return 1
        print(json.dumps({"ok": True}))
        return 0
    try:
        import pyatspi
        result = COMMANDS[cmd["op"]](pyatspi, cmd)
        print(json.dumps({"ok": True, **result}, default=str))
        return 0
    except (LookupError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
