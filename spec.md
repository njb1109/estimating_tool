## Purpose
The MVP is a single-user desktop application for residential construction estimators. Estimators select and explicitly approve home-plan pages to send to GitHub Copilot through the Copilot SDK. The AI analyzes the approved pages and produces draft structural material quantity estimates for concrete, wood framing (including board feet), and sheathing/board materials. The estimator reviews every line before finalizing. The application does not replace structural design, code review, or professional judgment, and it does not estimate material costs.
python -m pip install -r requirements.txt
python main.py
## Inputs
- A plan set for one home, supplied as a multi-page PDF or as one or more PNG/JPEG images.
- The exact PDF/JPEG/PNG plan pages the estimator selects and explicitly approves for AI estimating.
- Optional project notes and clarifications stored locally; they are not sent to the model unless separately disclosed and approved.
- AI-generated quantities in supported US customary units. The estimator reviews the AI response before finalizing.

The application preserves PDF page order. Estimators can arrange uploaded images into plan order before page selection.

## Calculations

### Calculation and review rules

- The AI calculates draft material quantities from the approved plan pages. The local application validates the response structure, source-page references, and supported units; it does not calculate, normalize, or silently alter material quantities.
- Do not invent missing dimensions or silently treat uncertain values as confirmed. The AI must mark affected line items incomplete and return clarification questions.
- Show the source page, quantities, unit, assumptions or formula, waste factor, and review status for every AI-generated line item.
- Use US customary units only for the MVP. Accept and display feet, inches, square feet, cubic feet, cubic yards, pounds, board feet, linear feet, pieces, and sheets as applicable. Do not accept metric inputs in the MVP.
- The AI must provide base and final quantities, retaining full precision while estimating and displaying lengths, areas, volumes, and board feet to a maximum of two decimal places with unnecessary trailing zeroes removed. Every displayed quantity must include its unit.
- For countable order quantities such as pieces and sheets, the AI rounds a fractional base quantity up to the next whole item before applying waste, then rounds the final quantity up to the next whole item. Extra material is acceptable; rounding down is not.
- For continuous quantities such as concrete volume, linear feet, and board feet, the AI retains full precision, applies waste, and displays the result to a maximum of two decimal places. Do not round a continuous quantity to a whole item unless the line item is explicitly ordered as whole items.
- MVP waste factors are fixed and visible: concrete uses 3% waste; wood framing and wood sheathing/board materials use 5% waste. The AI applies waste once, after any required base-count rounding. The user interface shows the factor and the AI-reported calculation order.
- All quantities in the estimate, review screen, and exports include a unit label.

#### Implementation rules

- Each complete AI line item must include its group, material, base quantity, waste factor, final quantity, one supported unit, source plan page or pages, and concise assumptions or formula.
- Missing, conflicting, or uncertain required information produces an incomplete line item and clarification question. The AI must not substitute an example, default, or invented value.
- The local application rejects malformed responses, unsupported units, and source-page references outside the approved page list. It does not independently recalculate AI quantities.
- Every estimate starts as a draft. The estimator must explicitly acknowledge review of all line items, units, assumptions, and source pages before finalization. Estimates with incomplete items or unresolved clarification questions cannot be finalized or exported.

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

- For each opening, ask the estimator to enter or confirm the opening type, width, height, number of king studs, number of jack/trimmer studs per side, header material and size, sill requirement, and cripple-stud requirements above and below.
- Do not infer opening framing from a generic rule. Do not calculate an opening-framing quantity until the required opening-framing inputs are confirmed.
- Header size depends on span and load; the estimator must enter the size from the plans or other approved project information. The application does not design or approve headers.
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
- For perimeter wall sheathing, calculate total exterior wall length from the confirmed footprint dimensions, then multiply by confirmed wall height. Never ask the estimator to enter total wall sheathing area. Use the standard 4 × 8 ft sheet coverage (32 ft²/sheet) for wall-sheathing estimates.
- For roof sheathing, calculate plan area from confirmed footprint dimensions and overhangs, then calculate roof surface area using the confirmed pitch. Never ask the estimator to enter roof surface area or sheet coverage. Use the standard 4 × 8 ft sheet coverage (32 ft²/sheet) for roof-sheathing estimates.
- Floors: use floor surface area.
- Waste: use the fixed 5% MVP factor for wood framing and wood sheathing/board materials, including complex layouts. The estimator may record a project note explaining unusual conditions, but the MVP does not calculate a variable waste range.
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

