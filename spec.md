## Purpose
The MVP is a single-user desktop application for residential construction estimators. It uses on-device vision AI to extract measurements and material callouts from home plans, then uses deterministic calculations to produce structural material quantity estimates for estimator review. It does not replace structural design, code review, or professional judgment, and it does not estimate material costs.

## Inputs
- A plan set for one home, supplied as a multi-page PDF or as one or more PNG/JPEG images.
- Clarifications and corrected measurements entered by the estimator during review.
- Estimator-confirmed waste factors for applicable material groups or assemblies.
- Plan dimensions may be provided in US customary or metric units. The application normalizes values for calculation and labels all displayed quantities with their units.

The application preserves PDF page order. Estimators can arrange uploaded images into plan order before processing.

## Calculations

### Calculation and review rules

- The on-device AI extracts candidate values; the deterministic calculation engine computes quantities from values that the estimator has confirmed.
- Do not invent missing dimensions or silently treat uncertain values as confirmed. Mark affected items as incomplete and request clarification.
- Show the source page, extracted or edited value, unit, and confidence/evidence note for each measurement used in an estimate.
- Keep full precision during calculations. Display lengths, areas, volumes, and board feet to two decimal places. Round orderable piece counts and sheet counts up to whole items after applying waste.
- Waste factors are explicit estimator inputs. Show the selected factor and apply it once to the relevant base quantity; do not silently select a factor. Existing guidance ranges may be shown as reference.
- All quantities in the estimate, review screen, and exports include a unit label.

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
- An itemized estimate grouped by concrete, wood framing, cold-formed steel framing, and sheathing/board materials.
- Each line item shows the material or assembly, base quantity, waste factor when applicable, final quantity, unit, key dimensions/assumptions, source plan page, and review status.
- Show incomplete items as needing estimator input; do not present an unconfirmed final quantity for them. The estimate cannot be finalized until all required inputs are resolved or explicitly excluded by the estimator.
- Show the total home square footage when it can be derived from confirmed measurements.
- Allow the estimator to review and edit measurements and assumptions, with quantities recalculated after edits.
- Export the same finalized estimate as a PDF report and CSV file. The CSV contains one row per line item and includes the estimate group, item, base quantity, waste factor, final quantity, unit, source page, assumptions, and review status.

## Out of scope
- Returning any materials that are not structural, such as electrical, plumbing, mechanical, drywall, etc.
- Showing the user the set of plans after the user has uploaded them.
- Estimating cost of materials
- Structural design, code compliance checks, or approving a design.
- Multi-user accounts, shared projects, team workflows, or cloud storage.

## Users 
 - This tool will be used by construction estimators who work at residential contracting companies.
 - They will know how homes are built. They will know the basics of estimating and how to estimate a home.

## Screens
- **Project and upload:** Create or open a local project, choose a PDF or image set, and add plan notes or clarifications.
- **Processing:** Show progress while pages are prepared and analyzed. Allow cancellation and report unsupported or unreadable files clearly.
- **Review:** Show extracted measurements, material callouts, source-page references, confidence/evidence notes, and clarification requests. Do not display the uploaded plan set in the application. Let the estimator edit values and rerun calculations.
- **Estimate:** Show grouped itemized quantities, units, assumptions, incomplete items, and export actions for PDF and CSV. Let the estimator finalize only when required inputs are resolved.

## Platform and Structure
This will be a single-user desktop application. It will run on the estimator's computer and will not include shared projects, team workflows, or user accounts.

- **Application language and interface:** Python will provide the application logic, and PySide6 will provide the desktop user interface.
- **Plan files and project data:** Accept multi-page PDF plans and PNG/JPEG images. Store project data, estimator clarifications, extracted measurements, estimates, and export metadata in a local SQLite database. Store imported plans and generated exports on the estimator's computer.
- **Estimating engine:** Python performs calculations from the formulas and rounding rules in this specification. Keep calculation inputs and results separate from AI interpretation so estimates can be checked and repeated.
- **On-device AI:** Prepare plan pages locally and pass them only to a vision-capable model running on the estimator's computer. The model returns structured measurements, material details, source-page references, and confidence/evidence notes. Do not send plan content, extracted values, or project data to an external service.
- **Estimator review:** Estimators can review and edit AI-extracted measurements and assumptions. Show the inputs used in every calculation. Missing or uncertain required values trigger clarification and prevent finalization until resolved.
- **Local-first operation:** Core import, review, calculation, storage, and export functions work without an internet connection when the local model is available. If the model is unavailable, explain the issue and allow manual measurement entry and deterministic calculation.
- **Project lifecycle:** Persist projects and estimates locally between sessions. Provide an explicit project deletion action that removes its database records, imported plan files, and generated exports after confirmation.
- **Failures:** Report unsupported or corrupt files, unreadable pages, unavailable local AI, and local storage/export failures in the interface. Preserve the project and any confirmed inputs when processing fails; do not report a failed operation as successful.

