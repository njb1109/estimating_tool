## Purpose
A desktop app for residential construction estimators that takes in a set of plans and uses a local AI to read the plans and output the estimated quantities of structural materials needed for the home.

## Inputs
The user inputs a file with all of the plans for the home. They also input any further clarifications the AI needs to output the quantities needed.

## Calculations
1 cubic yard = 27 ft³
1 m³ = 1.308 yd³

Basic formulas (dimensions in feet)

Element	Volume (ft³)	Cubic yards
Slab / footing / wall	L × W × T	(L × W × T) ÷ 27
Column (round)	π × (D/2)² × H	÷ 27
Column (rectangular)	L × W × H	÷ 27
Stairs (approx.)	½ × run × rise × width per step, summed, plus landing slab	÷ 27
Triangular section	½ × base × height × length	÷ 27

Thickness is usually given in inches on a blueprint, so divide by 12 first. Example: a 20 ft × 30 ft slab, 4 in thick:

Volume = 20 × 30 × (4 ÷ 12) = 200 ft³ → 200 ÷ 27 = 7.41 yd³

Reading the blueprint

Find the scale (e.g., 1/4" = 1'-0"). Measure the plan and multiply: a 5" line at 1/4" scale = 5 ÷ 0.25 = 20 ft.
Use the plan view for length and width, and the section or elevation views for thickness, depth and height.
Break the structure into simple shapes (footings, stem walls, slabs, piers), calculate each, then add them up.
Subtract openings (doors, windows, blockouts) from walls if they're large.

Total order quantity
Total yd³ = (sum of all volumes) × (1 + waste factor)
Rough shortcut for slabs: yd³ = (L × W × thickness in inches) ÷ 324
Quick check: A 4" slab needs about 1 yd³ per 81 ft² of area.

Board foot formula

Board feet = (T in × W in × L ft) ÷ 12

Example: one 2×4 that's 8 ft long (actual nominal sizing is used for lumber pricing): (2 × 4 × 8) ÷ 12 = 5.33 BF

Lumber is priced either per board foot or per piece/linear foot, so it's often easier to just count pieces.

Wall framing (studs)

Studs = (wall length in ft × 12 ÷ spacing in inches) + 1
16" on center: studs ≈ (L × 0.75) + 1
24" on center: studs ≈ (L × 0.5) + 1
Add extras for each corner (+2), each T-intersection (+1 to 2), and each door/window opening (see below).
Plates: top plate (doubled) + bottom plate = 3 × wall length in linear feet.

Example: a 30 ft wall at 16" OC: (30 × 0.75) + 1 = 23.5, round up to 24 studs. Plates: 3 × 30 = 90 linear ft (about 10 pieces of 10 ft or 12 pieces of 8 ft).

Openings (doors and windows)