### Cold-formed steel framing (reference only; out of MVP scope)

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

| Application | MVP waste |
| --- | --- |
| Wood walls, floors, and roofs | 5% |
| Wood board materials and subfloor | 5% |

- Orientation: walls sheathed with the 8 ft side vertical need fewer cuts on 8 ft walls. If walls are 9 ft or 10 ft, a longer sheet (4 × 9 ft or 4 × 10 ft) cuts waste.
- Thickness by use: 7/16 in or 1/2 in for walls and roofs (rafters at 16 in or 24 in on center), 3/4 in for subfloor. Check structural plans and span ratings.
- Shear walls: plans may require specific panel thickness, nailing pattern, or blocking at panel edges. Follow the drawings.
- Fasteners: sheathing nails or screws at 6 in on center along edges and 12 in on center in the field are common. At that spacing, allow roughly 70 to 80 fasteners per 4 × 8 ft sheet, or about 2.5 per ft² of sheathing.
- Sheet orientation and joints: stagger panel joints and leave 1/8 in gaps at edges for expansion.


## Outputs
- An itemized AI-generated estimate grouped by concrete, wood framing, and sheathing/board materials.
- Each line item shows the material or assembly, base quantity, waste factor when applicable, final quantity, unit, key dimensions/assumptions, source plan page, and review status.
- Show incomplete items as needing clarification; do not present an unconfirmed final quantity for them. The estimate cannot be finalized until the clarifications are resolved by selecting relevant pages and rerunning AI analysis.
- Require the estimator to acknowledge review of every complete AI line item, including quantities, units, source pages, waste, and assumptions.
- Export the same finalized estimate as a PDF report and CSV file. The PDF must be written to the selected path and contain the in-app estimate; the CSV contains one row per line item and includes the estimate group, item, base quantity, waste factor, final quantity, unit, source page, assumptions, and review status.

## Out of scope
- Returning any materials that are not structural, such as electrical, plumbing, mechanical, drywall, etc.
- Estimating cold-formed steel framing in this MVP; the following section is retained as reference material only.
- Embedding the uploaded plan set inside the application. The application may open the source PDF or image in the operating system's external viewer at the referenced page when the estimator needs to verify a measurement.
- Estimating cost of materials
- Structural design, code compliance checks, or approving a design.
- Multi-user accounts, shared projects, team workflows, or cloud storage.

## Users 
 - This tool will be used by construction estimators who work at residential contracting companies.
 - They will know how homes are built. They will know the basics of estimating and how to estimate a home.

## Screens
- **Project and upload:** Create a local project, or select a project in the Project list and click Open Project without opening another project-selection dialog. The Projects table shows project name, creation date, and last-updated date/time, with gridlines between rows and columns. The button highlights blue while a project is selected; opening it displays the Upload screen and selects Upload in the sidebar. A selected project can also be deleted without opening it, after confirmation. Creating a project displays the Upload screen and highlights Upload in the sidebar. The Upload table shows filename, file type, page count, file size, date added, and notes, with gridlines between rows and columns; the table uses available width so the Notes column remains visible and wraps long notes. Imported plans are stored with their owning project and are listed only while that project is active; opening another project shows only its plans. Clicking an upload's checkbox toggles its analysis selection and selects its row for other upload actions. Select an upload, enter a note or clarification, and press Enter to append it to that upload's Notes entry. A Manage Notes action beside the input lets the estimator edit or delete individual notes for the selected upload.
- **Online plan analysis and estimating:** Prepare selected PDF pages or images locally and show them in a checkable page list with no pages selected by default. Include a **Select All** control that changes to **Select None** when all pages are checked. Before any request, show the exact source filenames and page numbers in a scrollable list and request explicit permission to send them to GitHub Copilot through the Copilot SDK. Declining or cancelling sends no plan image and starts no request. After approval, send only the selected prepared images and ask the model to estimate concrete, wood framing (including board feet), and sheathing/board quantities from visible plan information. Do not ask the model to design structural elements or infer missing dimensions. Require structured line items with base/final quantities, a fixed waste factor, a supported US customary unit, exact approved source-page references, assumptions/formulas, and clarification questions for incomplete work. Default to Copilot's `auto` model selection; allow a configured model when supported. Use the user's Copilot CLI sign-in; do not ask for or store an API key. Report unreadable pages, authentication, runtime, network and timeout failures, unavailable models, malformed responses, and local preparation errors clearly.
- **Review:** Show each AI-produced material estimate with its base/final quantities, unit, source page, assumptions/formula, waste factor, and review status. Keep values unconfirmed until the estimator acknowledges review of every line item. Show unresolved clarification questions and block finalization while any remain. Do not embed uploaded plans; let the estimator open the source file externally to verify referenced pages.
- **Estimate:** Show grouped AI-generated draft quantities, units, assumptions, incomplete items, clarifications, and export actions for PDF and CSV. Finalize Estimate remains separate from generating the AI draft. Only a reviewed estimate with no unresolved clarifications can be finalized or exported.

