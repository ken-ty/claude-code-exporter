# AGENTS.md

## Approval level

**level: `steward`** — `.claude/settings.json` is the machine-readable copy of this
declaration. Do not change one without the other.

Public repository, single maintainer. Do these without asking:

- Creating branches, committing, pushing
- Opening pull requests **and merging them yourself** (there is no second reviewer)
- Deleting local worktrees, branches and tags

Ask a human first:

- **Force pushing, and rewriting already-published history.** This repository is public;
  someone may have pulled it already
- Repository settings (visibility, branch protection, collaborators, topics)
- Anything that posts outside this repository

## Language

**Prose here is English** — README, CONTRIBUTING, docstrings, comments, test names.

**Commit messages are Japanese**, using Conventional Commits (`feat:` `fix:` `docs:`
`chore:`). That is what the existing history does. Do not switch it, and do not
translate old commits.
