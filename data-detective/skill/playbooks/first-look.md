# A first look

`D look <files or folder>`. Give it all files that belong together: it finds which columns join by what is in them.

What it does with types: a column becomes a number or date only when **every** value fits. One stray word keeps it text and is named, so nothing turns into empty unseen. `N/A`, `null`, `-` and the like count as missing (`NA` stays a value among country codes). Digits with leading zeros stay text.

| Code | What to do |
| :--- | :--- |
| `code-for-unknown` | -999 or 9999 inside a number column. Turn it into empty before any mean |
| `two-units` | Two groups 10, 100 or 1000 times apart. Ask which unit is meant; `derive` a new column |
| `date-order` | 03/04 can be read in two ways. Ask where the file came from; never guess in silence |
| `messy-categories` | One name written in several ways. `map` |
| `key-twice`, `same-rows` | Are copies the same thing or two events? Only then `dedupe` |
| `missing-by` | Gaps depend on another column. Leaving those rows out changes who is compared. Say so |
| `time-gap`, `spike`, `last-day` | Outage, import or event? Leave an unfinished last day out of trends |
| `orphans` | An inner join will lose these rows |
| `cut-off` | Excel's last row. Get the file again |
| `broken-lines` | Lines that couldn't be read are not in the counts. Repair the file |
| `personal` | Values are hidden. Report totals |

Marks like `money (guess)` are guesses from the name and range. Ask when a result hangs on one.

Then tell the user in a few sentences: what one row is, the time it covers, the two or three things that matter, and what you need to know from them. Not the whole table.

Large files: it copies the data once, compressed, to the temp folder and works from there under a memory limit. 15 million rows (1.2 GB) took about a minute and a half with 600 MB of memory.
