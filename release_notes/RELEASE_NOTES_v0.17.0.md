## New features

- **DemandFlow / QualityFlow overview card.** `custom:itho-demandflow-card` ("Itho DemandFlow / QualityFlow" in the card picker): fan unit, plenum with its CO2, the twelve valves with their position and the rooms with CO2, airflow and humidity, as on the add-on's landing page. `unused_zones: false` hides the zones without values. It reads a new **System overview** diagnostic sensor on the add-on. Needs add-on firmware 3.4.0-beta3 or newer.

- **HRU overview card.** A third Lovelace card, `custom:itho-hru-card` ("Itho heat recovery unit" in the card picker), for the HRU 350, HRU ECO, HRU 250/300 and HRU 200: the heat exchanger with the four air flows and their temperatures, both fans, bypass, frost valve and a calculated heat recovery percentage, with tiles for CO2, humidity, balance and the filter counter. It reads a new **System overview** diagnostic sensor on the add-on. Works with any firmware the integration supports; the same drawing is on the add-on's landing page from 3.4.0-beta3.

- **Autotemp overview card.** The integration ships a second Lovelace card, `custom:itho-autotemp-card` ("Itho Autotemp" in the card picker): the system overview of the add-on's landing page with the heat source, one manifold per distributor with its twelve valves and the rooms with temperature, setpoint and heating power. A master Autotemp with sub distributors shows all distributors in one card. The card reads a new **System overview** diagnostic sensor on the add-on, so it works whatever sensors are selected. Needs add-on firmware 3.4.0 or newer.

- **DemandFlow / QualityFlow zones.** On a DemandFlow the integration creates one device per zone the unit reports values for, named after the name given on the add-on's landing page or the unit's own zone name (extractor hood, kitchen, toilet, living rooms, laundry room, bathrooms, bedrooms). Each zone device has CO2, valve position, airflow and, where the unit reports it, humidity. The add-on device gets a "DemandFlow status" text sensor (setting, fault and fan percentages as attributes) and a "Plenum CO2" sensor. Needs add-on firmware 3.4.0-beta3 or newer; older firmware simply gets no zone entities.

## Fix

- **Per-remote temperature sensors.** The temperature, dew point and setpoint of a remote selected as sensor source were divided by 100 (21.5 °C showed as 0.22 °C). The add-on already reports degrees, so the values are now used as they come.