## Platform and Structure
This will be a single-user desktop application. It will run on the estimator's computer and will not include shared projects, team workflows, or user accounts.

- **Application language and interface:** Python will provide the application logic, and PySide6 will provide the desktop user interface.
- **Plan files and project data:** Accept multi-page PDF plans and PNG/JPEG images. Store projects, clarifications, AI estimates, review status, and export metadata in a local SQLite database. Store imported plans and generated files on the estimator's computer.
- **Estimating:** The AI performs material quantity calculations from only the approved prepared page images and this specification's formulas, rounding rules, units, and fixed waste factors. Python validates the response schema and page/unit references, stores the draft, and presents it for estimator review; it does not calculate or silently adjust quantities. Do not send project databases, measurements from other pages, or unrelated files as model context.
- **Online plan estimating integration:** The app uses the GitHub Copilot SDK and its Copilot CLI runtime. The model defaults to `auto` and can be configured in local application settings. The user signs in through Copilot CLI; the app does not request or store an API key. Sessions have no tools enabled. Only approved prepared page images and the estimating prompt are sent; no project database, unselected pages, or unrelated files are sent.
- **Estimator review:** Every AI estimate is a draft. The estimator reviews each line's material, quantities, unit, source pages, waste, and assumptions before acknowledging the estimate. Incomplete line items and unresolved questions block finalization and export.
- **AI safety and verification:** The model may estimate material quantities but must not perform structural design, approve code compliance, estimate prices, invent missing dimensions, or mark its own results reviewed. Source references must identify approved pages, units must be supported US customary units, and uncertain work remains incomplete pending clarification.
- **Local-first operation:** Import, page preparation, consent, storage, review, and export work locally. Producing an estimate requires network access and an authenticated Copilot CLI session. If the service is unavailable, the application reports the failure and preserves existing project data; it does not fall back to local estimating calculations.
- **Project lifecycle:** Persist projects, estimate line items, clarifications, and draft/finalized status locally between sessions. Provide an explicit project deletion action that removes its database records, imported plan files, generated exports, and locally prepared analysis images after confirmation.
- **Failures:** Report unsupported or corrupt files, unreadable pages, page-preparation errors, missing Copilot sign-in, Copilot runtime/authentication/network failures, timeouts, malformed or unsupported responses, and local storage/export failures in the interface. Preserve the project and confirmed inputs when any operation fails; do not report a failed operation as successful.

## Acceptance criteria

