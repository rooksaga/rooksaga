# From an idea to something that is built

Everybody may have an idea, in one sentence and in any words. That is enough to
start. Before anything is built, the idea passes one check. Whoever writes the
story does it, a person or an agent, and writes the result into the story.

## First, challenge it

An idea gets better when somebody disagrees with it. Before a story is written,
whoever takes it up answers in the conversation, short and honest:

1. **What is it really for?** Say the need behind it in one sentence. Often it is
   another one than the idea names.
2. **What speaks against it?** The strongest doubt first, not the politest. What
   would break, who would not use it, what does it cost to keep for years?
3. **What is the smallest version** that shows whether it helps? What could be
   left out, or is there already?
4. **One or two questions**, only those whose answer changes what is built.
5. **A recommendation:** build it, build the small version, wait, or leave it.
   With a reason, also if it is the maintainer's idea.

Then the maintainer decides. A wish for a small, clear thing needs no debate:
say the doubt in a sentence if there is one, and do it. A doubt that was heard
and decided is not raised again, unless something new is known.

## The check

Answer each line with one of four words and a reason: **fits**, **changes**,
**conflicts** or **not touched**.

| Line | The question | Where the answer is |
| --- | --- | --- |
| Vision | Does it help somebody to understand, decide or act? Does it keep the decisions we defend: people decide, context before records, everything works without AI, knowledge stays under your control and portable? | [VISION.md](VISION.md) |
| Model | Which classes, attributes and relationships does it need? Is something missing there? The model gets it first, and no part brings its own | [model/](model/SPECIFICATION.md) |
| Architecture | Does it use what is there: the gate for values, stored facts, live state, evidence and decision? Does it need a new table, service, way in or dependency? | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Design | Which page is it on, and what is the one main button? Is every term explained? Phone, night, keyboard, empty and failed? | [DESIGN.md](DESIGN.md) |
| Rights | Who may see it, who may change it, what may an assistant do? What leaves the installation, and who said yes? | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Simpler | Is there a smaller way that gives most of it? Does something like it exist already? | The open and closed issues |

- **changes** means: allowed, but the document changes in the same pull request,
  so that the rule and the program never say different things.
- **conflicts** means: nobody builds it. The maintainer decides whether the idea
  changes, the rule changes, or it stays as it is. Say openly what would be lost.
- An agent does not soften an answer because the maintainer had the idea.

## When it can be tested, it can be built

"Done when" has at least two points. Each one can be answered with yes or no by
somebody who did not build it.

| Not like this | Like this |
| --- | --- |
| The search is fast | With 5,000 CIs the first answer appears within half a second |
| It works well on a phone | At 390 pixels nothing scrolls sideways and every target is 44 pixels high |
| Errors are handled | A tool that does not answer is named, and what was known stays |

At least one point says what must **not** happen, such as who is refused or what
is never sent. Examples come from an invented hobby, never from real work.

## Who checks the check

`check_story.py` runs on GitHub whenever a story is written or changed. It looks
whether each line has an answer, whether the points can be tested, and marks the
story:

- `ready`: it can be built.
- `needs check`: something is missing. The story says what.
- `needs decision`: a line says "conflicts". The maintainer decides.

It cannot judge whether an answer is right. That is why a pull request names its
story, and says what it did to the documents. A pull request that adds a table, a
new way in or a service without a word about the architecture does not pass.
