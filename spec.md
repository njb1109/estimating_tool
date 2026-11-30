## Purpose
A desktop app for residential construction estimators that takes in a set of plans and uses a local AI to read the plans and output the estimated quantities of structural materials needed for the home.

## Inputs
The user inputs a file with all of the plans for the home. They also input any further clarifications the AI needs to output the quantities needed.

## Calculations

### Concrete quantities

#### Unit conversions

| Unit | Equivalent |
| --- | --- |
| 1 cubic yard | 27 ft³ |
| 1 m³ | 1.308 yd³ |

#### Shape volume formulas

Use feet for dimensions. For volume in cubic yards, divide the cubic-foot result by 27.

| Element | Volume in ft³ | Conversion to yd³ |
| --- | --- | --- |
| Slab, footing, or wall | L × W × T | (L × W × T) ÷ 27 |
| Round column | π × (D ÷ 2)² × H | Divide by 27 |
| Rectangular column | L × W × H | Divide by 27 |
| Stairs (approximate) | Sum (½ × run × rise × width) for each step, then add landing slab | Divide by 27 |
| Triangular section | ½ × base × height × length | Divide by 27 |

Blueprint thickness is usually given in inches; convert it to feet by dividing by 12.

**Example:** For a 20 ft × 30 ft slab that is 4 in thick:

1. Volume = 20 × 30 × (4 ÷ 12) = 200 ft³.
2. Volume = 200 ÷ 27 = 7.41 yd³.

#### Blueprint takeoff

1. Find the plan scale (for example, 1/4 in = 1 ft). At that scale, a 5 in line represents 5 ÷ 0.25 = 20 ft.
2. Use the plan view for length and width, and section or elevation views for thickness, depth, and height.
3. Break the structure into simple shapes (footings, stem walls, slabs, piers), calculate each, and add the volumes.
4. Subtract large wall openings such as doors, windows, and blockouts.

#### Order quantity and waste

- Total yd³ = (sum of all volumes) × (1 + waste factor).
- Slab shortcut: yd³ = (L × W × thickness in inches) ÷ 324.
- Quick check: a 4 in slab needs about 1 yd³ per 81 ft² of area.

### Wood framing

#### Board feet

Board feet = (T in × W in × L ft) ÷ 12.

**Example:** One 2 × 4 that is 8 ft long (nominal sizing is used for lumber pricing):

Board feet = (2 × 4 × 8) ÷ 12 = 5.33 BF.

Lumber is priced per board foot or per piece/linear foot, so counting pieces may be simpler.

#### Walls and openings

**Stud count**

- Studs = (wall length in ft × 12 ÷ spacing in inches) + 1.
- At 16 in on center: studs ≈ (L × 0.75) + 1.
- At 24 in on center: studs ≈ (L × 0.5) + 1.
- Add extras for each corner (+2), each T-intersection (+1 to 2), and each door or window opening.
- Plates: doubled top plate plus bottom plate = 3 × wall length in linear feet.

**Example:** A 30 ft wall at 16 in on center:

Studs = (30 × 0.75) + 1 = 23.5, rounded up to 24 studs. Plates = 3 × 30 = 90 linear ft (about 10 pieces of 10 ft or 12 pieces of 8 ft).

**Openings**

- Per opening: 2 king studs + 2 jack/trimmer studs + header + sill for windows + cripple studs above/below.
- Header size depends on span and load; check the plans or code. A typical header may use 2 pieces of 2 × 8, 2 × 10, or 2 × 12, plus a 1/2 in plywood spacer for 2 × 4 walls.
- Subtract the studs that would have been used in the opening width, then add the opening framing.

#### Floors and roofs

**Floor joists**

- Joists = (building length in ft × 12 ÷ spacing in inches) + 1.
- Rim/band joist: 2 × perimeter in linear feet.
- Add doubled joists under bearing walls, around stairwells, and at openings.
- Blocking or bridging: roughly one row per 8 ft of span.

**Roof rafters**

- Rafters = (ridge length × 12 ÷ spacing in inches + 1) × 2 sides.
- Rafter length = run ÷ cos(pitch angle), or use the pitch factor:

| Pitch | Multiplier on horizontal run |
| --- | --- |
| 4/12 | 1.054 |
| 6/12 | 1.118 |
| 8/12 | 1.202 |
| 12/12 | 1.414 |

Add the overhang to the rafter length. For trusses, count one per spacing interval (usually 24 in on center) plus one for the end.

#### Sheathing, waste, and hardware

- Sheets = area in ft² ÷ 32 (a 4 × 8 sheet covers 32 ft²).
- Walls: sheets = (wall length × height) ÷ 32, minus large openings.
- Floors and roofs: use surface area; for roofs, multiply plan area by the pitch factor above.
- Waste: simple rectangular framing, 5% to 10%; complex layouts, lots of cuts, or hip roofs, 10% to 15%.
- Round up to whole pieces and standard lengths: 8 ft, 10 ft, 12 ft, 14 ft, or 16 ft.