1. For a clearly dimensioned 20 ft × 30 ft slab with 4 in thickness, the AI draft includes a concrete volume of 200 ft³ / 7.41 yd³ before 3% waste and 206 ft³ / 7.63 yd³ after waste, with source pages and assumptions.
2. For a clearly dimensioned 30 ft wall with studs at 16 in on center, the AI draft includes 24 pieces of studs and 90 linear ft of plates before 5% waste, and the appropriate final quantities after waste.
3. For a 30 ft × 40 ft house with 9 ft walls, the AI estimates wall sheathing from the plan dimensions without asking for wall area or sheet coverage; the base is 40 sheets and final is 42 sheets after 5% waste.
4. For a 30 ft × 40 ft footprint with 2 ft overhangs on all sides and a 6/12 roof pitch, the AI estimates roof sheathing from the plan dimensions without asking for roof area or sheet coverage; the base is 53 sheets and final is 56 sheets after 5% waste.
5. The estimator can import a multi-page PDF and PNG/JPEG plan images; unsupported or corrupt inputs produce a clear error without losing the project.
6. When required information is missing or uncertain, the AI returns incomplete items and clarification questions without inventing values; the app prevents finalization until a new analysis resolves them.
7. Every AI line item shows the source page, assumptions/formula, units, base quantity, waste, and final quantity; the app does not locally recalculate or silently change the result.
8. PDF and CSV exports match the finalized estimate shown in the application, including units, waste factors, assumptions, and review status.
9. Plan import, local page preparation, consent, storage, review, and export work locally. Estimate generation requires network access; if Copilot is unavailable, the app clearly reports failure and preserves project data. No plan page is sent unless the estimator explicitly approves the exact selected pages.
10. Closing and reopening the application preserves local projects. Deleting a project removes its local project data and associated files after confirmation.
11. The estimator chooses plan pages and approves an exact filename/page list before any API request; declining sends no pages and unselected pages are never sent.
12. AI returns structured material line items and clarification questions. Each complete line item has supported units, source pages from the approved list, assumptions/formula, base quantity, waste factor, final quantity, and an initial **Needs review** state. Malformed results are rejected, not saved.
13. Finalization is blocked until the estimator acknowledges review of every complete line item and all clarification questions are resolved. Drafts and finalized estimates persist when reopening projects. Export is available only for finalized estimates.
14. Copilot uses the user's CLI sign-in in a session with no tools enabled; no API key is requested or stored. The app does not run local estimating calculations or fall back to local quantities when Copilot is unavailable.
15. Imported plans belong to the project active at upload time, persist across application restarts, and are not displayed in another project's Upload view. Deleting the project removes its managed plan copies.
16. The Projects table shows project name, creation date, and last-updated date/time; the Upload table shows filename, file type, page count, file size, date added, and notes. Both tables show gridlines. Pressing Enter in the plan-notes field appends the text to the selected upload's Notes cell and persists it.
17. Clicking an upload checkbox both toggles its check state and selects the corresponding row so other upload actions can use that file.

## Validation plan

The following reference cases define expected AI-estimate quantities for clear US customary plan dimensions. These are acceptance benchmarks, not calculations performed by the application. Expected displayed values follow the specification's rounding and unit-label rules.

For each validation case, record the inputs entered, the observed result, and the pass/fail decision. A case passes only when the observed AI output matches the expected result or behavior below, the returned assumptions/formula are available where required, every displayed quantity includes a unit label, and no unrelated project data changes.

| Validation record | Required evidence |
| --- | --- |
| What to test | The exact inputs, user action, or failure condition that was exercised. |
| What should happen | The expected quantity, status, error, or safeguard behavior from this plan. |
| How we know it worked | The observed output, formula trace, preserved data, or blocked action that proves the expected behavior occurred. |

### AI estimate reference cases

**Case A — concrete slab with waste**

- Source: https://www.desmos.com/calculator/9rijy4zzw3
- Inputs: length = 20 ft; width = 30 ft; thickness = 4 in; concrete waste = 3%.
- Expected base output: 200 ft³ and 7.41 yd³.
- Expected final output: 206 ft³ and 7.63 yd³.
- Expected formula trace: `(20 ft × 30 ft × (4 in ÷ 12 in/ft))`, then divide by 27 ft³/yd³, then multiply by 1.03.

**Case B — wood wall framing**

- Source: https://www.desmos.com/calculator/328vwugsi8
- Inputs: wall length = 30 ft; stud spacing = 16 in on center; wood waste = 5%.
- In this case, “plates” means the horizontal wall members: one bottom plate plus two top plates. The quantity includes all three plate runs along the 30 ft wall; it does not include studs, headers, or opening framing.
- Expected base output: 24 pieces of studs and 90 linear ft of plates.
- Expected final order quantities (output): 26 pieces of studs and 94.50 linear ft of plates.
- Expected formula trace: `ceil((30 ft × 12 in/ft ÷ 16 in) + 1)` for studs and `3 × 30 ft` for plates; apply 5% waste once after the base quantity calculation.

**Case C — wall sheathing**

- Source: https://www.desmos.com/calculator/ipbkhloxub
- Inputs: rectangular footprint = 30 ft × 40 ft; wall height = 9 ft; sheet size = 4 ft × 8 ft; wood sheathing waste = 5%; no large openings.
- Expected base output: 40 sheets.
- Expected final output: 42 sheets.
- Expected formula trace: perimeter = `2 × (30 ft + 40 ft)` = 140 linear ft; area = `140 linear ft × 9 ft` = 1,260 ft²; base sheets = `ceil(1,260 ft² ÷ 32 ft²/sheet)`; final sheets = `ceil(40 sheets × 1.05)`.

