# A stand-in for Microsoft Phone Link's call windows, for the Windows tests of Atlas's Phone Link reader.
# It is NOT Phone Link: same kinds of controls (labels, buttons, a number box), names as Phone Link uses them.
#   -Mode incoming -Caller "Mom"   an incoming call: Accept / Decline; Accept starts a call with a timer
#   -Mode dialer -Number "+1..."   the dialer with the number filled in and a Call button
# A call window shows "Calling..." then a timer (00:01, 00:02...) after -AnswerAfter seconds, and an End call button.
param([string]$Mode = "incoming", [string]$Caller = "Mom", [string]$Number = "", [int]$AnswerAfter = 2)
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$form = New-Object System.Windows.Forms.Form
$form.Text = "Phone Link (test stand-in)"
$form.Width = 360; $form.Height = 220; $form.StartPosition = "CenterScreen"
$who = New-Object System.Windows.Forms.Label
$who.Left = 10; $who.Top = 10; $who.Width = 300; $who.Text = $Caller
$status = New-Object System.Windows.Forms.Label
$status.Left = 10; $status.Top = 35; $status.Width = 300
$b1 = New-Object System.Windows.Forms.Button
$b1.Left = 10; $b1.Top = 70; $b1.Width = 100; $b1.Height = 30
$b2 = New-Object System.Windows.Forms.Button
$b2.Left = 120; $b2.Top = 70; $b2.Width = 100; $b2.Height = 30
$box = New-Object System.Windows.Forms.TextBox
$box.Left = 10; $box.Top = 110; $box.Width = 200; $box.AccessibleName = "Phone number"
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 1000
$script:secs = 0
$script:answered = $false
$timer.Add_Tick({
  $script:secs++
  if (-not $script:answered -and $script:secs -ge $AnswerAfter) { $script:answered = $true; $script:secs = 0 }
  if ($script:answered) { $status.Text = "{0:00}:{1:00}" -f [math]::Floor($script:secs / 60), ($script:secs % 60) }
})
function Start-Call {
  $form.Controls.Remove($box)
  $status.Text = "Calling..."
  $b1.Text = "Mute"; $b2.Text = "End call"
  $script:secs = 0; $timer.Start()
}
$b2.Add_Click({ if ($b2.Text -eq "End call" -or $b2.Text -eq "Decline") { $form.Close() } })
$b1.Add_Click({
  if ($b1.Text -eq "Accept") { $script:answered = $true; Start-Call; $script:answered = $true; $status.Text = "00:00" }
  elseif ($b1.Text -eq "Call") { $who.Text = $box.Text; Start-Call }
})
if ($Mode -eq "incoming") {
  $status.Text = "Incoming call"; $b1.Text = "Accept"; $b2.Text = "Decline"
  $form.Controls.AddRange(@($who, $status, $b1, $b2))
} else {
  $who.Text = ""; $status.Text = ""; $box.Text = $Number; $b1.Text = "Call"; $b2.Text = "Close"
  $b2.Add_Click({ $form.Close() })
  $form.Controls.AddRange(@($who, $status, $b1, $b2, $box))
}
$form.Add_Shown({ $form.Activate() })
[System.Windows.Forms.Application]::Run($form)