**Fasteners and hardware (rough guides)**

- Framing nails: about 20 to 25 lb per 1,000 board feet.
- Joist hangers: one per joist end at a ledger or beam.
- Hurricane ties: one per rafter or truss, where required by code.

#### Wood estimating workflow

1. Take the scale from the plan and measure each wall, floor, and roof section.
2. Count studs, joists, and rafters from the spacing callouts (16 in or 24 in on center).
3. List openings and add their framing.
4. Calculate sheathing area.
5. Add waste, round to stock lengths, and build the order list by size and length.

### Cold-formed steel framing

#### Reading member designations

**Example:** 362S162-33

| Part | Meaning |
| --- | --- |
| 362 | Web depth (3-5/8 in) |
| S | Stud (T = track, J = joist) |
| 162 | Flange width (1-5/8 in) |
| 33 | Thickness in mils (0.033 in) |

| Gauge | Thickness in mils |
| --- | --- |
| 25 ga | 18 |
| 20 ga (drywall) | 30 |
| 20 ga (structural) | 33 |
| 18 ga | 43 |
| 16 ga | 54 |
| 14 ga | 68 |
| 12 ga | 97 |

#### Walls and openings

**Stud count**

- Studs = (wall length in ft × 12 ÷ spacing in inches) + 1.
- At 16 in on center: studs ≈ (L × 0.75) + 1.
- At 24 in on center: studs ≈ (L × 0.5) + 1.
- Add studs for each corner (+2 to 3), each wall intersection (+1 to 2), and each opening.
- Track = 2 × wall length (one top, one bottom); track is usually sold in 10 ft lengths.
- Studs are cut slightly short of floor-to-floor height, typically 3/8 in to 1/2 in less than the track-to-track dimension. Order stock lengths (8 ft, 10 ft, 12 ft, 14 ft, or 16 ft) to minimize drops.

**Example:** A 30 ft wall at 16 in on center and 9 ft high:

Studs = (30 × 0.75) + 1 = 23.5, or 24 studs. Track = 2 × 30 = 60 linear ft, or 6 pieces of 10 ft.

**Openings**

- Per opening: 2 king studs + 1 or 2 jack studs per side, plus header, sill track for windows, and cripple studs above and below.
- Headers are usually back-to-back C-shapes, box beams, or an L-header with track. Size is set by the structural drawings or engineer, not by rule of thumb.
- Subtract the studs that would have landed in the opening width.

#### Bracing, floors, and roofs

- Flat strap or channel bridging: roughly one row per 4 to 5 ft of wall height; follow the structural plans. A row runs the full wall length.
- Add strap or clip angles at shear walls and any X-bracing on the drawings.
- Joists = (length × 12 ÷ spacing in inches) + 1.
- Rim track = perimeter length (it caps the joist ends).
- Add web stiffeners at bearing points and concentrated loads, and extra joists at openings.
- Trusses and rafters use the same counting method as wood, with pitch multipliers of 1.054 for 4/12, 1.118 for 6/12, 1.202 for 8/12, and 1.414 for 12/12, plus overhang.

#### Fasteners, sheathing, and weight