**Case D — pitched roof sheathing**

- Source: https://www.desmos.com/calculator/fztnytolhw
- Inputs: footprint = 30 ft × 40 ft; overhang = 2 ft on each side; roof pitch = 6/12; pitch multiplier = 1.118; sheet size = 4 ft × 8 ft; wood sheathing waste = 5%.
- Expected base output: 53 sheets.
- Expected final output: 56 sheets.
- Expected formula trace: plan dimensions = 34 ft × 44 ft; plan area = 1,496 ft²; surface area = `1,496 ft² × 1.118` = 1,672.53 ft²; base sheets = `ceil(1,672.53 ft² ÷ 32 ft²/sheet)`; final sheets = `ceil(53 sheets × 1.05)`.

### AI response checks

- Every complete AI line includes a base quantity, fixed waste factor, final quantity, one supported unit, source page, and formula/assumptions.
- Countable item quantities are whole numbers after required pre-waste and final rounding; continuous quantities show no more than two decimal places.
- Waste is applied once and is visible. Concrete uses 3%; wood framing and sheathing/board materials use 5%.
- The local app rejects malformed quantities, unsupported units, unexpected material groups, and page references outside the approved selection; it does not calculate replacements.
- Incomplete quantities remain marked as needing clarification and cannot be finalized or exported.

### UI workflow checks

**AI estimate review**

- Approve selected pages and complete an AI estimate.
- Expected: each returned line appears in Review and Estimate with units, page references, assumptions, waste, and a **Needs review** control.
- Mark each complete line reviewed; expected: review status persists after reopening the project. Incomplete lines and unresolved questions remain visible and block finalization.
- Finalize only after every complete line is reviewed and no clarification remains; expected: finalized status persists and enables PDF/CSV export.

**Wall and roof sheathing inputs**

- Analyze approved pages that show footprint dimensions, wall height, overhangs, and roof pitch, but do not label wall area, roof area, or sheet area.
- Expected: the AI derives wall area from perimeter × wall height and roof area from the overhang-adjusted plan area × pitch factor, and uses standard 4 × 8 ft sheets (32 ft²/sheet) without asking the estimator for surface or sheet area.

**Table content sizing**

- Populate the Review and Estimate tables with headers and cell content wider than the default column widths.
- Expected: columns resize to fit content, headers and cell text are not elided, and horizontal pixel scrolling is available when the table exceeds the window.

**PDF export**

- Export a finalized estimate to a selected PDF path.
- Expected: a valid PDF file is created at the selected path and includes the project and estimate table.

**Project upload isolation**

- Import different plan files into two separate projects, switch between the projects, and reopen the first project.
- Expected: each Upload view shows only that project's files, imported copies persist between application sessions, and deleting a project removes only its own managed plan copies.

**Project and upload entry details**

- Open Projects and verify the project name, date created, and date/time last updated columns and visible gridlines.
- Import a multi-page PDF and a raster image and verify filename, file type, page count, file size, date added, notes, and upload-table gridlines.
- Select an upload, enter a clarification, and press Enter.
- Expected: the note appears beside that upload, is appended without replacing earlier notes, and remains after reopening the project.
- Verify the Notes column remains visible and wraps long notes in the upload table. Open Manage Notes for a selected upload, edit one note, delete another, save, and reopen the project.
- Expected: the edited note persists, the deleted note is removed, and notes on other uploads are unchanged.

**Page selection**

- Open the analysis page selector for a multi-page plan.
- Expected: all pages are unchecked initially. Select All checks every page and changes to Select None; Select None clears every page. Selecting individual pages afterward returns only those pages when continuing.

**Copilot consent list scrolling**

- Select enough pages to make the consent page list exceed the visible area.
- Expected: the consent prompt displays the exact selected source filenames and page numbers in a scrollable list. The estimator can review the full list before approving; cancelling sends no pages and starts no request.

**Prepared page sizing**

- Prepare PDF pages and raster images larger than the configured maximum prepared-page dimensions.
- Expected: prepared images do not exceed that maximum, aspect ratio is preserved, and original source files remain available for external viewing.

### Edge and failure cases

