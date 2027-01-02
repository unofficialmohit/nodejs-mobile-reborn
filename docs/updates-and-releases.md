# How updates work

## First-time setup

1. Create a public repository named `nodejs-mobile-reborn` on GitHub and push this project to its `main` branch. It has to be public for apps to download releases without signing in, and GitHub's build machines are free for public repositories.
2. That is all. The first push starts the **Release** workflow, which builds and publishes the version in `VERSION`.

No secrets are needed, except for [Maven Central](#maven-central). If `main` is protected, allow GitHub Actions to push to it, because each release updates it.

## What happens when Node.js releases a new LTS version

Every six hours, [release.yml](../.github/workflows/release.yml):

1. Reads the list of releases on nodejs.org and takes the highest LTS version. If that is newer than `engine/node-version.txt`, it goes on. The tag must also exist in `nodejs/node` on GitHub, which is where the source comes from.
2. Raises the minor version: 1.0.0 becomes 1.1.0. A version that was already released is never used again.
3. Moves the patches to the new source, on a branch named `release/1.1.0`.
4. Builds Node.js for every platform. On an emulator and a simulator, it runs over 100 tests in an app and more than 7,500 tests of Node.js itself.
5. Publishes the release `1.1.0` with all files, then updates `main`.
6. Publishes the same AAR on Maven Central, if that is set up.
7. Starts the workflow **Update Node.js** of the [React Native package](#the-react-native-package). It tests the package with the release, and publishes it with the same version.

Nothing is published unless every step before it worked. Old releases stay as they are, and an app that names an exact version notices nothing.

To follow another version, or to run it at once, open **Actions > Release > Run workflow**. The field takes a version such as `v26.16.0`.

## When an update fails

A job that fails gets a second try by itself, after a quarter of an hour. If it fails again, the workflow opens an issue labelled `release-failed`, with a link to the log. While the issue is open, the schedule leaves that Node.js version alone. A newer one gets its own attempt.

**A passing problem**, such as a download that broke off twice: choose **Re-run failed jobs** on the run. Finished builds are kept.

**GitHub has no Mac.** That is not a failure, and nobody has to do anything. The jobs for iOS ask for one again and again, and their log says which try it is. After almost six hours, which is as long as a job may run, they end with the step "Continue later", and the release goes on by itself a quarter of an hour later. Only after ten rounds of that does it open an issue.

**A patch no longer fits.** The log names the patch and the files. On your computer:

```sh
tools/engine/update-node.sh v26.16.0        # stops at the same patch
# edit the files it names, in build/node-source/
git -C build/node-source add -u && git -C build/node-source am --continue
ANY_HASH=1 tools/engine/apply-changes.sh
tools/engine/save-changes.py build/node-source
git add -A && git commit -m "Update Node.js to v26.16.0" && git push
```

Repeat the middle steps if another patch conflicts. The push changes `VERSION`, and that starts the release. If Node.js now contains the change itself, run `git -C build/node-source am --skip` instead and delete the patch from `engine/changes/`.

**It does not compile, or a test fails.** For a test, read [the next section](#when-a-test-fails) first. The workflow leaves its work on a branch such as `release/1.1.0`:

```sh
git fetch && git switch release/1.1.0
tools/engine/get-source.sh                  # the whole source, in build/node-source/
# fix the files there and compile, see README.md
git -C build/node-source commit -a -m fix
tools/engine/save-changes.py build/node-source
git add -A && git commit -m "Fix the build on Node.js v26.16.0"
git switch main && git merge release/1.1.0 && git push
```

If the fix touches a Node.js file that no patch has yet, `save-changes.py` asks which patch it belongs to. Name one with `--put src/file.cc=18-what-it-does`. A new number makes a new patch.

The push starts the release, because it changes `VERSION`. If `VERSION` on `main` already had that number, start the **Release** workflow by hand.

## When a test fails

The build fails and nothing is released. On the page of the workflow run on GitHub you find:

- **The summary**, below the list of jobs. It names every failed test, with its file, line and error.
- **Annotations**, the same errors in short. In a pull request they also appear at the line of the test.
- **The log** of the job, with the result of every test. Below a failure on Android are the last lines that Node.js and Android wrote. The log for iOS is in a run of its own, in the workflow **Mac**. The job for iOS links to it.
- **Artifacts** named `test-results-android` and `test-results-ios`, with the complete logs and, for iOS, the crash reports. `official-tests-android` and `official-tests-ios` have the output of every test of Node.js itself that did not pass.

"Node.js crashed, hung or stopped during this test" means that the whole app died there, so the tests after it did not run.

Which job failed says where to look:

| Failed job | What it means |
|---|---|
| Patches and tools | The test also fails on ordinary Node.js. Either Node.js changed and the test has to follow, or this version has a bug. |
| Android library, iOS library | It works on a computer but not on that phone, so a patch or a build setting is the likely reason. |
| iOS library, in the step with CocoaPods | The library works, but an app cannot install or build it as a pod. Look at the podspec, or at what a new Xcode or CocoaPods changed. |
| Tests of Node.js itself on Android, on iOS | A test that passed in the last release failed three times in a row, and it passes on ordinary Node.js. |

To run the tests on your computer, with the Node.js installed there:

```sh
tests/run-computer.sh             # all of them, in a few seconds
tests/run-computer.sh crypto      # one file
```

To add a test, add a function to a file in `tests/on-device/nodejs-project/tests/`. It fails when it throws an error. If it returns a text, it counts as skipped, for that reason.

### The tests of Node.js itself

`tests/official/passed-android.txt` and `passed-ios.txt` name the tests that passed in the last release, and those have to pass again. Every release updates both files. Until the first release they do not exist, so the first run cannot find a test that got worse. It only makes the lists, and fails if more than a third of the tests do.

New tests that fail do not stop a release, because many can only work on a computer. The summary lists them, so have a look.

If a test changed in Node.js so that it cannot pass on a phone any more, delete its line from the file, commit and push. Do that only when you know why it fails.

If a test passes or fails by chance on one platform, deleting the line does not help, because it comes back the next time the test passes. Add the test to `KNOWN` in `tests/official/run.py` instead, with a comment that says why and a piece of its error. Only that error is accepted then.

To run some of them yourself:

```sh
tests/run-official.sh computer 'parallel/test-fs-*'    # with the Node.js installed here
tests/run-official.sh ios parallel/test-path           # with build/ios/, on a Mac
```

The first time, this downloads the source of Node.js to `build/official-tests/`, about 200 MB. For Android, it needs Linux on an Intel or AMD processor, with an emulator running. It refuses a real phone, because it replaces files there.

## Releasing a change of your own

Push the change to `main`. Then open **Actions > Release > Run workflow**, tick **Release what is on main as a new version**, and start it. It raises the last number, so 1.0.0 becomes 1.0.1, and then builds, tests and publishes everything, also on Maven Central. All of Node.js is compiled again, because the version is a part of it. That takes hours.

A version that is out is never replaced. Maven Central does not allow it, and an app that names a version has to get the same library every time.

A change of the React Native package needs a new version here too, even if nothing else has changed. Describe it in the changelog of that package under `## Unreleased`, push it there, and then start the release here as above.

To raise another number or to describe the change in `CHANGELOG.md`, prepare the version on your computer. The push starts the release:

```sh
tools/release/bump-version.py patch         # or minor, or major
ANY_HASH=1 tools/engine/get-source.sh --light
tools/engine/save-changes.py build/node-source    # updates engine/source-hash.txt
rm -rf build/node-source
```

Do the last three commands after any change in `engine/additions/`, too.

## Maven Central

Apps for Android get the library from [Maven Central](https://central.sonatype.com/artifact/io.github.unofficialmohit/nodejs-mobile-reborn). [maven.yml](../.github/workflows/maven.yml) publishes it there after each release, as soon as these secrets exist in the environment `release`, under **Settings > Environments > release**:

| Secret | What it is |
|---|---|
| `MAVEN_CENTRAL_USERNAME`, `MAVEN_CENTRAL_PASSWORD` | The two halves of a token |
| `SIGNING_KEY` | The private key that signs the files, as text |
| `SIGNING_KEY_PASSWORD` | Its password. Leave this secret out if the key has none |

Without them, a release is only on GitHub.

**The token.** Sign in at [central.sonatype.com](https://central.sonatype.com) with the GitHub account `unofficialmohit`. Under **View Namespaces**, `io.github.unofficialmohit` has to be there and verified. Then make a token on the page [User tokens](https://central.sonatype.com/usertoken). When it expires, make a new one and replace both secrets.

**The key.** One that you already use for another project works too. To make a new one on a Mac, run `brew install gnupg` and then the commands below. The name and the address are public, and cannot be taken back:

```sh
gpg --quick-generate-key 'unofficialmohit <ADDRESS>' rsa4096 sign never    # asks for a new password
gpg --list-secret-keys                                                     # shows its long number
gpg --keyserver keyserver.ubuntu.com --send-keys NUMBER                    # Maven Central looks there
gpg --armor --export-secret-keys NUMBER | pbcopy                           # paste this as SIGNING_KEY
```

Keep a copy of the key and its password in a safe place, and never put either into a file of this project.

**A release that is only on GitHub**: open **Actions > Maven Central > Run workflow** and enter its version. If it is on Maven Central already, nothing happens. A version there can never be changed or deleted.

**The limit.** Maven Central is free for open source, but counts how many megabytes an account publishes in a month. The AAR alone has about 70 MB, which can be more than the limit. The page **Publishing > Usage Center** shows it. One month above it is no problem. If releases come every month, ask central-support@sonatype.com for a higher limit.

## The React Native package

[nodejs-mobile-react-native-reborn](https://github.com/unofficialmohit/nodejs-mobile-react-native-reborn) always has the same version as the library inside it, also after a patch. [react-native.yml](../.github/workflows/react-native.yml) starts its update after each release, as soon as Maven Central has the AAR. If the tests of the package fail, it stays at the old version, and an issue there says why. The release here is not affected.

For this, the environment `release` has the secret `REACT_NATIVE_DEPLOY_KEY`. It can write to the repository of the package and to no other. To replace it:

```sh
ssh-keygen -t ed25519 -N '' -C 'nodejs-mobile-reborn releases' -f key
gh repo deploy-key add key.pub --allow-write --title 'nodejs-mobile-reborn releases' --repo unofficialmohit/nodejs-mobile-react-native-reborn
gh secret set REACT_NATIVE_DEPLOY_KEY --env release --repo unofficialmohit/nodejs-mobile-reborn < key
rm key key.pub
```

Then delete the old key under **Settings > Deploy keys** of the package.

Without the key, the package still looks for a new release by itself every hour. But GitHub leaves out many of these runs, so that can take up to 8 hours.

To start the update again, open **Actions > React Native package > Run workflow** here and enter the version.

## Good to know

- GitHub starts scheduled workflows late, and leaves some out. The check for a new Node.js every six hours often runs only twice a day.
- To stop a release, cancel its run. A Mac that is at work goes on, and the next release uses what it builds. To stop that too, cancel the run of the workflow **Mac**.
- GitHub turns off schedules in a public repository after 60 days without activity. Every release counts as activity. GitHub sends an email first, and the Actions page has a button to turn it on again.
- A new LTS line is the update most likely to need work by hand. The next one is Node.js 27, planned for October 2027.
