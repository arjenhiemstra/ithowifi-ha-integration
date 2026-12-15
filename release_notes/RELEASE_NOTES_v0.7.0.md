## New feature

- **Itho Spider room thermostats as climate entities.** A Spider the add-on knows as a thermostat shows up as a `climate` entity with the room temperature, the target temperature and whether it is heating. Setting the target temperature sends the setpoint to the Spider over RF. A battery Spider only listens now and then, so a new setpoint can take a few minutes to apply; touching the Spider's display applies it at once. Until the Spider confirms, the entity shows the requested value.
- **You choose which Spiders.** A new **Thermostats** step in the setup wizard and the options flow lists the Spiders the add-on has found, all ticked by default. A Spider found later is offered through a Repairs notification; ignore it if you don't want it.

Requires IthoWiFi add-on firmware 3.3.0-beta3 or newer with an RF module, and a Spider added through the Spider wizard on the add-on's RF remotes page. With older firmware or without a Spider nothing changes: no step, no entities, no notifications.
