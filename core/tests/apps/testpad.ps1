# Minimal editor with a real Windows save dialog (mirror of testpad.py).
param([string]$Folder = ".")
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$form = New-Object System.Windows.Forms.Form
$form.Text = "TestPad"
$form.Width = 500; $form.Height = 360
$form.KeyPreview = $true
$form.StartPosition = "CenterScreen"
$doc = New-Object System.Windows.Forms.TextBox
$doc.Multiline = $true; $doc.AccessibleName = "Document"; $doc.Dock = "Fill"; $doc.AcceptsReturn = $true
$form.Controls.Add($doc)
$form.Add_KeyDown({
  param($s, $e)
  if ($e.Control -and $e.KeyCode -eq "S") {
    $e.SuppressKeyPress = $true
    $dlg = New-Object System.Windows.Forms.SaveFileDialog
    $dlg.Title = "Save Document"
    $dlg.InitialDirectory = (Resolve-Path $Folder).Path
    $dlg.FileName = "untitled.txt"
    $dlg.Filter = "Text files (*.txt)|*.txt|All files (*.*)|*.*"
    if ($dlg.ShowDialog($form) -eq "OK") {
      [System.IO.File]::WriteAllText($dlg.FileName, ($doc.Text -replace "`r`n", "`n"))
      $form.Text = "TestPad - " + [System.IO.Path]::GetFileName($dlg.FileName)
    }
  }
})
$form.Add_Shown({ $form.Activate() })
[System.Windows.Forms.Application]::Run($form)
