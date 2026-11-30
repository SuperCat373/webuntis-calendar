# webuntis-calendar

Turn the **public** (no-login) timetable of a WebUntis site into an `.ics` file you can import into Google Calendar. You can keep only the subjects and lab subgroups you are enrolled in, and you will never miss a cancelled, moved or extra class.

> ## ⚠️ Read this first
>
> - **This project was generated with the help of artificial intelligence.** It may contain mistakes and has not been audited or exhaustively tested. Review the code before running it.
> - It is provided **"as is", with no warranty of any kind**. The generated timetable may be wrong or out of date: always check it against your institution's official source.
> - **The author is not responsible for how you use this script, nor for whether that use complies with the terms, automated-access policy or any other rules of WebUntis (Untis GmbH) or of your institution.** Finding out those rules and following them is your responsibility.
> - Not affiliated with WebUntis, Untis GmbH or any educational institution. It relies on undocumented endpoints that can change or stop working at any time.
>
> Full text: [DISCLAIMER.md](DISCLAIMER.md).

---

## What it does

1. Downloads the public timetable of one or more groups ("classes" in WebUntis terms) from your institution's WebUntis site. No login needed.
2. **Filters** it: keep only your subjects (`--include`), drop others (`--exclude`) and keep only your lab subgroup (`--groups`). Lecture sessions ("Magistral") are always kept.
3. **Flags irregular events** (cancelled, moved, extra, or carrying a note such as a room change). They **bypass every filter**, so you cannot miss them, and their title gets a `******` prefix with the reason in the description.
4. Writes an `.ics` file. Re-importing an updated file **updates** existing events instead of duplicating them.

Current status: **manual use** (you run the script and import the file yourself).

> **Language note:** the script's messages, `--help` text and the text it writes into events (`Teacher:`, `Status:`, `Type:`) are in English. Subject names, rooms and teacher names are copied as they appear in WebUntis, so they keep the language of your institution.

## Requirements

| Requirement | Detail |
|---|---|
| Python | 3.9 or newer (tested on 3.13 and 3.14) |
| Libraries | `requests` and `icalendar` (see [`requirements.txt`](requirements.txt); tested with `requests` 2.34 and `icalendar` 7.3, older minimum versions not verified) |
| Network | HTTPS access to `https://<your-site>.webuntis.com` |
| Public timetable | It must be viewable in a browser **without logging in** |
| Your site's subdomain | The `<your-site>` part of your WebUntis address (see below) |
| Google account | To import the file into Google Calendar (web version) |
| Time zone | Hard-coded to `Europe/Madrid` (constant `TZ` in the script) |

**How to find your subdomain:** open your institution's public timetable in a browser. The address looks like `https://THIS-PART.webuntis.com/WebUntis/...`. That first part is what you need.

## Quick start

Replace "yoursite" with your School's subdomain: for **wonderfuluniversity**.webuntis.com, take *wonderfuluniversity*.
```bash
git clone https://github.com/SuperCat373/webuntis-calendar
cd webuntis-calendar

python3 -m venv .venv
source .venv/bin/activate              # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

export WEBUNTIS_SCHOOL=yoursite        # Windows PowerShell: $env:WEBUNTIS_SCHOOL = "yoursite"
```

Then, four steps:

```bash
# 1. Find the numeric id of your group
python3 webuntis_to_ics.py --list-classes

# 2. Export everything, unfiltered, to see subject names and subgroup codes
python3 webuntis_to_ics.py --class-id 12345 --output test.ics

# 3. Export again with your filters
python3 webuntis_to_ics.py --class-id 12345 \
  --include "Calculus" "Programming" \
  --groups GO-2 \
  --output timetable.ics

# 4. Import timetable.ics into Google Calendar (see "Importing" below)
```

Instead of the environment variable you can pass `--school yoursite` in every command. If you give neither, the script stops with an error.

## Worked example (fictional data)

Ana studies at a fictional institution whose WebUntis lives at `https://micentro.webuntis.com`. She is in group "1º A". She takes *Cálculo Diferencial*, *Fundamentos de Programación* and *Física General*, but not *Inglés Técnico*, and her lab subgroup is `GO-2`.

The outputs below come from running the real code on made-up data. The script's messages are in Spanish; the English gloss is in brackets.

### 1. Find the group id

```bash
export WEBUNTIS_SCHOOL=micentro
python3 webuntis_to_ics.py --list-classes
```

The real list depends on your site. The format is *id, then name*, for example:

```
   12345  1º A - Grado en Ingeniería Ejemplo
   12346  1º B - Grado en Ingeniería Ejemplo
   67890  2º A - Grado en Ingeniería Ejemplo
```

Ana notes `12345`. With a long list, filter it: `... --list-classes | grep "1º A"`.

### 2. Export unfiltered and inspect

