# Small WinForms app used by the Windows desktop tests (mirror of form_app.py).
param([string]$Title = "Atlas Test Form")
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$form = New-Object System.Windows.Forms.Form
$form.Text = $Title
$form.Width = 380; $form.Height = 240
$form.KeyPreview = $true
$form.StartPosition = "CenterScreen"
$entry = New-Object System.Windows.Forms.TextBox
$entry.AccessibleName = "Name"; $entry.Left = 10; $entry.Top = 10; $entry.Width = 300
$save = New-Object System.Windows.Forms.Button
$save.Text = "Save"; $save.Left = 10; $save.Top = 45; $save.Width = 90; $save.Height = 30
$status = New-Object System.Windows.Forms.Label
$status.Text = "idle"; $status.Left = 10; $status.Top = 90; $status.Width = 300
$save.Add_Click({ $status.Text = "saved: " + $entry.Text })
$form.Add_KeyDown({ param($s, $e) if ($e.KeyCode -eq "F5") { $status.Text = "refreshed" } })
$form.Controls.AddRange(@($entry, $save, $status))
$form.Add_Shown({ $form.Activate() })
[System.Windows.Forms.Application]::Run($form)
