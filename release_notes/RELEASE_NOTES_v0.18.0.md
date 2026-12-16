## New features

- **HRU card for units on RF.** The HRU overview card and its **System overview** sensor now also work for a heat recovery unit that the add-on reaches over RF only (RF standalone: HRU 400, Orcon heat recovery units). The card draws the temperatures, fan speeds or airflows, bypass and heat recovery percentage from the RF status of the chosen RF source, and the remaining filter days when the add-on requests the filter status (firmware 3.4.0-beta4). The sensor is created when that source reports a supply temperature; reload the integration when the unit was not heard yet at startup.

## Fixes

- **HRU card: HRU 350 and HRU ECO.** These units measure in two places, both behind the heat exchanger. The card now shows those as "supply to house" and "exhaust air out" and leaves out the room and outdoor temperatures the unit only repeats. The frost protection pill follows the unit status, and a negative speed or a humidity above 100 % is not shown.
- **HRU card: HRU 250-300.** The bypass was drawn the wrong way round: this unit reports 100 during heat recovery and 0 during summer bypass. Temperatures that a unit without those sensors reports as fixed values (22, 10 and 10 °C) are left out. The outdoor air temperature then comes from the sensor behind the frost valve ("mixed outside air").
