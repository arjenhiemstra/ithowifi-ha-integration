## New feature

- **Itho settings as number entities.** The settings you activate on the add-on under **System** > **Activate settings indexes** (with the settings API switched on) appear as number entities on the device, named after the setting with the unit's own range and current value. Activate an index on the add-on and the entity appears at the next poll; remove it and the entity goes away. Writes are checked by the add-on against that list and the unit's minimum and maximum. Needs add-on firmware 3.4.0-beta2 or newer; older firmware simply gets no setting entities. Values are read from the unit every 5 minutes and right after a write. Examples from the WPU community: "High CH pump speed (%)" for a better cooling COP, "Offset cooling setpoint (K)" for the cooling delta.

## Changes

- **Autotemp room names.** Room devices take the name given on the add-on's Autotemp landing page (firmware 3.4.0-beta2 or newer); without a name they stay "Room A" to "Room L". The letter is kept as the `room_letter` attribute.
- **Heat pump energy tiles prefer the exact values.** The heat pump card takes the E-consumption values from the status message first and falls back to the counters. Firmware 3.4.0-beta2 also fixes the counters themselves, which were published in units of 10 kWh and 0.01 MWh (add-on issue #438).
