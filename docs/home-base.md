# An always-on home base (idea A184)

Your main computer sleeps; a small always-on machine (a Raspberry Pi 5, a mini PC or an old laptop) can keep Atlas
awake for the rest of the house: your phone talks to it, it runs reminders and watches, and it can wake your main
computer with Wake-on-LAN when you ask for something only that computer can do.

## Set up

1. Install Python 3.11+ on the always-on machine, then Atlas (see the top of `packaging/atlas-home.service`).
2. Install the service file and start it (same file, the commands at the top). Atlas listens only on that machine
   (127.0.0.1) until you turn on phone access.
3. Open Atlas's window on it once: from your main computer run `ssh -L 8765:127.0.0.1:8765 you@homebase` and open
   http://127.0.0.1:8765 in your browser. Add an AI brain (a local one needs a strong machine; Groq is free).
4. Settings → Phone and devices: turn it on, pair your phone.

## Let the home base reach your main computer (A183, idea 50)

1. On your **main computer**: Settings → Phone and devices → turn it on, press *Save the certificate for your
   phone*, and copy that file (atlas-ca.crt) into the home base's Atlas folder (Documents/Atlas there).
2. Still on the main computer, press *Pair a device* and keep the 6-digit code on screen. Ask the home base:
   *pair with my desktop at https://192.168.1.20:8766/, code 123456, certificate atlas-ca.crt, MAC
   3C:52:82:1A:2B:3C* (use the address and MAC your main computer shows). Atlas asks you first, then pairs over a
   connection checked against that certificate.
3. Ask the home base: *wake my desktop*, then *ask my desktop to back up my documents*.

Wake-on-LAN must be turned on in the main computer's BIOS/UEFI and network card settings ("Wake on Magic Packet"),
and works over a wired connection on most computers (many laptops cannot wake over Wi-Fi).

## Away from home

Install Tailscale (free for personal use) on the home base and your phone. Atlas adds the Tailscale address to its
certificate automatically, so the phone app works the same away from home, and nothing is opened on your router.
