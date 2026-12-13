## New feature

- **Itho settings as number entities.** The settings you activate on the add-on under **System** > **Activate settings indexes** (with the settings API switched on) appear as number entities on the device, named after the setting with the unit's own range and current value. Activate an index on the add-on and the entity appears at the next poll; remove it and the entity goes away. Writes are checked by the add-on against that list and the unit's minimum and maximum. Needs add-on firmware 3.4.0-beta2 or newer; older firmware simply gets no setting entities. Values are read from the unit every 5 minutes and right after a write. Examples from the WPU community: "High CH pump speed (%)" for a better cooling COP, "Offset cooling setpoint (K)" for the cooling delta.

## Changes

- **Autotemp room names.** Room devices take the name given on the add-on's Autotemp landing page (firmware 3.4.0-beta2 or newer); without a name they stay "Room A" to "Room L". The letter is kept as the `room_letter` attribute.
- **Heat pump energy tiles prefer the exact values.** The heat pump card takes the E-consumption values from the status message first and falls back to the counters. Firmware 3.4.0-beta2 also fixes the counters themselves, which were published in units of 10 kWh and 0.01 MWh (add-on issue #438).

## Fixes

- **Remote fan entities during a timer.** A fan entity of a virtual or RF remote went to unknown after a timer command on units that do not report "RemainingTime (min)", for example an HRU 350 without the 31DA query. The entity now also reads the "Remaining override timer (Sec)" field of the HRU 350 status, stays on with the timer preset while the timer runs, and shows the last fixed preset again when the timer has run out. Without any timer field in the status the timer preset stays until the next command. Reported on Tweakers.
- **Deselected remote fans are removed.** A remote fan entity taken out of the selection in the options no longer lingers as unavailable.
- No deprecation warning about `DeviceInfo` on Home Assistant 2026.12.