- If required plan details are missing, conflicting, illegible, or uncertain, do not invent dimensions or quantities. Return incomplete line items and ask clear clarification questions.
- If a countable base quantity is fractional, round it up before applying waste; round final piece and sheet quantities up again. Keep continuous quantities precise to at most two displayed decimals.
- For an unsupported or corrupt PDF, PNG, or JPEG, show a clear import error, preserve the project, and do not create an estimate.
- With Copilot unavailable or network access disabled, preserve existing project data and report that an estimate cannot be generated; do not fall back to local estimating calculations. The application must not transmit plan or project data unless the estimator has explicitly approved the selected pages.
- If the user is not signed in to Copilot CLI, show a clear sign-in error with the `copilot login` command.
- Default to `auto` model selection so accounts with limited model access can use an eligible model; if a configured specific model is unavailable, report the model error and let the estimator select `auto`.
- If the Copilot SDK cannot be imported by the active Python interpreter, show that interpreter and the exact command to install the application requirements for it.
- If a Copilot response is malformed, contains unsupported units or groups, or references an unapproved page, reject the response and preserve the previous project estimate.
- Save a successful response as a draft with all returned source references and clarifications; restore it when reopening the project. Re-running analysis only replaces the current estimate after the new response has been validated and saved successfully.
- Prevent finalization and export until all line items are complete, individually reviewed, and all clarifications are resolved. Cancelled or failed requests must not create or replace an estimate.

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
- Add a highlighted blueprint-blue border when hovering over blue primary action buttons.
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
- Resize Review and Estimate table columns as content changes, show full header and cell text without elision, and provide horizontal scrolling when needed.

### Navigation

- Use a persistent left sidebar to move between project, upload, review, and estimate views.
- Clearly mark the current view and indicate incomplete or attention-needed sections without relying on color alone.
- Preserve draft work when moving between views, and warn before discarding unsaved edits.

### Estimate screen composition

- Place a concise estimate summary above the detailed results.
- Organize AI line items in grouped tables for concrete, wood framing, and sheathing/board materials.
- When AI returns no supported quantities, show an explicit empty state with its clarification questions and guidance to select additional relevant pages and rerun the analysis.
- Keep assumptions and AI-reported formula details available from each line item without displaying uploaded plan pages.
- Make incomplete and clarification-needed items easy to distinguish from complete quantities awaiting estimator review.
- Keep disabled estimate actions visually distinct in both themes and show an always-visible hint explaining what is required to review, finalize, or export.

### Icons and controls

- Use text labels alone for navigation and primary actions; do not use decorative or icon-only controls.
- Keep button labels specific and action-oriented so estimators can tell what will happen before selecting them.

### Processing feedback

- Show one overall progress bar for the active operation with concise status text; provide a clearly labeled cancel action for local page preparation or an approved AI estimate request.
- During AI estimating, indicate request progress and clearly show completion, cancellation, or failure. Preserve the existing estimate if the request fails.
- Do not use a multi-stage timeline or per-page progress display.
- Clearly distinguish completed processing from cancellation or failure.

### Surface style

- Use flat neutral surfaces with subtle dividers to separate sections and table groups.
- Avoid raised cards, heavy shadows, and decorative panel treatments.
- Keep the estimate summary visually distinct through typography and spacing rather than elevation.

## Design Review

This section records the design review decisions made for the short-term MVP and identifies which recommendations were added to this specification.

