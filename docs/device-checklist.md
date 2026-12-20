# Device test checklist

These features are built and tested automatically (see the test named with each), but they depend on your own
laptop, phone, network or hardware, so they need one check by you on the real thing. Tick each one when it works;
if one does not, note what you saw and tell Atlas's maintainer (or paste it into a chat with Claude).

Before you start: install the newest Atlas, open Settings, and make sure you have an AI brain.

## Phone and other devices

| # | Idea | Do this | Expect | Automatic test |
|---|---|---|---|---|
| ☐ | 42 HTTPS without the warning | Settings → Phone and devices → turn on. Press *Save the certificate for your phone*; send the file to your phone (email it to yourself or use the phone app's link *Install Atlas's certificate*). Install it: **Android** Settings → Security → Encryption & credentials → Install a certificate → CA certificate. **iPhone** open the file → Settings → Profile Downloaded → Install, then Settings → General → About → Certificate Trust Settings → turn on *Atlas on …*. Compare the fingerprint with the one in Atlas's Settings. | Opening the https://… address on the phone shows no warning. | `test_phone.py::test_a_paired_phone_over_real_https` |
| ☐ | 48 A separate login per device | Press *Pair a device*; scan the QR code with the phone camera (or open the address and type the code). Name it. | The phone shows Atlas; Settings lists the device. Remove it: the phone is logged out at once. A wrong code five times voids the code. | `test_phone.py::test_pairing_codes_work_once_and_wrong_tries_void_them` |
| ☐ | 41 Atlas icon on your phone | In the phone's browser menu choose *Add to Home screen* / *Install app*. | An Atlas icon opens Atlas full-screen. | `test_phone.py` (manifest checked) |
| ☐ | 44 Share from the phone | In any app (Photos, Chrome) press Share → Atlas (Android, after installing the icon). On iPhone use the *Send to Atlas* card in the app. | The file or link lands in Documents\Atlas\From phone on the computer. | `test_phone.py` (upload) |
| ☐ | 45 Files to the phone | On the computer ask: *send report.pdf to my phone*. | It appears under *Files from Atlas* on the phone and downloads. | `test_phone.py` (files) |
| ☐ | 46 Phone as a remote | Play music on the computer; press ⏯, ⏭, 🔉, 🔊 on the phone. | The computer's music reacts (Windows media keys). | `test_phone.py` (control goes through media_control) |
| ☐ | 47 See the screen from the phone | In Settings tick *may see the screen* for the phone; press *Show the screen now*. | A picture of the computer's screen. Untick it: the phone is refused. | `test_phone.py` (screen) |
| ☐ | 49 Offline queue | Turn on airplane mode on the phone, send a message, turn it off. | The message waits (*1 waiting*) and is sent when the phone is back online. | browser behaviour: device check only |
| ☐ | 43 Away from home, safely | Install Tailscale on the computer and the phone (same account). Turn phone access off and on. | Settings shows a Tailscale address; it works on mobile data. No router change is needed. | `test_phone.py` (addresses) |
| ☐ | 50 Wake the PC | Turn on Wake-on-LAN in the BIOS and network card ("Wake on Magic Packet"). From your home base (or another Atlas) ask: *wake my desktop*. | The sleeping computer starts. | `test_machines.py::test_wake_on_lan_packet` |
| ☐ | A183 Several machines, one Atlas | Follow docs/home-base.md, "Let the home base reach your main computer". Ask: *ask my desktop what is on my calendar*. | The other computer's Atlas answers. | `test_machines.py::test_one_atlas_asks_another_over_pinned_https` |
| ☐ | A184 Always-on home base | Install `packaging/atlas-home.service` on a Pi or mini PC (docs/home-base.md). Reboot it. | Atlas comes back by itself; the phone still works. | service file: device check only |

## At the computer

