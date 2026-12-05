"""Seeing and operating the parts of a window: buttons, menus, text fields, checkboxes, tabs, and browser tabs.

This uses Windows UI Automation (the accessibility interface screen readers use) through PowerShell's built-in .NET
support, so it needs nothing installed. What to look for is passed in environment variables, never pasted into the
script, so a window title or a field value cannot change what runs.

- Listing what is in a window, and listing browser tabs: no prompt (like a screenshot, it only reads).
- Pressing, filling in, switching or closing: Control, so Atlas asks first.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
from typing import Any

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

WINDOWS = sys.platform == "win32"

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
  Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
  # Without the client-side providers, classic Windows controls (buttons, checkboxes, text fields in Win32 and
  # WinForms apps) all look like plain panes. Apps with their own UI Automation support (Edge, Chrome) need nothing.
  try {
    Add-Type -AssemblyName UIAutomationClientsideProviders
    [System.Windows.Automation.ClientSettings]::RegisterClientSideProviderAssembly(
      [UIAutomationClientsideProviders.UIAutomationClientSideProviders].Assembly.GetName())
  } catch { }
  $A = [System.Windows.Automation.AutomationElement]
  $TS = [System.Windows.Automation.TreeScope]
  $ALL = [System.Windows.Automation.Condition]::TrueCondition
  $mode = $env:ATLAS_UIA_MODE; $win = $env:ATLAS_UIA_WINDOW; $target = $env:ATLAS_UIA_TARGET
  $text = $env:ATLAS_UIA_TEXT; $kind = $env:ATLAS_UIA_KIND
  function Has($s, $q) { return ($s -ne $null) -and ($q -ne $null) -and ($s.IndexOf($q, [StringComparison]::OrdinalIgnoreCase) -ge 0) }
  function TypeOf($e) { return ($e.Current.ControlType.ProgrammaticName -replace '^ControlType\.', '') }
  function Windows() { return @($A::RootElement.FindAll($TS::Children, $ALL) | Where-Object { Has $_.Current.Name $win }) }
  function Items($ws, $want) {
    $out = New-Object System.Collections.ArrayList
    foreach ($w in $ws) {
      foreach ($e in $w.FindAll($TS::Descendants, $ALL)) {
        $c = $e.Current
        if ($c.IsOffscreen -and (TypeOf $e) -ne 'TabItem') { continue }
        if (-not $c.Name -and -not $c.AutomationId) { continue }
        if ($want -and (TypeOf $e) -ne $want) { continue }
        [void]$out.Add($e)
        if ($out.Count -ge 400) { return $out }
      }
    }
    return $out
  }
  function Describe($e) {
    $c = $e.Current; $d = [ordered]@{ name = $c.Name; type = (TypeOf $e); id = $c.AutomationId; enabled = $c.IsEnabled }
    $p = $null
    if ($e.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$p)) { $d.value = $p.Current.Value }
    if ($e.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$p)) { $d.checked = ($p.Current.ToggleState.ToString() -eq 'On') }
    if ($e.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $d.selected = $p.Current.IsSelected }
    return $d
  }
  function Find($ws, $q, $want) {
    $els = Items $ws $want
    foreach ($e in $els) { if ($e.Current.Name -eq $q) { return $e } }
    foreach ($e in $els) { if ($e.Current.AutomationId -eq $q) { return $e } }
    foreach ($e in $els) { if (Has $e.Current.Name $q) { return $e } }
    throw "Nothing called '$q' in that window."
  }
  function TopOf($e) {
    $tw = [System.Windows.Automation.TreeWalker]::ControlViewWalker; $p = $e
    while ($true) {
      $q = $tw.GetParent($p)
      if ($q -eq $null -or [System.Windows.Automation.Automation]::Compare($q, $A::RootElement)) { return $p }
      $p = $q
    }
  }
  $ws = Windows
  if ($ws.Count -eq 0) { throw "No open window has '$win' in its title." }
  $result = $null
  switch ($mode) {
    'list' { $result = @(Items $ws $kind | ForEach-Object { Describe $_ }) }
    'press' {
      $e = Find $ws $target $kind; $p = $null
      if (-not $e.Current.IsEnabled) { throw "'$($e.Current.Name)' is greyed out." }
      if ($e.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$p)) { $p.Invoke(); $did = 'pressed' }
      elseif ($e.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$p)) { $p.Toggle(); $did = 'toggled' }
      elseif ($e.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $p.Select(); $did = 'selected' }
      elseif ($e.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$p)) { $p.Expand(); $did = 'opened' }
      else { throw "'$($e.Current.Name)' cannot be pressed." }
      $result = [ordered]@{ did = $did; element = (Describe $e) }
    }
    'fill' {
      $e = Find $ws $target $kind; $p = $null
      if (-not $e.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$p)) { throw "'$($e.Current.Name)' is not a field that can be filled in." }
      if ($p.Current.IsReadOnly) { throw "'$($e.Current.Name)' is read-only." }
      $p.SetValue($text)
      $result = [ordered]@{ did = 'filled'; element = (Describe $e) }
    }
    'closetab' {
      $e = Find $ws $target 'TabItem'; $p = $null
      if ($e.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $p.Select() }
      Start-Sleep -Milliseconds 300
      Add-Type -AssemblyName System.Windows.Forms
      try { (TopOf $e).SetFocus() } catch { }
      Start-Sleep -Milliseconds 200
      [System.Windows.Forms.SendKeys]::SendWait('^w')
      $result = [ordered]@{ did = 'closed'; element = (Describe $e) }
    }
    default { throw "Unknown mode $mode" }
  }
  ConvertTo-Json -InputObject @{ ok = $true; result = $result } -Depth 4 -Compress
} catch {
  ConvertTo-Json -InputObject @{ ok = $false; error = $_.Exception.Message } -Compress
}
"""