- Use self-drilling screws (#8 to #12, usually 1/2 in to 3/4 in pan or wafer head) for framing connections.
- Stud to track: typically 2 screws per end (one per flange side).
- Screws ≈ studs × 2 ends × 2 + connections at headers, clips, and bracing; then add 10% to 15% for misses and stripped screws.
- Sheathing and drywall screws are separate. Spacing is usually 6 in on center at panel edges and 12 in on center in the field, or per spec.
- Sheets = area in ft² ÷ 32 (4 × 8 sheets), minus large openings. Sheet waste: 5% to 10%.
- Weight per linear foot = cross-sectional area in in² × 3.4.

Steel is about 490 lb/ft³, which works out to 3.4 lb per foot for each square inch of section. Manufacturer tables list the exact weight per foot for each designation. Typical CFS studs run between about 0.5 and 1.5 lb/ft depending on size and gauge. Suppliers often price by weight or by the piece.

#### Cold-formed steel waste and workflow

- Total = base quantity × (1 + waste).
- Studs and joists: 3% to 5% (precut lengths help).
- Track: 5% to 10% (cuts at openings and corners).
- Screws: 10% to 15%.
- Complex layouts or heavy cutting: add 5% more.

1. Take the scale from the plans and measure each wall, floor, and roof section.
2. Pull member sizes and gauges from the structural drawings, since they often change between walls.
3. Count studs, joists, and trusses from spacing callouts.
4. Add openings, bridging, and connection hardware.
5. Round up to stock lengths, group by designation, and build the order list.

### Sheathing and board materials

#### Sheet quantity and sizes

**Core formula**

Sheets = (surface area in ft² ÷ area per sheet) × (1 + waste).

| Sheet size | Area per sheet |
| --- | --- |
| 4 × 8 ft | 32 ft² |
| 4 × 9 ft | 36 ft² |
| 4 × 10 ft | 40 ft² |
| 4 × 12 ft | 48 ft² |

#### Walls

- Area = wall length × wall height for each wall, then add the areas.
- Subtract large openings (typically anything over about 20 to 30 ft², like garage doors and big windows). Ignore small windows and doors; the cuts they require roughly offset the sheets saved.
- Gable ends: add the triangle, ½ × base × height.
- Rim/band area: include it if the sheathing wraps over the floor system; add the floor thickness (usually 9 in to 12 in) to the wall height.

**Example:** A 30 ft × 40 ft house, 9 ft walls, and 4 × 8 ft sheets:

- Perimeter = 2 × (30 + 40) = 140 ft.
- Area = 140 × 9 = 1,260 ft².
- Sheets = 1,260 ÷ 32 = 39.4; with 10% waste = 43.3, so order 44 sheets.

#### Roofs

- Plan area × pitch factor = actual roof surface area.
- Include overhangs by adding them to the plan dimensions before multiplying.
- Gable roof: two planes, each (rafter length × building length). Hip roofs use the same area calculation on a plan basis, but expect more waste from angled cuts.

| Pitch | Multiplier |
| --- | --- |
| 4/12 | 1.054 |
| 6/12 | 1.118 |
| 8/12 | 1.202 |
| 12/12 | 1.414 |

**Example:** A 30 ft × 40 ft footprint with 2 ft overhangs on all sides and a 6/12 pitch:

- Plan area = 34 × 44 = 1,496 ft².
- Surface area = 1,496 × 1.118 = 1,672.6 ft².
- Sheets = 1,672.6 ÷ 32 = 52.3; with 10% waste = 57.5, so order 58 sheets.

#### Floors and subfloor

- Area = floor length × floor width, then divide by 32.
- Subtract stairwells and other large openings.
- Tongue-and-groove subfloor panels are sized 47-1/2 in × 95-1/2 in, so coverage is slightly less than the nominal 32 ft² per sheet. Many estimators add 2% to 3% extra.

#### Waste factors and other checks

| Application | Waste |
| --- | --- |
| Simple rectangular walls or floors | 5% to 8% |
| Typical houses with some cuts | 10% |
| Roofs with hips, valleys, and dormers | 12% to 15% |
| Diagonal installation | Add about 5% more |

- Orientation: walls sheathed with the 8 ft side vertical need fewer cuts on 8 ft walls. If walls are 9 ft or 10 ft, a longer sheet (4 × 9 ft or 4 × 10 ft) cuts waste.
- Thickness by use: 7/16 in or 1/2 in for walls and roofs (rafters at 16 in or 24 in on center), 3/4 in for subfloor. Check structural plans and span ratings.
- Shear walls: plans may require specific panel thickness, nailing pattern, or blocking at panel edges. Follow the drawings.
- Fasteners: sheathing nails or screws at 6 in on center along edges and 12 in on center in the field are common. At that spacing, allow roughly 70 to 80 fasteners per 4 × 8 ft sheet, or about 2.5 per ft² of sheathing.
- Sheet orientation and joints: stagger panel joints and leave 1/8 in gaps at edges for expansion.


## Outputs
The estimated quantities of the structural materials needed for the home

Total square footage of the home

## Out of scope
- Returning any materials that are not structural, such as electrical, plumbing, mechanical, drywall, etc.
- Showing the user the set of plans after the user has uploaded them.
- Estimating cost of materials

## Users 
 - This tool will be used by construction estimators who work at residential contracting companies.
 - They will know how homes are built. They will know the basics of estimating and how to estimate a home.

## Screens
- The first screen that pulls up is the title screen. It says the name of the app and a box in the middle that says "upload your file." When the user clicks on this the file explorer for the user's computer will pull up. The user will then select the plans and it will go into the app.
- Another screen will pull up that says the app is processing the plans and calculating the estimates.
- The third screen will display the results. It will show the quantities for each material.

## Platform and Structure
This will be a single-user desktop application. It will run on the estimator's computer and will not include shared projects, team workflows, or user accounts.

- **Application language and interface:** Python will provide the application logic, and PySide6 will provide the desktop user interface.
- **Plan files and project data:** The application will accept plan files from the user's computer. SQLite will store local project information, estimator clarifications, extracted measurements, and final quantity estimates.
- **Estimating engine:** Python code will perform the quantity calculations from the formulas and rounding rules in this specification. It will keep the calculation results separate from AI interpretation so the results can be checked and repeated.
- **AI-assisted plan review:** The application will convert relevant plan pages into images or otherwise provide them to a vision-capable AI service. The AI will return structured measurements, material details, and confidence notes for the application to review.
- **Estimator review:** Before an estimate is finalized, the estimator can review and edit AI-extracted measurements, assumptions, and material quantities. The application will show the inputs used in every calculation.
- **Local-first operation:** Project records and uploaded plan files will remain on the estimator's computer. An internet connection will only be required when an external AI service is used.
