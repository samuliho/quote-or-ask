# How this shop prices a part

Cost is the sum of the lines below for the whole order of n parts. Do not round between the steps.

Price: unit price = cost x (1 + `markup`) / n, rounded to cents. If unit price x n is under
`minimum_order`, the unit price is `minimum_order` / n, rounded up to cents.

## When there is no price

- Ask when quantity, material, thickness (sheet metal only) or a needed file unit is missing or
  unclear, when the email, the drawing and the file disagree, or when the file has a fault.
- Refer when the material, thickness or size is not covered by the rates, or when the customer
  demands something these rates do not price.
- If the customer names no infill, use `default_infill`. That needs no question.

## Reading part.yaml

Lengths are in mm, areas in mm2 and volumes in mm3. If `units_known` is false, the file states no
unit and its numbers were read as mm. If the customer states the unit, convert first: 1 cm = 10 mm,
1 inch = 25.4 mm. If nobody states it:

- DXF: ask.
- STL: take it as mm, unless the longest side is under 5 mm or over 1000 mm. Then ask.

`open_ends` above 0 means an outline that is not closed, and `watertight: false` means a model with
holes in its surface. Ask for a corrected file in both cases. `bends` is what the DXF file shows.

## sheet_metal (DXF files)

The part must fit `laser.sheet`, and `longest_bend` must not exceed `press_brake.max_length`. The
thickness must be listed in the material's `cutting_speed`.

- Material: n x width x height x thickness x density / 1,000,000 / `sheet_utilisation` x
  `eur_per_kg`
- Laser setup: `laser.setup_minutes` at the laser's hourly rate
- Laser cutting, seconds per part: `cut_length` / 1000 / cutting speed x 60 + `contours` x
  `pierce_seconds`, at the laser's hourly rate
- Only if the part has bends: `press_brake.setup_minutes` once, and bends x `seconds_per_bend` per
  part, at the press brake's hourly rate
- Handling: `handling.seconds_per_part` per part at its hourly rate

## fdm (STL files)

Do this for each printer the part fits, and use the one with the lowest printing time x machine rate
+ plates x `minutes_per_plate` x labour rate. The part stands as in the file, with size x, y, z.

- Parts per plate: floor((X + gap) / (x + gap)) x floor((Y + gap) / (y + gap)) for a plate X x Y, or
  the same with x and y swapped if that is more. z must fit the height.
- Plates: n / parts per plate, rounded up
- Shell = the smaller of volume and area x `wall`
- Plastic per part = (shell + (volume - shell) x infill %) x (1 + `material_waste`)
- Printing time in seconds = n x plastic / `flow` + plates x z / `layer` x `seconds_per_layer`

Cost lines. The first three are divided by (1 - `failure_rate`):

- Filament: n x plastic / 1000 x density / 1000 x `eur_per_kg`
- Printing: printing time at the printer's hourly rate
- Plate changes: plates x `minutes_per_plate` at the labour rate
- Finishing: n x `seconds_per_part` at the labour rate

## powder_bed (STL files)

The part must fit `build` in some orientation.

- Room for one part = the larger of volume / `packing.expected` and
  (x + gap) x (y + gap) x (z + gap) / 2
- Share of a build = n x room / build volume, but at least `minimum_share`. It can be above 1.
- Fused = n x volume in cm3. Loose = share x build volume in cm3 - fused, at least 0.
- Powder: (fused x `part_density` + loose x `bulk_density` x `refresh`) / 1000 x `eur_per_kg`
- Printing and cooling: share x (`print_hours` x `print_eur_per_hour` + `cooling_hours` x
  `cooling_eur_per_hour`)
- Unpacking: share x `labour_minutes_per_build` at the labour rate
- Finishing: n x `seconds_per_part` at the labour rate