Per opening: 2 king studs + 2 jack/trimmer studs + header + sill (windows) + cripple studs above/below
Header: size depends on span and load (check plans or code; typically 2 pieces of 2×8, 2×10 or 2×12, plus ½" plywood spacer for 2×4 walls)
Subtract the studs you would have used in the opening width, then add the opening framing

Floor framing (joists)

Joists = (building length in ft × 12 ÷ spacing) + 1
Rim/band joist: 2 × perimeter in linear feet
Add doubled joists under bearing walls, around stairwells, and at openings
Blocking or bridging: roughly one row per 8 ft of span

Roof framing (rafters)

Rafters = (ridge length × 12 ÷ spacing + 1) × 2 sides
Rafter length = run ÷ cos(pitch angle), or use the pitch factor:
Pitch	Multiplier on horizontal run
4/12	1.054
6/12	1.118
8/12	1.202
12/12	1.414
Add the overhang to the rafter length. Trusses are simpler: count one per spacing interval (usually 24" OC) plus one for the end.

Sheathing (plywood/OSB)

Sheets = (area ft²) ÷ 32 (a 4×8 sheet covers 32 ft²)
Walls: sheets = (wall length × height) ÷ 32, minus large openings
Floors and roofs: use the surface area, and for roofs multiply plan area by the pitch factor above

Waste factor

Total = base quantity × (1 + waste)

Simple rectangular framing: 5-10%
Complex layouts, lots of cuts, or hip roofs: 10-15%
Always round up to whole pieces and standard lengths (8, 10, 12, 14, 16 ft)

Fasteners and hardware (rough guides)

Framing nails: about 20-25 lb per 1,000 board feet
Joist hangers: one per joist end at a ledger or beam
Hurricane ties: one per rafter or truss, where required by code

Estimating workflow

Take the scale from the plan and measure each wall, floor, and roof section.
Count studs, joists, and rafters from the spacing callouts (16" or 24" OC).
List openings and add their framing.
Calculate sheathing area.
Add waste, round to stock lengths, and build the order list by size and length.



Reading the member designation

Example: 362S162-33

362 = web depth (3-5/8")
S = stud (T = track, J = joist)
162 = flange width (1-5/8")
33 = thickness in mils (0.033")
Gauge	Thickness (mil)
25 ga	18
20 ga (drywall)	30
20 ga (structural)	33
18 ga	43
16 ga	54
14 ga	68
12 ga	97

Wall framing

Studs = (wall length in ft × 12 ÷ spacing in inches) + 1
16" OC: studs ≈ (L × 0.75) + 1
24" OC: studs ≈ (L × 0.5) + 1
Add studs for each corner (+2 to 3), each wall intersection (+1 to 2), and each opening (see below).
Track = 2 × wall length (one top, one bottom), usually sold in 10 ft lengths.
Studs are cut slightly short of floor-to-floor height, typically 3/8" to 1/2" less than the track-to-track dimension, so they slip into the track. Order stock lengths (8, 10, 12, 14, 16 ft) to minimize drops.

Example: a 30 ft wall at 16" OC, 9 ft high: (30 × 0.75) + 1 = 23.5, so 24 studs. Track: 2 × 30 = 60 lf, or 6 pieces of 10 ft.

Openings

Per opening: 2 king studs + 1 or 2 jack studs per side, plus header, sill track (windows), and cripple studs above and below.
Headers are usually back-to-back C-shapes, box beams, or an L-header with track. Size is set by the structural drawings or engineer, not by rule of thumb.
Subtract the studs that would have landed in the opening width.

Bracing and bridging

Flat strap or channel bridging: roughly one row per 4 to 5 ft of wall height, but follow the structural plans. A row runs the full wall length.
Add strap or clip angles at shear walls and any X-bracing on the drawings.

Floor and roof members

Joists = (length × 12 ÷ spacing) + 1
Rim track = perimeter length (it caps the joist ends)
Add web stiffeners at bearing points and concentrated loads, and extra joists at openings.
Trusses and rafters: use the same counting method as wood, with the pitch multipliers (4/12 = 1.054, 6/12 = 1.118, 8/12 = 1.202, 12/12 = 1.414) plus overhang.

Fasteners

Self-drilling screws (#8 to #12, usually 1/2" to 3/4" pan or wafer head) for framing connections.
Stud to track: typically 2 screws per end (one per flange side).
Count: screws ≈ studs × 2 ends × 2 + connections at headers, clips, and bracing, then add 10% to 15% for misses and stripped screws.
Sheathing and drywall screws are separate. Spacing is usually 6" OC at panel edges and 12" OC in the field, or per spec.

Sheathing and board

Sheets = area ft² ÷ 32 (4×8 sheets), minus large openings
Waste for sheets: 5% to 10%

Weight (for shipping, cost or load checks)

Weight per linear foot = cross-sectional area (in²) × 3.4

Steel is about 490 lb/ft³, which works out to 3.4 lb per foot for each square inch of section. Manufacturer tables list the exact weight per foot for each designation. Typical CFS studs run between about 0.5 and 1.5 lb/ft depending on size and gauge. Suppliers often price by weight or by the piece.

Waste factor

Total = base quantity × (1 + waste)

Studs and joists: 3% to 5% (precut lengths help)
Track: 5% to 10% (cuts at openings and corners)
Screws: 10% to 15%
Complex layouts or heavy cutting: add 5% more

Estimating workflow

Take the scale from the plans and measure each wall, floor, and roof section.
Pull member sizes and gauges from the structural drawings, since they often change between walls.
Count studs, joists, and trusses from spacing callouts.
Add openings, bridging, and connection hardware.
Round up to stock lengths, group by designation, and build the order list.




Core formula

Sheets = (surface area ft² ÷ area per sheet) × (1 + waste)

Sheet size	Area per sheet
4 × 8 ft	32 ft²
4 × 9 ft	36 ft²
4 × 10 ft	40 ft²
4 × 12 ft	48 ft²

Walls

Area = wall length × wall height, for each wall, then add them up.
Subtract large openings (typically anything over about 20 to 30 ft², like garage doors and big windows). Ignore small windows and doors. The cuts they require roughly offset the sheets you'd save.
Gable ends: add the triangle, ½ × base × height.
Rim/band area: include it if the sheathing wraps over the floor system (add the floor thickness, usually 9 to 12 in, to the wall height).

Example: a 30 ft × 40 ft house, 9 ft walls, 4 × 8 sheets.
Perimeter = 2 × (30 + 40) = 140 ft. Area = 140 × 9 = 1,260 ft².
Sheets = 1,260 ÷ 32 = 39.4, plus 10% waste = 43.3, so order 44 sheets.

Roof

Plan area × pitch factor = actual roof surface area.
Pitch	Multiplier
4/12	1.054
6/12	1.118
8/12	1.202
12/12	1.414
Include overhangs by adding them to the plan dimensions before multiplying.
Gable roof: two planes, each (rafter length × building length). Hip roofs are the same area calculation on a plan basis, but expect more waste from the angled cuts.

Example: a 30 × 40 ft footprint with 2 ft overhangs on all sides, 6/12 pitch.
Plan area = 34 × 44 = 1,496 ft². Surface area = 1,496 × 1.118 = 1,672.6 ft².
Sheets = 1,672.6 ÷ 32 = 52.3, plus 10% waste = 57.5, so order 58 sheets.

Floors / subfloor

Area = length × width of the floor, then ÷ 32.
Subtract stairwell and other large openings.
Tongue-and-groove subfloor panels are sized 47-1/2" × 95-1/2" for coverage, so you get slightly less than the nominal 32 ft² per sheet. Many estimators just add 2% to 3% extra.

Waste factors

Simple rectangular walls or floors: 5% to 8%
Typical houses with some cuts: 10%
Roofs with hips, valleys, and dormers: 12% to 15%
Diagonal installation: add about 5% more

Other checks

Orientation: Walls sheathed with the 8 ft side vertical need fewer cuts on 8 ft walls. If walls are 9 or 10 ft, a longer sheet (4 × 9 or 4 × 10) cuts waste.
Thickness by use: 7/16" or 1/2" for walls and roofs (rafters at 16" or 24" OC), 3/4" for subfloor. Check structural plans and span ratings.
Shear walls: The plans may require specific panel thickness, nailing pattern, or blocking at panel edges. Follow the drawings.
Fasteners: Sheathing nails or screws at 6" OC along edges and 12" OC in the field is a common spec. Number of fasteners per sheet ≈ edge fasteners + field fasteners, roughly 70 to 80 per 4 × 8 sheet at that spacing, so a rough order is about 2.5 per ft² of sheathing.
Sheet orientation and joints: Stagger panel joints and leave 1/8" gaps at edges for expansion.


## Outputs
The estimated quantities of the structural materials needed for the home

Total square footage of the home

## Out of scope


## Users 
 - This tool will be used by construction estimators who work at residential contracting companies.
 - They will know how homes are built. They will know the basics of estimating and how to estimate a home.

## Screens
- The first screen that pulls up is the title screen. It says the name of the app and a box in the middle that says "upload your file." When the user clicks on this the file explorer for the user's computer will pull up. The user will then select the plans and it will go into the app.
- Another screen will pull up that says the app is processing the plans and calculating the estimates.
- The third screen will display the results. It will show the quantities for each material.

## Platform and Structure
