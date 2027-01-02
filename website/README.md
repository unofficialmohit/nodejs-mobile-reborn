# The website

The source of https://nodejs-mobile-reborn.github.io/, made with [Rspress](https://rspress.rs).

```sh
npm ci
npm run dev          # shows the site while you write
npm run build        # checks the types and links to pages, and writes build/
npm run check-links  # checks links to headings too
npm run contrast     # checks that the colors of text are readable
```

- `docs/docs/` is about the library, `docs/react-native/` about the React Native package, and `docs/index.md` is the home page.
- Don't edit the guides, the changelog, "How it is built" and "Updates and releases" here. `tools/generate.js` makes them from [docs/](../docs) and [CHANGELOG.md](../CHANGELOG.md), and from the React Native package. The changelog has the changes of both.
- Don't write versions by hand. Use `%VERSION%`, `%NODE%`, `%RN_VERSION%` and `%RN_NODE%`. They are the newest versions that are out.
- All colors are in `theme/styles/tokens.css`.

[website.yml](../.github/workflows/website.yml) publishes the site after a change on `main`, and within an hour after a release of either package. It pushes the built files to [nodejs-mobile-reborn.github.io](https://github.com/nodejs-mobile-reborn/nodejs-mobile-reborn.github.io), because this address needs a repository of its own. The secret `WEBSITE_DEPLOY_KEY` is a key that can write to that repository only.

For another address, set `SITE_ORIGIN` and `SITE_BASE`. On your own computer, delete `node_modules/.cache` after changing them, or links keep the old path.
