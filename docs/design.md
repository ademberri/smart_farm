# Dashboard design

Fieldwise is a small soil monitoring demo, intended to make a sensor → HDFS → Spark
pipeline understandable by interacting with a farm rather than reading a console.

## Visual system

- Canvas: mist `#f5f7f5`; surfaces: white `#ffffff`.
- Navigation and text: pine `#203f35` and graphite `#25352e`.
- Active controls: leaf `#46725d`; secondary zone: slate blue `#6e8fa6`.
- Third zone and attention: harvest `#bd8b46`; alert: brick `#bc5547`.
- Typography: locally served DM Sans for headings, interface text, and tabular data.
- Left-aligned content, generous outer margins, compact data labels in sentence case.

## Layout

```
navigation | farm heading                           live / pause
           | three farm-wide measurements
           | illustrated selectable farm | selected zone + simulation
           | moisture chart             | soil observations
           | sensor → HDFS → Spark → dashboard
```

The memorable element is an original SVG field plan: three planted parcels, an access
lane, and sensor markers. It represents the simulation's zones, not a geographic map.
Quiet rectangular panels keep graphs and values readable. Each zone has a persistent
color used in the map, selection controls, and chart.

The initial idea of a generic row of health score cards was replaced with the field
plan and concrete soil measurements. We do not invent a numeric health score.
The pipeline and readings have their own views so the overview stays focused on soil,
while the project's actual learning objective is one click away.

## Behavior

- All displayed readings come from Spark; startup has an explicit empty state.
- Selecting a parcel changes the detail panel and the target of scenario controls.
- Sensor controls acknowledge the request separately from processed soil results.
- Stale readings and disconnected services remain visible and clearly labeled.
- Keyboard navigation, visible focus, chart text alternatives, narrow-screen layouts,
  and reduced-motion support are required.
