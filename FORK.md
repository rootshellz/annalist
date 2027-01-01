# Working in this fork

This is a fork of [gravewhisper/annalist](https://github.com/gravewhisper/annalist). It carries changes of its own and offers them upstream as pull requests. This file, `UPSTREAM.md`, and the pointer to them in `AGENTS.md` belong to the fork only: keep them out of upstream pull requests.

`UPSTREAM.md` tracks what has been offered upstream, what is ready to offer next, and what waits for what. Read it before work that touches upstream, and update it whenever that changes.

## Remotes

| Remote | Repository | Use |
|---|---|---|
| `origin` | `rootshellz/annalist` | push every branch here |
| `upstream` | `gravewhisper/annalist` | fetch only |

Set up a new clone:

```sh
git clone git@github.com:rootshellz/annalist.git && cd annalist
git remote add upstream git@github.com:gravewhisper/annalist.git
git remote set-url --push upstream DISABLED     # a push to upstream fails at once
git fetch upstream
```

## Run with uv

This fork is worked on with [uv](https://docs.astral.sh/uv/). Put `uv run` before a command from the docs, with `annalist` in place of `python3 -m annalist`:

```sh
uv run annalist build book.epub --dry-run
uv run python -m unittest
uv run --python 3.10 --isolated python -m unittest     # the oldest Python that CI tests
```

- `uv run` uses the code of the folder it is run in, and each worktree gets a `.venv` of its own. Run it from the checkout that has the change you want.
- `uv run` writes `uv.lock`. Do not commit it: the project has no dependencies to lock, and upstream does not use uv.
- Keep the docs and commands offered upstream on plain `python3`.

## Branches

- `master` on `origin` is upstream's `master` plus the changes merged into this fork.
- A change meant for upstream starts from `upstream/master`, never from the fork's `master`, so its pull request holds nothing else:

  ```sh
  git fetch upstream
  git worktree add .claude/worktrees/my-change -b my-change --no-track upstream/master
  ```

- A change that needs another one not yet merged upstream starts from that change's branch. Say so in its pull request.
- A change for the fork only starts from `origin/master`.
- A change offered upstream can be merged into the fork without waiting for an answer. Merge it with a merge commit, not a squash, so both sides hold the same commits, and keep its branch while the upstream pull request is open: deleting it closes that pull request.

## Pull requests

`gh` may pick the upstream repository by default in a fork, so always name the one you mean:

```sh
git push -u origin my-change
gh pr create -R gravewhisper/annalist --base master --head rootshellz:my-change   # offer it upstream
gh pr create -R rootshellz/annalist --base master --head my-change                # merge it into the fork
```

Before an upstream pull request, check that it holds only its own commits: `git log --oneline upstream/master..HEAD`.

## Take in upstream's changes

Merge upstream into the fork's `master` through a branch, as with any change. Do not rebase or force-push `master`.

If GitHub's **Sync fork** button offers **Discard commits**, do not choose it: it resets `master` to upstream's and drops the fork's own changes from it. Sync often, since conflicts grow with the distance between the two.

```sh
git fetch upstream && git fetch origin
git worktree add .claude/worktrees/sync-upstream -b sync-upstream --no-track origin/master
cd .claude/worktrees/sync-upstream && git merge upstream/master
```

Run the tests, push the branch and open a pull request against the fork. Merge it with a merge commit, not a squash, so that git knows which upstream commits the fork already has.
