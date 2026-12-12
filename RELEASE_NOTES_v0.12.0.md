## New feature

- **Heat pump faults.** On a WPU the device gets a **Fault** binary sensor (problem class, on while the unit reports an active fault) and a **Current fault** sensor with the decoded fault texts, "no fault" when there is none. Both carry the active and reported fault lists (code and text) as attributes, the same data the MQTT discovery entities of the add-on publish. Needs add-on firmware 3.4.0-beta1 or newer; on older firmware the entities are not created.