```bash
python3 webuntis_to_ics.py --class-id 12345 --output test.ics
```
```
Downloading timetable of group 12345...
Generated test.ics with 8 events.
```

See the exact subject names:

```bash
grep "^SUMMARY" test.ics | sort -u
```
```
SUMMARY:****** Cálculo Diferencial
SUMMARY:****** Física General
SUMMARY:Cálculo Diferencial
SUMMARY:Fundamentos de Programación
SUMMARY:Física General
SUMMARY:Inglés Técnico
```

Four subjects appear. The two lines starting with `******` are irregular events (one room change, one cancellation). Now the session types and subgroups:

```bash
grep -E "^DESCRIPTION" test.ics | sort | uniq -c
```
```
      1 DESCRIPTION:Teacher: Profesor Ejemplo 1\nMagistral
      1 DESCRIPTION:Teacher: Profesor Ejemplo 1\nMagistral\n⚠️ Cambio de aula
      1 DESCRIPTION:Teacher: Profesor Ejemplo 2\nMagistral
      1 DESCRIPTION:Teacher: Profesor Ejemplo 3\nGO-1
      1 DESCRIPTION:Teacher: Profesor Ejemplo 3\nGO-2
      1 DESCRIPTION:Teacher: Profesor Ejemplo 4\nMagistral
      1 DESCRIPTION:Teacher: Profesor Ejemplo 4\nMagistral\n⚠️ Status: CANCEL
      1 DESCRIPTION:Teacher: Profesor Ejemplo 5\nMagistral
```

The last word of each description is the session type: `Magistral` (a lecture for the whole group) or a subgroup code (`GO-1`, `GO-2`).

> **Why is `CANCEL` cut off?** The iCalendar format folds long lines at about 75 characters and continues on the next line, which starts with a space. That is normal and calendar apps rebuild the text; `grep` only sees the first part.

### 3. Export with filters

```bash
python3 webuntis_to_ics.py --class-id 12345 \
  --include "Cálculo" "Programación" "Física" \
  --groups GO-2 \
  --output timetable.ics
```
```
Downloading timetable of group 12345...
Generated timetable.ics with 6 events.
```