| # | Idea | Do this | Expect | Automatic test |
|---|---|---|---|---|
| ☐ | 12 "Hey Atlas" | Chat → tick *Listen for "Hey Atlas"* (after turning on speech input with 🎤 once). Say "Hey Atlas", then your request. | The 👂 badge shows while listening; after the wake words Atlas takes your request. Untick it: it stops listening. | UI: device check (speech recognition needs a real microphone) |
| ☐ | A56 Approve by voice with a code | Tick *Approve by voice with a code*, turn on hands-free, ask Atlas to save a file. Say "allow" and the code shown with the request. | The wrong code is refused; the right code allows it. "No" always refuses. | UI: device check |
| ☐ | A60 Clean audio in noisy rooms | Record a voice memo next to a fan or TV; save it as WAV in Documents\Atlas; ask: *transcribe memo.wav, clean it first*. | A "(clean)" copy is made and the transcript is better than without cleaning. | `test_desk.py::test_a_noisy_recording_is_cleaned` |
| ☐ | A54 Knows when you're at the desk | Set a reminder for 7 minutes, leave the keyboard and mouse alone for 6. | The reminder is shown but not spoken; when you touch the mouse Atlas says "While you were away: …". | `test_desk.py::test_presence_from_idle_time` |
| ☐ | A125 Pauses when you touch the mouse | Ask Atlas to type a paragraph into Notepad; move the mouse while it types. | Atlas stops and says it is waiting for you. | `test_desk.py::test_moving_the_mouse_stops_atlas_and_it_learns_what_you_did` |
| ☐ | A113 Learn when you take over | After the pause, say: *go on, I used the Save As menu instead*. | Atlas continues, and Memory shows the lesson. | same test |
| ☐ | 27 Read my notifications | Get a message on WhatsApp or mail; ask: *what notifications did I get today?* | A list with app names and titles. | `test_desk.py::test_windows_notifications_are_read_from_a_copy_and_marked_untrusted` |
| ☐ | A88 Use your graphics card | Ask: *what graphics card do I have, and does the local brain use it?* | The card and its memory; with Ollama running, how much of the model is on it. | `test_desk.py::test_graphics_card_and_what_fits` |
| ☐ | A111 "Watch me do this" | Ask *watch me do this*, save a file in Notepad with Save As, then say *stop watching, call it save notes*. | Steps naming Notepad and the Save As window; a workflow "save notes". Nothing you typed is in it. | `test_watchme.py` |
| ☐ | A48 Untrusted scripts in a sandbox | Windows Pro: turn on *Windows Sandbox* in Windows Features. Put a .ps1 in Documents\Atlas and ask: *run check.ps1 in the sandbox*. | Atlas asks, then a Sandbox window runs it with no network; closing it wipes everything. | `test_machines.py::test_sandbox_settings_are_read_only_and_offline` |
| ☐ | A68 JARVIS in meetings | Add a calendar event with a Teams/Zoom link in its note, starting soon. Ask: *join my meeting*. After it, save the recording and ask: *meeting notes from recording.wav*. | The meeting opens; then notes with decisions and actions. | `test_machines.py::test_joining_the_next_meeting` |
| ☐ | A17 Train a small model on your data | Follow docs/train-your-own-model.md, then ask *add my model my-atlas.gguf as my-atlas*. | Atlas asks, then the model appears in Settings → Local AI. | `test_machines.py::test_adding_your_own_model` |

## Caribbean voices (people)

| ☐ | Do this | Expect |
|---|---|---|
| ☐ | Voices → Add a speaker. Read the consent text aloud to the speaker. Fill in a label (not their name), how they speak, age; they type their name and tick *I agree*. Tick sharing only if they agree. | Without the tick or the typed name nothing starts. Under 18 needs a parent or guardian's name. |
| ☐ | Record the 15 sentences the way they normally talk; listen back; type what was said when it differs from the sentence. | Each sentence shows as recorded; recordings stay in Atlas's folder (Settings shows where). |
| ☐ | Export. | The zip has only speakers who agreed to sharing, a metadata.csv without names, and the consent text. |
| ☐ | Delete a speaker. | Their consent and recordings are gone from the folder. |

Automatic tests: `test_speechrec.py` and the robot step "caribbean voices with consent".
