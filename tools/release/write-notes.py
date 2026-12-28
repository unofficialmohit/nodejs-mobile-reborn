#!/usr/bin/env python3
"""Print the notes for the version in VERSION, from its entry in CHANGELOG.md."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def main():
    version = (ROOT / 'VERSION').read_text().strip()
    changelog = (ROOT / 'CHANGELOG.md').read_text()
    entry = re.search(rf'^## {re.escape(version)}\b[^\n]*\n(.*?)(?=^## |\Z)',
                      changelog, re.M | re.S)
    if not entry:
        sys.exit(f'error: CHANGELOG.md has no entry for {version}')
    print(entry.group(1).strip())
    print(f'''
### Use it

Android, in the module's `build.gradle.kts` (the repository is set up once, see the README):

```kotlin
implementation("nodejs.mobile.reborn:node-js-mobile-reborn:{version}@aar")
```

iOS, with the Swift Package Manager: set the package version to **Exact {version}** in Xcode.

iOS, with CocoaPods: set `:tag => '{version}'` in the `Podfile` and run `pod update node-js-mobile-reborn`.

Earlier releases stay as they are. An app that names an exact version changes only when you change it.''')


if __name__ == '__main__':
    main()