Of the 8 original events, 2 were dropped: *Inglés Técnico* (not taken) and the `GO-1` lab (not Ana's subgroup). Both irregular events were kept. Two of the resulting events:

```ics
BEGIN:VEVENT
SUMMARY:Fundamentos de Programación
DTSTART;TZID=Europe/Madrid:20270202T090000
DTEND;TZID=Europe/Madrid:20270202T110000
UID:1004@webuntis-ics-sync
DESCRIPTION:Teacher: Profesor Ejemplo 3\nGO-2
LOCATION:Lab 2.2
END:VEVENT
BEGIN:VEVENT
SUMMARY:****** Física General
DTSTART;TZID=Europe/Madrid:20270205T120000
DTEND;TZID=Europe/Madrid:20270205T133000
UID:1008@webuntis-ics-sync
DESCRIPTION:Teacher: Profesor Ejemplo 4\nMagistral\n⚠️ Status: CANCEL
 LED
LOCATION:Aula 1.1
END:VEVENT
```

`SUMMARY` is the subject (with `******` when irregular), `LOCATION` the room, and `UID` a stable id that lets a re-import update the event.

**Check before importing:** times match the official site, only your subjects and subgroup appear, the `******` events make sense, nothing you expect is missing.

### 4. Importing into Google Calendar

1. Open [calendar.google.com](https://calendar.google.com) in a **desktop browser** (the mobile app cannot import files).
2. *(Recommended)* Create a dedicated calendar: next to **Other calendars** click **+** → **Create new calendar**. If something goes wrong you can delete it without touching your other calendars. You can also import into an existing calendar.
3. Click the gear ⚙️ → **Settings** → **Import & export**.
4. Under **Import**, choose `timetable.ics`, pick the destination calendar, and click **Import**.


### Several groups

If your subjects belong to different groups (say, some from year 1 and some from year 2), run the script **once per group**, each with its own filters and its own file, then import both files into the same calendar:

```bash
python3 webuntis_to_ics.py --class-id 12345 --include "Subject A" "Subject B" --groups GO-2 --output group_a.ics
python3 webuntis_to_ics.py --class-id 67890 --include "Subject X" "Subject Y" --groups GO-2 --output group_b.ics
```

The `UID`s come from WebUntis ids, so events of different groups never overwrite each other. (You can pass several ids to one run, `--class-id 12345 67890`, but then your filters apply to all of them equally, which usually mixes things up.)

## Options

| Option | Default | Description |
|---|---|---|
| `--school SITE` | `WEBUNTIS_SCHOOL` variable | WebUntis subdomain (`https://SITE.webuntis.com`). **Required** (option or variable). |
| `--class-id ID [ID ...]` | — | One or more group ids; several are merged into one file. Required unless `--list-classes`. |
| `--list-classes` | — | List available groups and exit. |
| `--weeks N` | `16` | How many weeks ahead to export. |
| `--include T [T ...]` | none | Allow-list: keep only subjects whose name contains one of these terms. |
| `--exclude T [T ...]` | none | Deny-list: drop subjects whose name contains one of these terms. |
| `--groups G [G ...]` | none | Subgroups to keep (`GO-2`, `GL-1`...). |
| `--output FILE` | `timetable.ics` | Output file. |
| `--school-year-id N` | auto | Force an academic-year id (header `X-Webuntis-Api-School-Year-Id`); also disables the end-of-year trimming. |
| `--for-date YYYY-MM-DD` | today | With `--list-classes`: list the groups of the academic year containing that date. |
| `--as-of YYYY-MM-DD` | today | Pretend "today" is this date (useful for testing). |

## How the filters work

Filters apply only to **regular** events, in this order:

1. **`--include`**: with an allow-list, a subject that contains none of the terms is dropped.
2. **`--exclude`**: a subject that contains any of the terms is dropped.
3. **`--groups`**: if the session type **looks like a subgroup code** (pattern `^[A-Z]{1,3}-\d+$`, e.g. `GO-1`, `GL-2`, `S-2`) and is **not** in your list, it is dropped. Anything else (`Magistral`, empty, other text) is kept.

Good to know:

- Matching is **partial** and **case-insensitive**, but **accent-sensitive**: `Programacion` does not match `Programación`. Copy the terms from the unfiltered export.
- Pick terms that do not accidentally match subjects you do not take.
- `--groups` is **global**, not per subject.
- Always combine `--include` with `--groups`. Without `--include`, the lectures of **every** subject in the group (including ones you do not take) pass through.

### Irregular events (`******`)

An event is irregular if any of these holds: `status` is not `REGULAR`; `type` is not `NORMAL_TEACHING_PERIOD`; `notesAll`, `substitutionText` or `statusDetail` is non-empty; or `moved` is set. These events skip all filters, get the `******` title prefix, and the reason goes in the description after `⚠️`.

> **Not verified with real data:** this logic was only tested with simulated cases. When a real cancellation or room change shows up, check that it is detected.

## Academic-year changes

WebUntis keeps each academic year as a separate "school year" with its own id. In practice:

- **Group ids differ between years.** An old id gives `404` in the new year. When a new year starts, run `--list-classes` again and note the new ids.
- **A date range cannot span two years** (the API answers `400`). Without `--school-year-id`, the script trims the range to the end of the current year and prints a warning (`Warning: school year ... ends on .... Trimming the timetable to that date ...`).
- To list groups of a future year once it is available: `python3 webuntis_to_ics.py --list-classes --for-date 2027-09-15`.

## Limitations and unverified points

- **`UID` stability:** if WebUntis changes an event's ids when it is edited, a re-import could create a new event instead of updating the old one. Not verified.
- **Removed classes** are not deleted from Google Calendar on re-import.
- **Undocumented API:** it can change without notice and break the script.
- **Accents matter** in `--include` / `--exclude`.
- **Time zone is fixed** to `Europe/Madrid`.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `error: falta --school ...` (missing `--school`) | Use `--school yoursite` or export `WEBUNTIS_SCHOOL` |
| `ModuleNotFoundError: icalendar` | Activate the virtual environment and run `pip install -r requirements.txt` |
| `unrecognized arguments: --groups` | You have an old copy of the script; download the current one |
| Your group is not listed | Check the academic year (`--for-date`) and that the timetable is public |
| `404 Not Found` | The group id belongs to another academic year; run `--list-classes` again |
| `400 Bad Request` | The range spans two academic years; do not force `--school-year-id`, or use fewer `--weeks` |
| `403` / `429` | **Stop.** The server is refusing or rate-limiting automated access. Do not retry in a loop; read [DISCLAIMER.md](DISCLAIMER.md) |
| Connection / host-name error | Check the subdomain by opening `https://<site>.webuntis.com` in a browser |
| The `.ics` has 0 events | Remove filters and check accents in `--include` |
| Classes of subjects you do not take appear | If they start with `******` they are irregular and shown on purpose; otherwise add `--include` |
| Google will not import | Use the desktop web version, not the mobile app |
| Duplicated events | You imported into different calendars, or UIDs changed; delete the dedicated calendar and re-import |

## Responsible use

- Use it only with timetables you can **already see publicly without logging in**, and for **personal use**.
- **Run it a few times a week at most.** Timetables rarely change more often than that.
- Do not schedule it at high frequency or use it to overload the service.
- If WebUntis or your institution asks you to stop, stop.

## License

MIT License - Copyright (c) 2026 SuperCat373. See also [DISCLAIMER.md](DISCLAIMER.md).
