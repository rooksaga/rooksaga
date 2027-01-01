# How Rooksaga looks

The look says what matters: what something is, how sure we are, and what to do next.
`look.css` holds all of it, `look.js` the menu and the lines. No other file names a colour or a size. What one feature alone needs
stands in `features/<id>/page.css` and uses the names from here.

## Rules

1. **Colours have a job, not a hue.** `--act` is for what a person can press, `--care` and `--bad` for what needs a look, `--said` for words of people. Each name has a value for the day and one for the night.
2. **One main button per page.** It is filled. The others have an outline. Actions that repeat in a list are never main buttons.
3. **Quiet and stop.** `quiet` is a link-like button for side ways. `stop` is for actions that end, remove or reject something.
4. **Everything in a row has one height:** buttons, search, choices and fields are 44 px, with the same corner and text size.
5. **Five text sizes:** `--small` 14, `--text` 16, `--lead` 18, `--head` 22 and `--title`. Nothing is smaller than 14.
6. **Lines, not boxes.** Lists are separated by thin lines. Only things that stand on their own get a tinted card.
7. **How sure something is** is a line in front of the statement, so it also works without seeing colours:

   | Line | Word | Meaning |
   | --- | --- | --- |
   | solid | Confirmed | A person checked it |
   | long dashes | Observed | A system reported it |
   | short dashes | Reported | Somebody told us |
   | dots | Inferred | Concluded, to be checked |
   | gaps | Unknown | Missing, or sources disagree |

   Use `sure(parent, kind, text)`. The map draws connections with the same patterns.
8. **One question, one page.** There are five areas: Today, Inventory, Map, Knowledge and People. Settings open from the menu of the person. The pages of
   the current area stand below it, and a page with more than one view shows them below its title. On small screens the explanation of the page waits behind the question mark beside the title, the five areas stay at the bottom, and
   nothing else is behind another button. A new page needs a question that no page answers yet. An address of a page that moved keeps working (`EARLIER`, `MOVED`).
9. **Works from 320 px to a wall screen**, by day and night, with the keyboard, and with reduced movement.
10. **One bar for every long list** (`bar.js`). Search first, then filters, then group and sort, and always the number of what is found. A list offers only what
   makes sense for it, and a filter only values that occur. Up to twelve rows have the search only. What is in use shows as a chip that removes it, and one press
   clears all. The choice stands in the address, with identifiers instead of names. What is over stands below, folded. On a phone the options are behind one button.
   A new list uses this bar and draws no filter of its own.
   A filter or an order that has a column stands in the heading of that column and nowhere else. Only what has no column stands above the list, such as the
   state or what is missing. The headings stay in sight while the list goes by. Without columns, as on a phone, everything stands behind “Filter and sort”.
11. **Nothing comes from another server.** Fonts are in `fonts/`, with their licences.

## The page of a CI

People come with a question, so the answers stand first and always in this order, for every class:

1. **Right now**: one large word, since when, and who says so.
2. **Impact**: a chain. Above the CI stands what stops with it, below what it needs. More than a few of a kind are one line with a number.
   It is a piece of the map, so the way to the whole map stands beside the word, never behind another button.
   A connection that a tool reports and nobody confirmed is not drawn. The page and the map name it and ask, so that an empty picture explains itself.
   On a machine or a program it also names the groups that may be affected.
   On a business service **Who may use it** stands next, each name with where it comes from. A page says "may use", never "uses", because nobody knows that here.
3. **Key facts**: the location, with the CI from which it is known, and the ones its class leads with. The model has the list (`lead` in `model/catalog.json`), never the page.
4. **Still missing**: what only a person can say, with one button for each line. A list of work, not a warning.
5. **Everything else** is folded, and each fold says what is inside.

There are no pages for roles. Rights decide only which buttons show. If something can be opened in a browser, that is the main button.

A list asks only about what lasts. Something that a tool saw for a short time, or not any more, is no question. It is named in a closed part of the page, with the day when it was seen last.

## Trees and signs

What has a parent is drawn as a tree: what is inside stands further in, under a line, and each row counts everything below it. A tree is never a flat list of long names.

A sign beside a name has a colour for how it is and a line for how sure that is: full if a tool measured it, dotted if Rooksaga concluded it. The words always stand beside it, never only the colour, and “What the signs mean” explains all of them on the same page.

## Lists of work

- **What is done elsewhere leaves the list.** Tasks are worked out from the inventory each time. The page looks again when a person comes back to it, and once in a minute.
- **What somebody has begun is never redrawn.** Then one line offers the new list.
- **Never ask for what is recorded already.** If only a part is missing, the task asks for this part, with a tick and not with a form.

## A page about something that does not work

- **Who has it now stands first, as three levels.** No status has to be chosen or kept up to date.
- **A way to repair says where it comes from.** It opens its article, asset or contract. Without a source there is no way, and “Something else helped” is always there.
- **“It works again” and “It is repaired” are two buttons,** because they are two things.
- **Who reports something sees one question at most.** Levels, causes and priorities are for those who repair it.

