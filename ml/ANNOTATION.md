# Paint annotation protocol v1

Label **all visible longitudinal running-lane paint**, not the region a robot
could drive in. Work at native resolution. Use an offline editor such as
GIMP: open the original, add a transparent layer, trace both edges with
hard-edged pencil or filled paths (antialiasing/feathering off), then show
only the paint over solid black. Export a flattened **grayscale, 8-bit, no
alpha** PNG with the original ID. Never save over the source. Use a separate
draft folder. No annotation server required.

* Include both sides and neighboring lanes, fragments cut by the frame,
  faded segments where paint remains identifiable, and visible paint under
  shadows or floodlights. Follow the visible footprint, not an idealized line.
* Exclude start/finish bars, transverse marks, arrows, numerals, exchange
  zone symbols, repairs, seams, reflections, shoes, white objects and curbs.
  At intersections label only the discernible longitudinal stroke. Do not
  extend it through hidden areas. Opaque occluders are background.
* If glare, wear or blur makes individual pixels genuinely undecidable,
  use ignore in **indexed** mode. Do not erase a difficult whole frame or
  guess a line outside the field of view. A reviewed negative is all zero,
  not a missing mask. A single visible boundary is still useful training data.
* In the manifest set visibility (both/one/none/uncertain), lighting and
  geometry (usable/partial/out-of-view/obscured/unknown) by inspection.
  A detector miss requires visible reference paint; an absent observation
  alone cannot explain why. Keep ambiguous cases for a second reviewer.
* Training PNG: one channel, 0 background, **1 paint**, 255 ignore. In
  ordinary viewers 1 appears nearly black. White-on-black drafts require
  **--white**, which maps 255 to 1 and cannot encode ignore. Indexed mode
  omits --white and preserves 255 as ignore. Never mix modes. Preview:
  green paint, magenta ignore. Compare with the original at 100% and zoom.
  Models, previews and proposals are not labels.

From repository root on the workstation, with D set to the dataset:

    ID=$(python -c 'import json,sys;print(next(iter(json.load(open(sys.argv[1])))))' "$D/manifest.json")
    python ml/review.py "$D" propose --uid "$ID"
    # Inspect/correct manually; save a separate white-on-black draft.
    python ml/review.py "$D" preview --uid "$ID" --file "$D/drafts/$ID.png" --white
    # Only after visually accepting review/$ID.png:
    python ml/review.py "$D" approve --uid "$ID" --file "$D/drafts/$ID.png" --white
    python ml/review.py "$D" audit

Proposals are unverified indexed HSV masks under proposals/, not draft
white masks. They often miss shadowed paint and include unrelated lights.
Preview repeatedly; approval writes exclusively to masks/. Correct mistakes
in a **new version** with review provenance, never overwrite approved masks.
Audit exits nonzero while labels or splits are missing. It checks decoded
image hashes and pairing, dimensions, encoding, orphans, class counts,
duplicates and group leakage. Repeated negatives can be legitimate. A
well-formed but wrongly traced or renamed draft still needs human review.
