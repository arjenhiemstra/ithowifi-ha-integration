## New feature

- **RF kWh meters.** The add-on can read Itho/Klimaatgarant RF kWh meters on request (firmware 3.4.0 or newer with an RF module). Every meter you configure on the add-on's **kWh meters** page shows up in Home Assistant as its own device, named as you named it there, with an energy sensor per counter (`total_increasing`, so it works in the Energy dashboard) and a last-reply time. Nothing to configure in Home Assistant: the integration picks the meters up from the add-on and adds a counter as soon as it carries a value.

With older firmware or without configured meters nothing changes.

- **Timer with a free duration.** New `itho_wifi.set_timer` action on every fan entity (main fan and per-remote fans): pick the number of minutes (1 to 255) and optionally the timer command (`timer`, or `timer1` to `timer3` to use that button with your own duration). Needs add-on firmware 3.4.0 or newer; on older firmware the add-on ignores the duration and the timer buttons keep their configured times. On the device there are also a **Timer duration** number (minutes, remembered across restarts) and a **Start timer** button that runs the fan for that many minutes, so the duration can be set from a dashboard without an automation.