| Design review suggestion | Decision and specification update |
| --- | --- |
| Make implementation rules explicit. | Added an **Implementation rules** subsection under calculation and review rules. It requires AI-produced quantities to include formulas and units, preserves uncertainty as incomplete work, and prevents incomplete estimates from being finalized. |
| Round up fractional quantities. | Added explicit ceiling rules for countable order quantities. Base piece and sheet counts round up before waste, and final post-waste counts round up again. Continuous quantities retain precision and display to a maximum of two decimal places. |
| Ask the estimator about opening framing. | Added required estimator inputs for opening type, dimensions, king studs, jack/trimmer studs, header, sill, and cripple studs. The application must not infer opening framing or design headers. |
| Resolve the stair calculation method. | Deferred. The existing approximate stair formula remains in the specification for discussion, but the group will select and define the final method later. Stair calculations should remain reviewable and should not be treated as a finalized design decision yet. |
| Change AI estimating responsibility. | The Copilot SDK receives only explicitly approved selected page images. The AI returns draft material quantities for concrete, wood framing, and sheathing/board materials; the app validates the response and requires estimator review before finalization. |
| Let the estimator verify plans externally. | Replaced the embedded-plan restriction with an external-viewer workflow. The application does not display plans internally but can open the source PDF or image in the operating system viewer using the source-page reference when supported. |
| Use only the Imperial system. | Updated inputs and calculation rules to require US customary units for the MVP and removed metric input support from the initial scope. |
| Limit displayed precision. | Added a maximum of two decimal places for lengths, areas, volumes, and board feet, with units shown on every displayed quantity. |
| Use fixed MVP waste factors. | Set concrete waste to 3% and wood framing plus wood sheathing/board material waste to 5%. Waste is visible and applied once after the applicable base quantity is rounded. Updated the numeric acceptance examples accordingly. |
| Add the full estimate data model now. | Deferred. The initial project will establish the working application before the group formalizes the complete estimate data model. |
| Save results and calculations to a file. | Deferred as a possible later feature. The MVP still supports the currently specified PDF and CSV export behavior, but a richer calculation-file format is not part of this review update. |
| Complete export-parity rules now. | Deferred until the application produces an initial export that the group can inspect. Existing requirements for matching finalized estimates remain in place. |
| Address additional hardening and long-term concerns. | Deferred for this one-week project. The team will focus first on import, AI-generated quantity estimates, estimator review, external plan verification, and estimate presentation. |

## Team workflow

The team will use the following primary ownership model. A primary owner leads implementation and maintainability for an area, while all members review the affected work and Ryan validates the completed behavior against this specification. No member should mark work complete until the required acceptance checks pass.

| Area | Primary owner | Responsibilities | Collaborators and handoffs |
| --- | --- | --- | --- |
| Online plan estimating | Thane | Configure the Copilot SDK and Copilot CLI runtime, prepare approved selected pages, send only approved images and the estimating prompt, and validate structured quantity estimates and source references. | Nathan displays consent, progress, results, and review states. Ryan verifies unselected pages are excluded and estimates remain drafts until reviewed. |
| Plan import and page preparation | Thane | Import multi-page PDFs and PNG/JPEG images; preserve PDF page order; support estimator image ordering; detect unsupported, unreadable, or corrupt inputs; preserve confirmed project data when preparation fails. | Nathan provides upload and preparation screens. Ryan verifies import and error cases. |
| AI estimate review | Thane | Return complete and incomplete material line items with source-page references, units, assumptions, waste, and clarification questions; leave every quantity unreviewed. | Nathan presents line items and review controls. Ryan verifies missing-value behavior and finalization blocking. |
| Desktop project UI and application shell | Nathan | Build the PySide6 desktop shell, persistent sidebar, project/upload/processing/review/estimate navigation, light/dark theme switch, and persistent theme choice. | Thane supplies processing states and measurement data. Ryan validates usability and navigation behavior. |
| Project and estimate review UI | Nathan | Display AI quantities, page references, units, assumptions, clarification requests, incomplete states, and persisted per-line review controls without displaying uploaded plans in the app. | Thane supplies validated estimate lines. Ryan validates review and finalization behavior. |
| Estimate presentation | Nathan | Build the estimate summary and grouped concrete, wood framing, and sheathing/board tables; show base quantity, waste, final quantity, units, assumptions, source page, and review status. | Thane provides AI estimate results. Ryan checks display accuracy and unit labels. |
| AI quantity estimating and response validation | Thane | Prompt the model with the US customary units, material scope, formulas, fixed MVP waste factors, count rounding rules, and incomplete-input behavior; validate returned quantity fields, units, groups, and approved-page references without recalculating. | Nathan builds draft review and result surfaces. Ryan verifies acceptance examples, response safeguards, and formula/assumption display. |
| Local project persistence | Thane | Implement the SQLite project lifecycle, persist projects and estimates, preserve drafts and confirmed inputs, store exports metadata, and support project deletion with associated-file cleanup after confirmation. | Nathan provides explicit save/delete and warning interactions. Ryan validates reopen and deletion behavior. |
| PDF and CSV export | Nathan | Generate exports that match the finalized in-app estimate, including units, waste factors, assumptions, source pages, and review status; surface export failures clearly. | Thane provides validated AI estimate data. Ryan performs export parity checks. |
| Failure reporting and local-first behavior | Nathan | Present unsupported/corrupt file, unreadable page, page-preparation, Copilot sign-in/runtime/network/timeout/response, storage, and export errors clearly while preserving project state. | Thane implements recovery behavior. Ryan verifies errors do not report failed operations as successful. |
| Project deletion and external plan viewing | Nathan | Add confirmed project-deletion controls and external PDF/image viewer integration using source-page references when supported. | Thane supplies project file locations and source references. Ryan verifies confirmation and file cleanup. |
| Acceptance testing and quality validation | Ryan | Lead the test plan, acceptance-case execution, regression checks, unit-label review, cross-screen/export parity checks, and finalization safeguards; report defects with reproducible steps and responsible owner. | Thane and Nathan fix defects in their respective areas and rerun affected checks. |
| Documentation and requirements traceability | Ryan | Keep spec decisions traceable to implementation; review calculation assumptions, acceptance criteria, UI states, and final status; maintain the prompt log and record unresolved items or design decisions. | Thane and Nathan update affected specification and implementation documentation. |