## Acceptance criteria

1. A 20 ft × 30 ft slab that is 4 in thick calculates to 200 ft³ and 7.41 yd³.
2. A 30 ft wall with studs at 16 in on center calculates to 24 studs and 90 linear ft of plates.
3. A 30 ft × 40 ft house with 9 ft walls, 4 × 8 ft sheets, and 10% waste calculates to 44 wall sheets.
4. A 30 ft × 40 ft footprint with 2 ft overhangs on all sides, a 6/12 roof pitch, 4 × 8 ft sheets, and 10% waste calculates to 58 roof sheets.
5. The estimator can import a multi-page PDF and PNG/JPEG plan images; unsupported or corrupt inputs produce a clear error without losing the project.
6. When a required measurement is missing or uncertain, the application asks for estimator clarification, does not invent a value, and prevents finalization until resolved or excluded.
7. Editing a confirmed measurement recalculates affected quantities and displays the inputs and formula used.
8. PDF and CSV exports match the finalized estimate shown in the application, including units, waste factors, assumptions, and review status.
9. With the local model available, plan processing and estimating work without network access; no plan or project data is transmitted externally.
10. Closing and reopening the application preserves local projects. Deleting a project removes its local project data and associated files after confirmation.

## Look and Feel

### Visual direction

- Use a clean, professional estimator workspace.
- Prioritize clarity, legibility, and a calm, credible appearance over decorative construction motifs.

### Theme

- Provide light and dark themes with an in-app switch.
- Remember the estimator's theme choice between sessions.
- Maintain readable contrast in both themes and do not rely on color alone to communicate a status.

### Color palette

- Use restrained blueprint blue for primary actions, selected navigation/items, links, and focus indicators.
- Use neutral surfaces and text colors that preserve clear hierarchy in both themes.
- Keep status colors distinct from the primary accent and pair them with text or icons.

### Typography

- Use a platform-native sans-serif typeface for interface text.
- Establish a clear hierarchy for screen titles, section headings, labels, and supporting text.
- Keep quantity values and their unit labels easy to scan; avoid condensed or decorative typefaces.

### Layout and information density

- Use balanced density: fit useful estimate rows on screen while keeping controls and sections comfortably spaced.
- Align numeric values consistently and keep each value close to its unit label.
- Group related measurements, assumptions, and quantities; avoid crowding the estimate with decorative elements.

### Navigation

- Use a persistent left sidebar to move between project, upload, review, and estimate views.
- Clearly mark the current view and indicate incomplete or attention-needed sections without relying on color alone.
- Preserve draft work when moving between views, and warn before discarding unsaved edits.

### Estimate screen composition

- Place a concise estimate summary above the detailed results.
- Organize line items in grouped tables for concrete, wood framing, cold-formed steel, and sheathing/board materials.
- Keep assumptions and calculation details available from the related line item without displaying uploaded plan pages.
- Make incomplete and clarification-needed items easy to distinguish from confirmed quantities.

### Icons and controls

- Use text labels alone for navigation and primary actions; do not use decorative or icon-only controls.
- Keep button labels specific and action-oriented so estimators can tell what will happen before selecting them.

### Processing feedback

- Show one overall progress bar with concise status text and a clearly labeled cancel action.
- Do not use a multi-stage timeline or per-page progress display.
- Clearly distinguish completed processing from cancellation or failure.

### Surface style

- Use flat neutral surfaces with subtle dividers to separate sections and table groups.
- Avoid raised cards, heavy shadows, and decorative panel treatments.
- Keep the estimate summary visually distinct through typography and spacing rather than elevation.
