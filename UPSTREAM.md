# What is offered upstream

This file tracks the changes made in this fork that are meant for upstream ([gravewhisper/annalist](https://github.com/gravewhisper/annalist)), until each is merged or declined there. It belongs to the fork only: keep it out of upstream pull requests.

Update it in the same pull request as the change, or when its state upstream changes. A change is merged here when it is ready.

Last checked against GitHub: 2027-01-01.

## Open upstream

| Upstream | Branch | What it does | State |
|---|---|---|---|
| [PR 1](https://github.com/gravewhisper/annalist/pull/1) | `duplicate-volume-names` | Keeps every volume when several share a name | open since 2026-12-30 |
| [PR 2](https://github.com/gravewhisper/annalist/pull/2) | `volume-word` | Lets `book.json` choose the word readers see for a volume | open since 2026-12-30 |
| [PR 4](https://github.com/gravewhisper/annalist/pull/4) | `chapter-titles` | Titles chapters from the table of contents, never with a file's code | open since 2026-12-30; review comments addressed |
| [PR 5](https://github.com/gravewhisper/annalist/pull/5) | `phone-header` | Fits the header on a phone | open since 2026-12-30 |
| [PR 6](https://github.com/gravewhisper/annalist/pull/6) | `save-race` | Lets two threads save the same file at once, which could stop a build | open since 2027-01-01. After a squash merge, `check.py --resync` of the `verify-read-pipeline` skill must run again |
| [Issue 3](https://github.com/gravewhisper/annalist/issues/3) | | Asks whether upstream wants series support | open since 2026-12-30 |

These five pull requests can be merged in any order.

## Ready, not offered yet

`merge-verdicts` stands alone and can be offered at any time. It keeps two pages apart when the model says they are the same but its reason says they differ, or that one of them holds facts about somebody else. It conflicts with none of the others.

`shared-names` stands alone too. It keeps two people apart when all they share is a first name. It conflicts only with `save-race` (PR 6), in `coverage.json` of the `verify-read-pipeline` skill: take either side, then run `check.py --resync`.

`graph-start` stands alone. It lets the graph open at a chapter where no two characters have a known tie yet, which was an error. It conflicts with `series-labels` and the branches built on it, in `annalist/site/app.js`: use their `chNo(S.n, 'chapter')` in its new lines.

`build-budget` stands alone. It stops a build before the call that would pass `--budget`, where the check ran only between stages. It conflicts only with `story-only` and the branches built on it, in the imports of `annalist/build.py`: keep the names from both sides.

The rest, in the order to offer them. Each branch holds the ones it is built on, so its pull request shows only its own commits once those are merged upstream.

| Order | Branch | What it does | Offer it when |
|---|---|---|---|
| 1 | `story-only` | Leaves copyright pages, praise, and samples of the next book out of the wiki | PR 4 is merged |
| 2 | `series-build` | The `annalist series` command | PRs 1 and 4 and `story-only` are merged, and issue 3 is answered |
| 3 | `series-labels` | Shows "Book 2, ch 5" on the site | `series-build` and PR 5 are merged |
| 4 | `chapter-numbers` | Shows the chapter numbers the book prints | `series-labels` is merged |
| 5 | `series-modes` | Switches the site between the full series and one book | `series-labels` is merged |
| 6 | `series-alone` | Shows a later book without the books before it, from a run of its own | `series-modes` is merged |

`chapter-numbers` is also useful without series support. To offer it alone, move it off `series-labels` first.

## Conflicts to expect

All are already solved in the fork's `master`. Take the solution from there.

- `duplicate-volume-names` (PR 1) with `story-only`, in `annalist/build.py`. `series-build` holds both, solved.
- `volume-word` (PR 2) with `series-labels` and the branches built on it, in `annalist/site/app.js`.
- `chapter-numbers` with `series-modes` and `series-alone`, in `annalist/site/app.js`, `docs/series.md` and `docs/site.md`. Whichever is offered second needs the other merged in.

## Not built yet

Nothing small is waiting. Larger plans are not listed here until they are built.

## Done

Nothing yet.

## When something changes upstream

Check all of it:

```sh
gh pr list -R gravewhisper/annalist --author rootshellz --state all --json number,title,state,reviewDecision,updatedAt
gh issue view 3 -R gravewhisper/annalist --comments
```

- **A review asks for a change.** Make it on the upstream branch, merge that branch up through the ones built on it, then bring it into the fork through an integration branch from `origin/master`. Never merge the fork's `master` into an upstream branch.
- **A pull request is merged.** Take in upstream's changes as `FORK.md` describes, then merge `upstream/master` into each branch still waiting, above all after a squash merge, and retest. Delete the merged branch, move its row to Done, and see what is now ready to offer.
- **A pull request is declined.** Move its row to Done with the reason, and decide whether the fork keeps the change.
- Ask the owner of this fork before opening a pull request upstream or posting a comment there.