## The map

- **Boxes need room, and otherwise it is a list.** Boxes are drawn from 860 pixels beside the menu, and in a window that is wider than high from 690. So a tablet shows them sideways and the list upright, and a line there says so. A window lower than 560 pixels is a phone. With less than 900 pixels the details lie over the map, so that no box changes its place.
- **It has layers.** What people use stands on top, then programs, machines and the network. This is the order that architects know. `core/impact.py` decides which layer a CI is in, the browser only draws it. A layer has the colour of its group and always its name.
- **It starts with everything**: each CI in use once, in its layer, and in each layer what does not work first. A long layer shows its first boxes and a button for the rest.
- **One picture, one message.** A press on a CI shows only its chain: what stops with it above, what it needs below, all the way. What a needed proxy passes on to others is not part of the chain. What is plugged into a switch stands directly above it, in the order of the ports. What is outside of the chain stands below the drawing as sentences. What is only a part of a needed machine, or a group that a needed CI belongs to, is not drawn. It is named below the map under "Not drawn", so that nobody looks for it in vain. Around the CI itself all its parts stand on the map.
- **A line is one link.** The arrow points to what is needed. A press says the link as a sentence. A line runs beside boxes that it does not touch, because behind one it would look connected to it. It has a track of its own, so two lines never lie on each other. Only lines to the same box join before its arrow. A thin grey line and a dashed box mean that nobody knows whether a fault gets through there.
- **One location at a time**: the map can show one location. What is there stands as always, and what it needs from elsewhere is paler with a dotted edge, last in its layer. A box names its location only while all of them are shown. “Outside” is chosen by a person, and “Location missing” is a gap, never the same.
- **A box says four things**: its light, its name, its kind with a sign, and what hangs on it. The kind of an instance also says which product it is, if its own name does not. One web address stands there itself, several as a number. The device behind a machine is an asset and no CI, so it has no box of its own. It is a sign with a number like contracts and articles, and its maker and model stand in the hint. Where the box has no numbers, its name is the last line and leads to the asset. A contract that needs a decision has a line that leads to the contract, and everything else in the box leads to the CI. How often it was out stands there only if it was. A contract has its line in words when somebody has to decide within 30 days or its date has passed. Then it is yellow or red, and words say the same. On a phone the CI in the middle names all its contracts. A device with cables has a row of small numbers on its upper edge, one for each port that is in use. Each line ends at its number. Where one of several is enough, a small line in the box says so, and one sentence above the drawing names all of them and what they share.
- **What hangs on a box is a row of signs with numbers**, always in this order: impact (a dot that spreads to four others), contracts (a document), articles (an open book). A sign with nothing to count is left out, and impact is a little stronger. This is the only place where a number stands without its word: the words appear for a pointer and for the keyboard, a screen reader reads them, and "What the signs mean" explains them. On a phone, where nothing can point, the words stay.
- **A number opens what it counts.** The list stands beside the map, has exactly as many rows as the number says, and has an address of its own without a name in it. With one entry the press leads straight to it. For impact, everything that is not in the list steps back. Escape or the same number closes it, and Back returns to it.
- **An asset and a contract have a page of their own**, with the name as the title: buttons, facts, what it is used for, and what nobody recorded yet. A list has one line for each entry and never the whole entry.
- **Web addresses are facts, no CIs.** They stand in a box of their own above their application, with a dotted frame and no light. Each address opens the website, the name on top leads to the application. The thin line has nothing to press. Those that a content network receives first say CDN.
- **The way of the visitors goes to its beginning.** In front of a machine stands the proxy, and in front of that the content network. It is left out where a tool says that no name of the machine goes through it.
- **On a phone the chain is a line, not a small drawing.** It has the same order, scrolls like any page, and the names on top lead back. The same line stands on the page of a CI, there a press opens the page. A device with cables lists its ports there, each with what is plugged into it. The address is the same in both.
- **The map can be taken along as text.** "Take this map with you" stands closed below it and holds the chain in Mermaid, the same on a computer and on a phone. It has names, kinds, layers and links. States, addresses, devices, contracts, people and locations stay out, because the text gets old and may be read by others.
- **The signs are our own.** We use the order and the words of architects, but no symbol and no text of another notation.
- **A class is never a box.** It stands in each box.
- **States come a moment later.** What works is a dot, only what needs a person gets words. A concluded state is dotted. Colour never stands alone: the word is there for a screen reader, too.

## Checks

`python3 -m unittest test_design` reads the files: names of colours, contrast, text sizes, no outside addresses.

`node check_look.cjs` opens every page in a real browser in six windows. It finds a second main button, uneven heights, targets that are too small, sideways scrolling, and problems for people who use a screen reader. Give it a folder to keep the pictures.

A clickable proposal from the start of this work is in [design/app-look.html](design/app-look.html).
