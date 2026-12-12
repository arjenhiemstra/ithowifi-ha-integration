## New feature

- **Autotemp rooms.** On an Autotemp every room with valves (thermostat A to L) becomes its own device with a temperature, setpoint and heating power sensor; the valves the Autotemp drives for the room are attributes. The add-on gets a **Room configuration warnings** diagnostic sensor: the number of odd assignments (a valve in two rooms, a room on a valve that is not fitted, a gap in the rooms) with the texts as attribute. Needs add-on firmware 3.4.0-beta1 or newer.

## Fixes

- A heat pump or Autotemp no longer shows the fan, the speed and timer buttons, the timer duration and the last command and timer sensors. Entities a previous device type left behind are removed at startup.
- Prepared for Home Assistant 2027.8 and 2027.11: sub-devices (remotes, RF devices, kWh meters, Spiders) link to the add-on by device id, the Spider thermostat uses the new temperature properties. Older Home Assistant versions keep working.
