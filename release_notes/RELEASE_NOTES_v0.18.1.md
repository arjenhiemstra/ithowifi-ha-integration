## Fixes

- **Cards: dashboard stutter on a phone.** The animations of the HRU, heat pump and DemandFlow cards kept the browser busy on every frame, also when the card was out of view. On a phone that could make a whole dashboard stutter while scrolling. The animations now pause while the card is out of view, while the dashboard is scrolled and when the device asks for reduced motion.

## New

- **Cards: animation setting and visual editor.** The HRU, heat pump and DemandFlow cards have a visual editor with their options (entity or device, title, tiles or unused zones) and a new switch to turn the animation off. In YAML: `animation: false`.

Reload the dashboard page after the update; an open page keeps the old card until then.