def run(mode: str, window: str, target: str = "", text: str = "", kind: str = "") -> Any:
    if not WINDOWS:
        raise ToolError("Operating the parts of a window works on Windows only.")
    window = window.strip()
    if not window:
        raise ToolError("Which window? Give a word from its title.")
    env = {**os.environ, "ATLAS_UIA_MODE": mode, "ATLAS_UIA_WINDOW": window, "ATLAS_UIA_TARGET": target.strip(),
           "ATLAS_UIA_TEXT": text, "ATLAS_UIA_KIND": kind.strip()}
    encoded = base64.b64encode(SCRIPT.encode("utf-16-le")).decode()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-EncodedCommand", encoded], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ToolError("Reading that window took too long.") from exc
    out = r.stdout.strip().splitlines()
    try:
        data = json.loads(out[-1]) if out else {}
    except ValueError:
        data = {}
    if not data.get("ok"):
        raise ToolError(data.get("error") or f"UI Automation failed: {(r.stderr or r.stdout).strip()[-300:]}")
    return data["result"]


BROWSERS = ("Edge", "Chrome", "Firefox", "Brave", "Opera")


def browser_window(browser: str) -> str:
    b = (browser or "Edge").strip()
    return next((x for x in BROWSERS if x.lower() == b.lower()), b)


def _line(e: dict[str, Any]) -> str:
    extra = []
    if e.get("value") not in (None, ""):
        extra.append(f"value: {str(e['value'])[:80]}")
    if "checked" in e:
        extra.append("checked" if e["checked"] else "not checked")
    if e.get("selected"):
        extra.append("selected")
    if not e.get("enabled", True):
        extra.append("greyed out")
    return f"- {e.get('type')}: {e.get('name') or e.get('id')}" + (f" ({', '.join(extra)})" if extra else "")


def build_uia_tools() -> dict[str, Tool]:
    s = {"type": "string"}

    async def elements(a):
        items = await asyncio.to_thread(run, "list", str(a.get("window", "")), kind=str(a.get("kind") or ""))
        return ToolResult(True, "\n".join(map(_line, items)) or "No named controls found in that window.")

    async def press(a):
        r = await asyncio.to_thread(run, "press", str(a.get("window", "")), str(a.get("name", "")),
                                    kind=str(a.get("kind") or ""))
        return ToolResult(True, f"{r['did'].capitalize()} {r['element']['type']} '{r['element']['name']}'.")

    async def fill(a):
        r = await asyncio.to_thread(run, "fill", str(a.get("window", "")), str(a.get("field", "")), str(a.get("text", "")))
        return ToolResult(True, f"Filled in '{r['element']['name'] or r['element']['id']}'.")

    async def tabs(a):
        items = await asyncio.to_thread(run, "list", browser_window(str(a.get("browser") or "")), kind="TabItem")
        return ToolResult(True, "\n".join(f"- {t['name']}" + (" (current)" if t.get("selected") else "")
                                          for t in items) or "No tabs found.")

    async def switch(a):
        r = await asyncio.to_thread(run, "press", browser_window(str(a.get("browser") or "")), str(a.get("tab", "")),
                                    kind="TabItem")
        return ToolResult(True, f"Switched to the tab '{r['element']['name']}'.")

    async def close(a):
        r = await asyncio.to_thread(run, "closetab", browser_window(str(a.get("browser") or "")), str(a.get("tab", "")))
        return ToolResult(True, f"Closed the tab '{r['element']['name']}'.")

    read, control = (lambda a: Risk.READ), (lambda a: Risk.CONTROL)
    return {
        "ui_elements": Tool("ui_elements", "List the buttons, menus, fields, checkboxes and tabs in a window (by a word "
                            "from its title), with their state. Optional kind: Button, Edit, CheckBox, MenuItem, TabItem, "
                            "ListItem, ComboBox.", _obj({"window": s, "kind": s}, ["window"]), read, elements),
        "ui_press": Tool("ui_press", "Press a button or menu item, tick a checkbox or pick an item in a window, by its "
                         "name. The user approves it.", _obj({"window": s, "name": s, "kind": s}, ["window", "name"]),
                         control, press),
        "ui_fill": Tool("ui_fill", "Fill in a text field in a window, by the field's name. The user approves it.",
                        _obj({"window": s, "field": s, "text": s}, ["window", "field", "text"]), control, fill),
        "browser_tabs": Tool("browser_tabs", "List the open tabs of a browser (Edge by default, or Chrome, Firefox...).",
                             _obj({"browser": s}, []), read, tabs),
        "browser_tab_switch": Tool("browser_tab_switch", "Switch to a browser tab by (part of) its title. The user "
                                   "approves it.", _obj({"tab": s, "browser": s}, ["tab"]), control, switch),
        "browser_tab_close": Tool("browser_tab_close", "Close a browser tab by (part of) its title. The user approves it.",
                                  _obj({"tab": s, "browser": s}, ["tab"]), control, close),
    }