### Task assignments

| Task already defined in the specification | Primary responsible member | Definition of done |
| --- | --- | --- |
| Create the local project and open-project workflow | Nathan | Estimator can create/open a local project and the application restores persisted draft and confirmed data. |
| Import a multi-page PDF or PNG/JPEG set and preserve plan order | Thane | Accepted files import successfully, PDF order is preserved, images can be arranged, and unsupported/corrupt files show clear errors. |
| Estimate selected plan pages with the online API | Thane | The estimator selects pages and explicitly approves the exact page list; only approved images are sent through the Copilot SDK using the user's Copilot CLI sign-in, and validated material quantity results enter the project as an unconfirmed draft. |
| Show processing progress and cancellation | Nathan | One overall progress bar, status text, and cancel action clearly show completion, cancellation, or failure. |
| Review AI-generated quantities, units, sources, and assumptions | Nathan | Every draft estimate line shows returned quantities and units, source pages, assumptions, waste, and a persisted review control. |
| Prevent finalization with missing or uncertain inputs | Thane | Missing or uncertain required values remain incomplete and cannot be finalized unless explicitly resolved or excluded. |
| Estimate concrete quantities | Thane | The AI returns supported concrete volumes, units, source pages, formulas/assumptions, and the fixed 3% waste factor without inventing missing dimensions. |
| Estimate wood framing and board feet | Thane | The AI returns supported framing, piece counts, and board-foot quantities with sources, assumptions, and the fixed 5% waste factor. |
| Estimate sheathing and board materials | Thane | The AI derives supported wall, roof, and floor quantities from approved plan pages, uses supported sheet units and the fixed 5% waste factor, and asks about missing information. |
| Build grouped estimate presentation | Nathan | Concrete, wood framing, and sheathing/board items are grouped with complete quantity, unit, waste, assumption, source, and status fields. |
| Export finalized PDF and CSV reports | Nathan | PDF and CSV exports match the finalized in-app estimate and contain all required fields and units. |
| Support light and dark themes | Nathan | Theme switch is readable, in-app, and remembered between sessions. |
| Preserve and delete local projects | Thane | Closing/reopening preserves projects; confirmed deletion removes database records, imported plans, and generated exports. |
| Report failures and preserve project data | Nathan | Corrupt files, unreadable pages, preparation, API, storage/export failures, and cancellations are explicit and never presented as success. |
| Prevent local calculation fallback | Thane | If Copilot or the network is unavailable, the application reports the failure and preserves project data instead of producing local quantities. |
| Run the acceptance cases and final review | Ryan | All acceptance criteria have an executed check, recorded result, and resolved defect or explicit unresolved status. |

### Decision and escalation workflow

- The primary owner makes implementation choices within the assigned area, but must consult the other owners when the work changes a calculation, UI state, data format, or failure behavior.
- Disagreements about requirements are resolved against [spec.md](./spec.md); unresolved conflicts are documented under **Design Review** rather than silently invented in implementation.
- Ryan reports acceptance failures and identifies the primary owner responsible for correction.
- Thane and Nathan fix defects in their areas, then Ryan reruns the applicable acceptance checks and records the outcome.
- Completed work is reviewed for source values, unit labels, confirmed-input status, export parity, API consent and privacy behavior, offline fallback, and project lifecycle impact before it is considered done.
