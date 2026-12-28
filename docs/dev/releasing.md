# Builds and releases

Every build runs from GitHub Actions. Nightlies are automatic. Betas and releases are
one "Run workflow" click each, under **Actions** in the upstream repository.

| Build | Workflow | Published as | Window title |
|---|---|---|---|
| Push or pull request (a PR builds its head commit) | Build | Actions artifact (needs a GitHub login) | `1.6.0-preview (build 6191, 8885507b)` |
| Nightly | Nightly, 03:17 UTC, only if dev changed | the `nightly` prerelease, replaced each night | `1.6.0-nightly (build 6191, 8885507b)` |
| Beta | Beta, by hand | prerelease `v1.6.0-beta.N` | `1.6.0-beta.2 (build 6193, 9f8e7d6c)` |
| Release | Release, by hand | release `v1.6.0` | `1.6.0` |

The build number is `git rev-list --count` of the built commit, so the same commit has
the same number on every channel. Along dev it only goes up: a user on build 6191 has
every dev change up to commit 6191. On a test branch the numbers continue from where
the branch was cut, so they can repeat dev's numbers for different commits. The short
hash after the number is the exact commit; `git show 8885507b` finds it.

The version comes from `game/version.py`, so nightlies show the same X.Y.Z as the
betas until the first beta's Prepare PR (below) moves dev to the next version.

On Discord, each nightly is announced in the alphas channel and each beta in the betas
channel, with a link that needs no GitHub login. Push builds and releases aren't
announced; post releases by hand.

The build identity comes from `resources/buildnumber`, `resources/gitsha` and
`resources/channel`, which `.github/workflows/package.yml` writes before packaging and
`game/version.py` reads at startup.

## Cutting a beta

Run **Beta** with no inputs. It:

1. Picks the branch. That's the test branch of the beta waiting for release; if there
   is none, it's `test/X.Y` for dev's version, cut from dev. If betas of two versions
   are waiting (a hotfix while the next version is in beta), it asks you to name the
   branch.
2. Checks that `changelog.md` has a `# Retribution vX.Y.Z` section with entries, that
   vX.Y.Z isn't released yet, and that the branch tip isn't already a beta.
3. Lints, tests and builds that commit. Only then does it cut or fast-forward the
   branch and publish `vX.Y.Z-beta.N` as a prerelease.
   Its notes list the commits since the previous beta, followed by the changelog
   section. Discord gets a message in the betas channel.
4. On the first beta of a minor version, opens a **Prepare for vX.(Y+1).0** PR against
   dev. It bumps `game/version.py`, opens the next changelog section and updates
   `docs/conf.py`. Merge it promptly: until then, nightlies still say X.Y.0, and
   changelog lines merged to dev land in the section that has already branched.

To ship a fix in the next beta, merge it to dev as usual, then cherry-pick it to
`test/X.Y`. Move its changelog line into the vX.Y.Z section if it landed in the next
version's section. Run Beta again.

If the beta branch has nothing of its own and should simply catch up with dev, run Beta
with **sync_with_dev**. It fast-forwards the branch and refuses if the branch has commits
dev doesn't. This only works until the Prepare PR is merged. After that, dev is on the
next version, and Beta refuses to put it on `test/X.Y`, so cherry-pick instead.

## Releasing

Run **Release** with no inputs. It promotes the newest unreleased beta: it rebuilds the
exact commit of that beta, so the release has the same build number and contains nothing
untested. It publishes `vX.Y.Z` with the changelog section as its notes and opens a PR
that offers vX.Y.Z in the bug report templates. It doesn't post to Discord: announce the
release by hand, with the link from the run's summary.

To release an older beta of the same version, or when betas of two versions are
waiting, give the beta's tag in the **beta** input.

## Hotfixes

1. Cherry-pick the fixes to `test/X.Y`.
2. On `test/X.Y`, bump `MICRO_VERSION` in `game/version.py` and add a
   `# Retribution vX.Y.1 (hotfix)` section to `changelog.md`.
3. Run **Beta** with branch `test/X.Y`, then **Release**. If the next version also has
   betas waiting, give Release the hotfix beta's tag.

Dev isn't bumped for a hotfix. The fixes are already there. A hotfix of a line older than
the newest release (v1.5.1 after v1.6.0) isn't marked Latest, and the issue templates
keep offering the newest release.

## When something fails

Every workflow checks first and publishes last. If lint, tests or the build fail,
nothing is tagged, published or pushed, and the test branch hasn't moved: fix the
problem and run the workflow again.

* **"was already published as …"**: there is nothing new on the branch since that
  beta. Cherry-pick something, or use sync_with_dev.
* **"needs a '# Retribution vX.Y.Z' section"**: add the changelog section on the test
  branch (or on dev, before the first beta).
* **"is already released"**: for a hotfix, bump `MICRO_VERSION` first (see above).
* **"betas of several versions await release"**: name the branch (Beta) or beta tag
  (Release). Blank inputs only consider betas newer than the latest release, so a
  dropped hotfix beta of an older line stops getting in the way once a newer version
  is released. To drop one sooner, delete its prerelease and tag.
* **The Discord message didn't arrive**: the nightly and beta announcements are best
  effort and never fail the run. Post the link by hand.
* **"Couldn't push test/X.Y"**: either the branch moved during the run (run Beta again),
  or GitHub refused to let `GITHUB_TOKEN` move it past commits that change workflow
  files. Push the branch yourself with the command the error shows, or add a
  `RELEASE_TOKEN` secret. A refused tag or release (nightly, beta or release) has the
  same fix.
* A failed nightly leaves the previous one in place and is retried the next night: the
  `nightly` tag only moves once the new zip is up. Run **Nightly** by hand (with
  **force** to rebuild an unchanged dev) to retry sooner.

## Repository settings

* Branch protection on dev requires the `build` check. That's a small job in
  `build.yml` that reports the package result under that name, because jobs from the
  reusable `package.yml` show up as `package / ...`. Keep the name, or update branch
  protection if you change it.
* **Settings → Actions → General → "Allow GitHub Actions to create and approve pull
  requests"** must be on for the version bump and issue template PRs.
* PRs opened with `GITHUB_TOKEN` don't start CI. Close and reopen them to run the
  checks. An optional `RELEASE_TOKEN` secret, a fine-grained token or GitHub App token
  with contents, pull requests and workflows write access, avoids that and the push
  limit above. When set, it's used for every branch, tag, release and PR these
  workflows create.
* `discord_webhook_alphas` is used for nightlies and `discord_webhook_betas` for betas.
* Don't point anything that relays this repository's GitHub releases (a repository
  webhook with the Releases event, or a feed bot) at the releases channel. It fires for
  every beta and for the nightly too, not only for releases.
