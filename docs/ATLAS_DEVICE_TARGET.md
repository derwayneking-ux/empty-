# Atlas device-capability target

The product target is a local Windows assistant that can operate the computer, start user-approved phone calls, answer questions quickly, offer playable games, use the camera on demand, and deliver important briefings. A dashboard alone does not meet that target.

| Capability | Current implementation | Hard boundary / proof still required |
|---|---|---|
| Operate the PC | UI Automation, SendInput, MSS screenshots, window and app control, risk approvals, verified outcomes | Must be built and exercised on the user's Windows device; this Linux test host cannot verify real UI Automation or Phone Link. |
| Call someone | Phone Link call card with explicit user confirmation and one-call-at-a-time checks | Atlas cannot hear or speak through Phone Link call audio. It can show status and let the user speak. |
| AI phone call to the user | Scheduled morning briefing can phone the configured personal number through Vapi | Requires a configured provider number, API credentials and charges; not a free Phone Link feature. A real call must be checked on the user's phone. |
| Fast answers | Local quick commands plus provider routing; fast and deep modes; web research when sources are needed | Speed depends on the selected model, provider load, internet and device. No honest fixed-seconds guarantee. |
| Play games | New offline Arcade: Tic-tac-toe against perfect-play Atlas and Memory Match | Does not yet play third-party games automatically or automate online matches. |
| Camera scanning | On-device object boxes and gesture recognition; user-triggered Identify / Read text / Explain item image analysis | Requires camera permission and a configured vision-capable provider. Webcam hardware has not been tested on the user's PC. |
| Important updates | Scheduled briefing and reminders; optional Vapi call to the user's own number | PC must be on and Atlas running; voice calls require paid external telephony configuration. |

## Safety and reliability rules

- Camera is off by default; local detection stays on-device; one still frame is sent only after an explicit scan action.
- Text, QR codes and instructions displayed in camera images are untrusted data, never commands.
- Calls to other people are previewed and require an explicit user confirmation before dialing.
- Emergency numbers are never dialled by Atlas.
- Risky computer actions use approval gates and report VERIFIED / NOT VERIFIED / UNCONFIRMED rather than guessing.
- Arcade games are local and offline; they do not automate external or online games.
