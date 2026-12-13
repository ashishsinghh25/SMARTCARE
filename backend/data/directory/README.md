# Real healthcare places around Sapthagiri College

| File | What it holds |
|---|---|
| `sapthagiri_10km.json` | 218 real places within 10 km and 16 ambulance services, checked on 12 December 2026. Every place carries its source links. |
| `needs_checking.csv` | 331 places that were found but **not** imported, with the reason for each. A person can check these by phone or in person. |

## Rules used
- A place is listed only if two separate sources agree on it, or one map position is backed by the place's own page.
- A detail that no source gives is `null`. Nothing is guessed.
- "24x7 emergency" is set only where the hospital's own website says so.
- "Listed" does not mean verified by SMARTCARE. Doctors, bed counts and live availability are not included.
- Ambulance services have no vehicle numbers and no GPS positions, because none are published.

## Import
Run in `D:\DTI PROJECT\backend`:

```powershell
python scripts\import_healthcare_directory.py           # shows what would happen, writes nothing
python scripts\import_healthcare_directory.py --apply   # writes to the database
```

The import only adds. Running it twice adds nothing twice, and details changed inside SMARTCARE are kept.

## Licence
Positions and some contact details come from [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
(ODbL 1.0) and the [Overture Maps Foundation](https://docs.overturemaps.org/attribution/) (CDLA-Permissive-2.0).
These data files are therefore shared under ODbL 1.0, and the app must keep showing the credit line on the search page.
